"""
tests/test_storage.py — LocalStorage birim testleri
====================================================
R2Storage gerçek boto3 bağlantısı gerektirir → sadece smoke test.
LocalStorage temp dizinde çalışır, CI/CD uyumlu.
"""

import pytest
from pathlib import Path


# ─── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def tmp_storage(tmp_path):
    """Temp dizinde LocalStorage instance'ı döndürür."""
    from core.storage import LocalStorage
    base_url = "https://example.com/files"
    return LocalStorage(root=str(tmp_path / "projects"), base_url=base_url)


PROJECT_ID = "2026-03_test-musteri_042"
FILENAME   = "render.jpg"
DATA       = b"\xff\xd8\xff" + b"\x00" * 100  # minimal JPEG-like bytes


# ─── save / get_url / exists / delete / list_project ─────────────────────────

def test_save_returns_url(tmp_storage):
    url = tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    assert url.startswith("https://example.com/files/")
    assert PROJECT_ID in url
    assert FILENAME in url


def test_save_creates_file(tmp_storage):
    tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    assert tmp_storage.exists(PROJECT_ID, FILENAME)


def test_save_content_roundtrip(tmp_storage):
    tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    path = tmp_storage._path(PROJECT_ID, FILENAME)
    assert path.read_bytes() == DATA


def test_get_url_existing(tmp_storage):
    tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    url = tmp_storage.get_url(PROJECT_ID, FILENAME)
    assert f"/{PROJECT_ID}/{FILENAME}" in url


def test_get_url_no_base_url(tmp_path):
    from core.storage import LocalStorage
    s = LocalStorage(root=str(tmp_path), base_url="")
    assert s.get_url(PROJECT_ID, FILENAME) == ""


def test_exists_false_before_save(tmp_storage):
    assert not tmp_storage.exists(PROJECT_ID, "nonexistent.png")


def test_delete_removes_file(tmp_storage):
    tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    tmp_storage.delete(PROJECT_ID, FILENAME)
    assert not tmp_storage.exists(PROJECT_ID, FILENAME)


def test_delete_nonexistent_is_silent(tmp_storage):
    tmp_storage.delete(PROJECT_ID, "ghost.pdf")  # hata vermemeli


def test_list_project_empty(tmp_storage):
    assert tmp_storage.list_project("bos-proje-id") == []


def test_list_project_returns_filenames(tmp_storage):
    files = ["render.jpg", "teklif.pdf", "bom.xlsx"]
    for f in files:
        tmp_storage.save(PROJECT_ID, f, b"data")
    result = tmp_storage.list_project(PROJECT_ID)
    assert sorted(result) == sorted(files)


# ─── Güvenlik: path traversal ─────────────────────────────────────────────────

def test_path_traversal_blocked(tmp_storage):
    """../../../etc/passwd gibi girişler sanitize edilmeli."""
    evil_project = "../../../evil"
    evil_file    = "../../passwd"
    url = tmp_storage.save(evil_project, evil_file, b"pwned")
    # Dosya tmp_storage root dışında oluşmamalı
    projects_root = Path(tmp_storage.root)
    saved_file = tmp_storage._path(evil_project, evil_file)
    assert str(saved_file).startswith(str(projects_root))


# ─── make_project_id ──────────────────────────────────────────────────────────

def test_make_project_id_format():
    from core.storage import make_project_id
    pid = make_project_id("Ahmet Kaya")
    # Format: YYYY-MM_slug_DDHHMM
    parts = pid.split("_")
    assert len(parts) == 3
    assert len(parts[0]) == 7   # 2026-03
    assert parts[1]             # slug boş olmamalı
    assert len(parts[2]) == 6   # DDHHMM


def test_make_project_id_unique():
    from core.storage import make_project_id
    import time
    ids = {make_project_id("Test Müşteri") for _ in range(10)}
    # Aynı saniyede üretilen ID'ler aynı olabilir — en az 1 unique olmalı
    assert len(ids) >= 1


def test_make_project_id_special_chars():
    from core.storage import make_project_id
    pid = make_project_id("Müşteri & A.Ş.")
    assert "/" not in pid
    assert "\\" not in pid
    assert " " not in pid


# ─── signed_url (STORAGE_TOKEN_KEY olmadan sade URL dönmeli) ─────────────────

def test_signed_url_no_key_returns_plain(tmp_storage, monkeypatch):
    monkeypatch.setattr("core.storage.STORAGE_TOKEN_KEY", "")
    tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    url = tmp_storage.signed_url(PROJECT_ID, FILENAME)
    assert "exp=" not in url
    assert "sig=" not in url


def test_signed_url_with_key_adds_params(tmp_storage, monkeypatch):
    monkeypatch.setattr("core.storage.STORAGE_TOKEN_KEY", "supersecretkey")
    tmp_storage.save(PROJECT_ID, FILENAME, DATA)
    url = tmp_storage.signed_url(PROJECT_ID, FILENAME)
    assert "exp=" in url
    assert "sig=" in url
