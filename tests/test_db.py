"""
tests/test_db.py — ProjectDB birim testleri
============================================
Her test kendi temp SQLite DB'sini kullanır, izole çalışır.
"""

import pytest


# ─── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def db(tmp_path):
    """Temp dizinde taze ProjectDB instance'ı döndürür."""
    from core.db import ProjectDB
    return ProjectDB(path=str(tmp_path / "test.db"))


def _state(project_id: str = "2026-03_ahmet-kaya_042",
           adim: int = 2,
           status: str = "draft") -> dict:
    """Test için minimal state dict."""
    return {
        "project_id":  project_id,
        "adim":        adim,
        "status":      status,
        "musteri":     {"ad": "Ahmet Kaya", "tel": "555-1234",
                        "mail": "ahmet@test.com", "proje_ad": "Villa Teras"},
        "alan":        {"en": 8.0, "boy": 6.0, "m2": 48.0,
                        "paver_w": 20, "paver_h": 20,
                        "yontem": "B",
                        # numpy alanlar — upsert bunları çıkarmalı:
                        "site_photo": None, "exclusion_mask": None},
        "slots":       [{"slot": 0, "stone_id": "TAS-001", "ad": "Granit Siyah",
                         "hex": "#1a1a1a", "fiyat_m2": 85.0, "boyut": "20x20"}],
        "desen":       "disintegration",
        "bom":         [{"ad": "Granit Siyah", "adet": 500, "m2": 20.0,
                         "adet_siparis": 550, "m2_siparis": 22.0,
                         "birim_fiyat": 85.0, "toplam": 1870.0,
                         "renk_hex": "#1a1a1a", "boyut": "20x20"}],
        "waste_pct":   10,
        "iscilik_m2":  50,
    }


# ─── upsert (INSERT) ──────────────────────────────────────────────────────────

def test_upsert_insert_then_load(db):
    pid   = "2026-03_ahmet-kaya_042"
    state = _state(pid)
    db.upsert(pid, state, user_id="test@firma.com")

    result = db.load(pid)
    assert result is not None
    assert result["musteri"]["ad"] == "Ahmet Kaya"
    assert result["adim"] == 2
    assert result["status"] == "draft"


def test_upsert_filters_binary_from_area(db):
    """site_photo / exclusion_mask alan'da varsa DB'ye yazılmamalı."""
    pid   = "2026-03_test_001"
    state = _state(pid)
    state["alan"]["site_photo"]    = b"\xff" * 1000  # sahte binary
    state["alan"]["exclusion_mask"] = [[True, False], [False, True]]

    db.upsert(pid, state)
    result = db.load(pid)

    assert "site_photo"     not in result["alan"]
    assert "exclusion_mask" not in result["alan"]


def test_upsert_stores_waste_pct_in_area(db):
    """waste_pct ve iscilik_m2 area_data içinde saklanmalı, load'da ayrı key olarak dönmeli."""
    pid = "2026-03_test_002"
    state = _state(pid)
    state["waste_pct"]  = 15
    state["iscilik_m2"] = 75

    db.upsert(pid, state)
    result = db.load(pid)

    assert result["waste_pct"]  == 15
    assert result["iscilik_m2"] == 75
    assert "waste_pct"  not in result["alan"]
    assert "iscilik_m2" not in result["alan"]


def test_upsert_pattern_stored_as_json(db):
    pid = "2026-03_test_003"
    db.upsert(pid, _state(pid, adim=4))
    result = db.load(pid)
    assert result["desen"] == "disintegration"


def test_upsert_bom_roundtrip(db):
    pid   = "2026-03_test_004"
    state = _state(pid)
    db.upsert(pid, state)
    result = db.load(pid)

    assert len(result["bom"]) == 1
    assert result["bom"][0]["ad"] == "Granit Siyah"
    assert result["bom"][0]["toplam"] == 1870.0


# ─── upsert (UPDATE) ──────────────────────────────────────────────────────────

def test_upsert_update_overwrites(db):
    pid = "2026-03_test_005"
    db.upsert(pid, _state(pid, adim=2))
    db.upsert(pid, _state(pid, adim=4))

    result = db.load(pid)
    assert result["adim"] == 4


def test_upsert_update_preserves_created_at(db):
    import time
    pid = "2026-03_test_006"
    db.upsert(pid, _state(pid))
    created_at = db.load(pid)["created_at"]

    time.sleep(0.01)
    db.upsert(pid, _state(pid, adim=3))
    result = db.load(pid)

    assert result["created_at"] == created_at        # değişmemeli
    assert result["updated_at"] >= created_at        # güncellenmiş olmalı


# ─── load ─────────────────────────────────────────────────────────────────────

def test_load_nonexistent_returns_none(db):
    assert db.load("yok-boyle-bir-proje") is None


def test_load_binary_fields_absent(db):
    """DB'den yüklenen dict'te grid, render_img vb. olmamalı."""
    pid = "2026-03_test_007"
    db.upsert(pid, _state(pid))
    result = db.load(pid)

    for key in ("grid", "render_img", "grid_map", "bom_rapor",
                "exclusion_mask", "site_photo"):
        assert key not in result


# ─── update_files ─────────────────────────────────────────────────────────────

def test_update_files_render_url(db):
    pid = "2026-03_test_008"
    db.upsert(pid, _state(pid))
    db.update_files(pid, render_url="https://example.com/files/pid/render.jpg")

    result = db.load(pid)
    assert result["render_url"] == "https://example.com/files/pid/render.jpg"


def test_update_files_files_dict(db):
    pid = "2026-03_test_009"
    db.upsert(pid, _state(pid))
    files = {
        "render.jpg": "https://example.com/render.jpg",
        "teklif.pdf": "https://example.com/teklif.pdf",
    }
    db.update_files(pid, files=files)

    result = db.load(pid)
    assert result["files"]["teklif.pdf"] == "https://example.com/teklif.pdf"


def test_update_files_nonexistent_silent(db):
    """Var olmayan proje için update_files hata vermemeli."""
    db.update_files("yok-proje", render_url="https://x.com/r.jpg")


# ─── update_status ────────────────────────────────────────────────────────────

def test_update_status_changes_status(db):
    pid = "2026-03_test_010"
    db.upsert(pid, _state(pid))
    db.update_status(pid, "sent")

    result = db.load(pid)
    assert result["status"] == "sent"


def test_update_status_with_crm_id(db):
    pid = "2026-03_test_011"
    db.upsert(pid, _state(pid))
    db.update_status(pid, "approved", crm_id="CRM-12345")

    result = db.load(pid)
    assert result["status"] == "approved"
    assert result["crm_id"] == "CRM-12345"


# ─── list_projects ────────────────────────────────────────────────────────────

def test_list_projects_empty(db):
    assert db.list_projects() == []


def test_list_projects_returns_all(db):
    for i in range(5):
        pid = f"2026-03_test-{i:03d}_000000"
        db.upsert(pid, _state(pid))

    result = db.list_projects()
    assert len(result) == 5


def test_list_projects_sorted_by_updated(db):
    import time
    pids = ["2026-03_alpha_000001", "2026-03_beta_000002", "2026-03_gamma_000003"]
    for pid in pids:
        db.upsert(pid, _state(pid))
        time.sleep(0.01)

    result = db.list_projects()
    # En yeni en üstte olmalı
    assert result[0]["id"] == pids[-1]


def test_list_projects_filter_by_status(db):
    db.upsert("2026-03_draft-1_001", _state("2026-03_draft-1_001", status="draft"))
    db.upsert("2026-03_sent-1_002",  _state("2026-03_sent-1_002",  status="sent"))
    db.upsert("2026-03_draft-2_003", _state("2026-03_draft-2_003", status="draft"))

    drafts = db.list_projects(status="draft")
    assert len(drafts) == 2
    assert all(p["status"] == "draft" for p in drafts)


def test_list_projects_limit(db):
    for i in range(10):
        pid = f"2026-03_limit-test-{i:02d}_000000"
        db.upsert(pid, _state(pid))

    result = db.list_projects(limit=3)
    assert len(result) == 3


def test_list_projects_musteri_ad(db):
    pid = "2026-03_ahmet-kaya_042"
    db.upsert(pid, _state(pid))
    result = db.list_projects()
    assert result[0]["musteri_ad"] == "Ahmet Kaya"


# ─── delete ───────────────────────────────────────────────────────────────────

def test_delete_removes_project(db):
    pid = "2026-03_test_del_001"
    db.upsert(pid, _state(pid))
    db.delete(pid)
    assert db.load(pid) is None
    assert not any(p["id"] == pid for p in db.list_projects())


def test_delete_nonexistent_silent(db):
    db.delete("yok-proje")  # hata vermemeli


# ─── WAL mode ─────────────────────────────────────────────────────────────────

def test_wal_mode_enabled(db):
    import sqlite3
    con = sqlite3.connect(str(db.path))
    row = con.execute("PRAGMA journal_mode").fetchone()
    con.close()
    assert row[0] == "wal"


# ─── Singleton davranışı ──────────────────────────────────────────────────────

def test_get_db_returns_same_instance(tmp_path, monkeypatch):
    """get_db() aynı process'te aynı instance'ı vermeli."""
    import core.db as db_module
    monkeypatch.setattr(db_module, "_instance", None)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "singleton.db"))

    from core.db import get_db
    a = get_db()
    b = get_db()
    assert a is b
