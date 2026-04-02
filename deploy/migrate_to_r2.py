"""
deploy/migrate_to_r2.py — Yerel Diskten Cloudflare R2'ye Migration
====================================================================
M1 → M2 geçişinde /data/projects/ içindeki tüm dosyaları R2'ye yükler,
SQLite DB'sindeki render_url ve files alanlarını günceller.

Kullanım:
    # Kuru geçiş (yüklemez, sadece listeler)
    python deploy/migrate_to_r2.py --dry-run

    # Gerçek migration
    python deploy/migrate_to_r2.py

    # Yükleme sonrası yerel dosyaları sil
    python deploy/migrate_to_r2.py --delete-local

Önkoşullar:
    pip install boto3
    .env dosyasında R2_* değişkenleri tanımlı olmalı:
        R2_ACCOUNT_ID, R2_ACCESS_KEY, R2_SECRET_KEY, R2_BUCKET, R2_PUBLIC_URL

Çalışma mantığı:
    1. /data/projects/<project_id>/<file> her dosya için:
       - R2'ye yükle: paving-files/<project_id>/<file>
       - DB'de render_url ve files JSON'u güncelle
    2. Yükleme doğrulandıktan sonra yerel dosyayı sil (--delete-local ile)
    3. .env'de STORAGE_BACKEND=r2 yap (otomatik yapılmaz — elle değiştirilmeli)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Proje kök dizinini Python path'ine ekle
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from core.storage import LocalStorage, R2Storage, STORAGE_LOCAL_ROOT
from core.db import get_db


def migrate(dry_run: bool = False, delete_local: bool = False) -> None:
    local = LocalStorage()
    r2    = R2Storage()

    projects_dir = Path(STORAGE_LOCAL_ROOT)
    if not projects_dir.exists():
        print(f"HATA: {projects_dir} bulunamadı.")
        sys.exit(1)

    db = get_db()
    project_dirs = sorted(d for d in projects_dir.iterdir() if d.is_dir())
    print(f"Toplam {len(project_dirs)} proje dizini bulundu.")

    total_files = 0
    total_bytes = 0
    errors: list[str] = []

    for pdir in project_dirs:
        project_id = pdir.name
        files = list(pdir.iterdir())
        if not files:
            continue

        print(f"\n[{project_id}] — {len(files)} dosya")
        uploaded_urls: dict[str, str] = {}

        for fpath in sorted(files):
            if not fpath.is_file():
                continue
            size = fpath.stat().st_size
            print(f"  {'DRY' if dry_run else 'UP '} {fpath.name} ({size // 1024}KB)")

            if not dry_run:
                try:
                    data = fpath.read_bytes()
                    url  = r2.save(project_id, fpath.name, data)
                    uploaded_urls[fpath.name] = url
                    total_files += 1
                    total_bytes += size

                    # Doğrulama: R2'de var mı?
                    if not r2.exists(project_id, fpath.name):
                        raise RuntimeError(f"R2 doğrulama başarısız: {fpath.name}")

                    if delete_local:
                        fpath.unlink()
                        print(f"    Yerel silindi: {fpath.name}")
                except Exception as e:
                    msg = f"HATA [{project_id}/{fpath.name}]: {e}"
                    print(f"  {msg}")
                    errors.append(msg)

        # DB güncelle
        if not dry_run and uploaded_urls:
            render_url = uploaded_urls.get("render.jpg") or uploaded_urls.get("render.jpeg")
            db.update_files(
                project_id,
                render_url=render_url,
                files=uploaded_urls,
            )
            print(f"  DB güncellendi: {len(uploaded_urls)} URL")

        if delete_local and not dry_run:
            try:
                pdir.rmdir()  # Boşsa sil
                print(f"  Boş dizin silindi: {project_id}")
            except OSError:
                pass  # Hâlâ dosya varsa (hata olan dosyalar) sessizce geç

    # Özet
    print("\n" + "=" * 60)
    print(f"Migration tamamlandı:")
    print(f"  Yüklenen dosya : {total_files}")
    print(f"  Toplam boyut   : {total_bytes / 1024 / 1024:.1f} MB")
    print(f"  Hata           : {len(errors)}")
    if errors:
        print("\nHATA DETAYLARI:")
        for e in errors:
            print(f"  {e}")

    if not dry_run:
        print("\nSONRAKİ ADIM:")
        print("  .env dosyasında şunu değiştirin:")
        print("    STORAGE_BACKEND=local")
        print("    →")
        print("    STORAGE_BACKEND=r2")
        print("  Ardından: sudo systemctl restart paving")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local → R2 storage migration")
    parser.add_argument("--dry-run",      action="store_true", help="Yüklemeden listele")
    parser.add_argument("--delete-local", action="store_true", help="Yükleme sonrası yerel sil")
    args = parser.parse_args()

    if args.delete_local and args.dry_run:
        print("--dry-run ve --delete-local birlikte kullanılamaz.")
        sys.exit(1)

    migrate(dry_run=args.dry_run, delete_local=args.delete_local)
