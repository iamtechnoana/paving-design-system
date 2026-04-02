"""
core/storage.py — Dosya Depolama Soyutlama Katmanı
====================================================
M1: LocalStorage (VPS disk)
M2: R2Storage (Cloudflare R2, S3-uyumlu)

Backend seçimi ortam değişkeniyle:
    STORAGE_BACKEND=local   → /data/projects/<project_id>/<filename>
    STORAGE_BACKEND=r2      → R2 bucket: paving-files/<project_id>/<filename>

Kullanım (uygulama kodu hiç değişmez):
    from core.storage import get_storage
    s = get_storage()
    url = s.save("2026-03_ahmet-bey_042", "render.png", png_bytes)
    url = s.get_url("2026-03_ahmet-bey_042", "render.png")

Ortam değişkenleri — Local:
    STORAGE_BACKEND    = local (varsayılan)
    STORAGE_LOCAL_ROOT = /data/projects  (varsayılan)
    STORAGE_BASE_URL   = https://tasarim.firmaadi.com/files
                         (nginx bu dizini /files olarak serve etmeli)

Ortam değişkenleri — Cloudflare R2:
    STORAGE_BACKEND    = r2
    R2_ACCOUNT_ID      = <account_id>
    R2_ACCESS_KEY      = <access_key_id>
    R2_SECRET_KEY      = <secret_access_key>
    R2_BUCKET          = paving-files
    R2_PUBLIC_URL      = https://files.firmaadi.com
                         (R2 public bucket URL veya custom domain)
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path


# ─── Ortam değişkenleri ────────────────────────────────────────────────────────

STORAGE_BACKEND    = os.environ.get("STORAGE_BACKEND",    "local")
STORAGE_LOCAL_ROOT = os.environ.get("STORAGE_LOCAL_ROOT", "/data/projects")
STORAGE_BASE_URL   = os.environ.get("STORAGE_BASE_URL",   "")
STORAGE_TOKEN_KEY  = os.environ.get("STORAGE_TOKEN_KEY",  "")  # HMAC imzalı URL için

R2_ACCOUNT_ID      = os.environ.get("R2_ACCOUNT_ID",  "")
R2_ACCESS_KEY      = os.environ.get("R2_ACCESS_KEY",  "")
R2_SECRET_KEY      = os.environ.get("R2_SECRET_KEY",  "")
R2_BUCKET          = os.environ.get("R2_BUCKET",      "paving-files")
R2_PUBLIC_URL      = os.environ.get("R2_PUBLIC_URL",  "")


# ─── Abstract base ────────────────────────────────────────────────────────────

class StorageBackend(ABC):

    @abstractmethod
    def save(self, project_id: str, filename: str, data: bytes) -> str:
        """Dosyayı kaydet. URL döndürür (erişilebilir değilse boş string)."""

    @abstractmethod
    def get_url(self, project_id: str, filename: str) -> str:
        """Dosyanın erişim URL'sini döndürür. Dosya yoksa boş string."""

    @abstractmethod
    def exists(self, project_id: str, filename: str) -> bool:
        """Dosya var mı?"""

    @abstractmethod
    def delete(self, project_id: str, filename: str) -> None:
        """Dosyayı sil (yoksa sessizce geç)."""

    @abstractmethod
    def list_project(self, project_id: str) -> list[str]:
        """Projeye ait tüm dosya adlarını listele."""

    def signed_url(self, project_id: str, filename: str,
                   expires_sec: int = 86400) -> str:
        """
        İmzalı indirme URL'i üretir.

        STORAGE_TOKEN_KEY ayarlıysa HMAC-SHA256 parametresi ekler:
            <plain_url>?exp=<unix_ts>&sig=<hmac_hex12>
        Bu URL'yi doğrulayan bir endpoint gerekir (ör: render_api.py /files/).
        STORAGE_TOKEN_KEY boşsa → sade get_url() döner (nginx static serving).

        R2Storage alt sınıfı bu metodu presigned URL ile override eder.
        """
        plain = self.get_url(project_id, filename)
        if not plain or not STORAGE_TOKEN_KEY:
            return plain
        exp = int(time.time()) + expires_sec
        msg = f"{_safe_path(project_id)}/{_safe_path(filename)}/{exp}".encode()
        sig = hmac.new(STORAGE_TOKEN_KEY.encode(), msg, hashlib.sha256).hexdigest()[:16]
        return f"{plain}?exp={exp}&sig={sig}"


# ─── Backend 1: Local disk (M1 — VPS) ─────────────────────────────────────────

class LocalStorage(StorageBackend):
    """
    Dosyaları VPS diskinde tutar.
    nginx config (M1a kurulumunda eklenecek):
        location /files/ {
            alias /data/projects/;
            autoindex off;
        }
    """

    def __init__(self, root: str = STORAGE_LOCAL_ROOT, base_url: str = STORAGE_BASE_URL):
        self.root     = Path(root)
        self.base_url = base_url.rstrip("/")

    def _path(self, project_id: str, filename: str) -> Path:
        safe_pid  = _safe_path(project_id)
        safe_file = _safe_path(filename)
        return self.root / safe_pid / safe_file

    def save(self, project_id: str, filename: str, data: bytes) -> str:
        p = self._path(project_id, filename)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return self.get_url(project_id, filename)

    def get_url(self, project_id: str, filename: str) -> str:
        if not self.base_url:
            return ""  # URL henüz yapılandırılmamış (lokal geliştirme)
        safe_pid  = _safe_path(project_id)
        safe_file = _safe_path(filename)
        return f"{self.base_url}/{safe_pid}/{safe_file}"

    def exists(self, project_id: str, filename: str) -> bool:
        return self._path(project_id, filename).exists()

    def delete(self, project_id: str, filename: str) -> None:
        p = self._path(project_id, filename)
        if p.exists():
            p.unlink()

    def list_project(self, project_id: str) -> list[str]:
        d = self.root / _safe_path(project_id)
        if not d.exists():
            return []
        return [f.name for f in d.iterdir() if f.is_file()]


# ─── Backend 2: Cloudflare R2 (M2+) ──────────────────────────────────────────

class R2Storage(StorageBackend):
    """
    Cloudflare R2 (S3-uyumlu) depolama.
    Gerekli: pip install boto3
    R2 endpoint: https://<account_id>.r2.cloudflarestorage.com
    """

    def __init__(
        self,
        account_id: str = R2_ACCOUNT_ID,
        access_key: str = R2_ACCESS_KEY,
        secret_key: str = R2_SECRET_KEY,
        bucket:     str = R2_BUCKET,
        public_url: str = R2_PUBLIC_URL,
    ):
        try:
            import boto3
        except ImportError:
            raise ImportError("R2Storage için boto3 gerekli: pip install boto3")

        self.bucket     = bucket
        self.public_url = public_url.rstrip("/")
        self.client     = boto3.client(
            "s3",
            endpoint_url         = f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id    = access_key,
            aws_secret_access_key= secret_key,
            region_name          = "auto",
        )

    def _key(self, project_id: str, filename: str) -> str:
        return f"{_safe_path(project_id)}/{_safe_path(filename)}"

    def save(self, project_id: str, filename: str, data: bytes) -> str:
        content_type = _guess_content_type(filename)
        self.client.put_object(
            Bucket      = self.bucket,
            Key         = self._key(project_id, filename),
            Body        = data,
            ContentType = content_type,
        )
        return self.get_url(project_id, filename)

    def get_url(self, project_id: str, filename: str) -> str:
        if not self.public_url:
            return ""
        return f"{self.public_url}/{self._key(project_id, filename)}"

    def exists(self, project_id: str, filename: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(project_id, filename))
            return True
        except Exception:
            return False

    def delete(self, project_id: str, filename: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._key(project_id, filename))
        except Exception:
            pass

    def list_project(self, project_id: str) -> list[str]:
        prefix = f"{_safe_path(project_id)}/"
        try:
            resp = self.client.list_objects_v2(Bucket=self.bucket, Prefix=prefix)
        except Exception:
            return []
        return [
            obj["Key"].removeprefix(prefix)
            for obj in resp.get("Contents", [])
        ]

    def signed_url(self, project_id: str, filename: str,
                   expires_sec: int = 86400) -> str:
        """R2/S3 presigned URL — boto3 ile üretilir, kimlik doğrulama gerektirmez."""
        try:
            url = self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": self._key(project_id, filename)},
                ExpiresIn=expires_sec,
            )
            return url
        except Exception:
            return self.get_url(project_id, filename)


# ─── Yardımcılar ──────────────────────────────────────────────────────────────

def _safe_path(name: str) -> str:
    """Path traversal'a karşı: sadece harf, rakam, tire, alt çizgi, nokta."""
    return re.sub(r"[^\w\-.]", "_", name)


def _guess_content_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return {
        ".png":  "image/png",
        ".jpg":  "image/jpeg",
        ".jpeg": "image/jpeg",
        ".pdf":  "application/pdf",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".json": "application/json",
    }.get(ext, "application/octet-stream")


def make_project_id(musteri_ad: str) -> str:
    """
    Proje ID'si üretir: 2026-03_ahmet-kaya_042
    Zaman damgası + müşteri adı → tekil, URL-güvenli.
    """
    now     = datetime.now()
    prefix  = now.strftime("%Y-%m")
    suffix  = now.strftime("%d%H%M")
    ad_slug = re.sub(r"\s+", "-", musteri_ad.strip().lower())
    ad_slug = re.sub(r"[^\w\-]", "", ad_slug)[:20]
    return f"{prefix}_{ad_slug}_{suffix}"


# ─── Singleton factory ────────────────────────────────────────────────────────

_instance: StorageBackend | None = None


def get_storage() -> StorageBackend:
    """
    Ortam değişkenine göre doğru backend'i döndürür.
    Aynı process içinde her zaman aynı instance'ı verir.
    """
    global _instance
    if _instance is not None:
        return _instance

    if STORAGE_BACKEND == "r2":
        _instance = R2Storage()
    else:
        _instance = LocalStorage()

    return _instance
