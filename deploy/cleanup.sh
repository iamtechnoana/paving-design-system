#!/bin/bash
# deploy/cleanup.sh — Eski proje dosyalarını temizler
# =====================================================
# Kural:
#   render.jpg, kurulum_haritasi.png, depth.png  → 90 gün sonra sil
#   teklif.pdf, bom.xlsx, harita.dxf, harita.html → 365 gün sonra sil
#   Proje dizini tamamen boşsa dizini de sil
#
# Cron kurulumu (VPS'te bir kez çalıştır):
#   crontab -e
#   0 3 * * * /home/ubuntu/paving-demo/deploy/cleanup.sh >> /var/log/paving_cleanup.log 2>&1
#
# Manuel çalıştırma (kuru geçiş — silmez, sadece listeler):
#   DRY_RUN=1 bash deploy/cleanup.sh

set -euo pipefail

PROJECTS_DIR="${STORAGE_LOCAL_ROOT:-/data/projects}"
DRY_RUN="${DRY_RUN:-0}"
LOG_DATE=$(date '+%Y-%m-%d %H:%M:%S')

echo "[$LOG_DATE] cleanup.sh başlatıldı — PROJECTS_DIR=$PROJECTS_DIR DRY_RUN=$DRY_RUN"

if [ ! -d "$PROJECTS_DIR" ]; then
    echo "[$LOG_DATE] UYARI: $PROJECTS_DIR bulunamadı, çıkıyor."
    exit 0
fi

# ─── Kısa ömürlü dosyalar (90 gün) ───────────────────────────────────────────
RENDER_PATTERNS=(-name "render.jpg" -o -name "render.jpeg" -o -name "render.png"
                 -o -name "kurulum_haritasi.png" -o -name "depth.png"
                 -o -name "preview.png")

echo "[$LOG_DATE] 90+ günlük render dosyaları taranıyor..."
RENDER_COUNT=0
while IFS= read -r -d '' file; do
    if [ "$DRY_RUN" = "1" ]; then
        echo "  DRY: silinecek → $file"
    else
        rm -f "$file"
        echo "  Silindi: $file"
    fi
    RENDER_COUNT=$((RENDER_COUNT + 1))
done < <(find "$PROJECTS_DIR" -type f \( "${RENDER_PATTERNS[@]}" \) -mtime +90 -print0)

echo "[$LOG_DATE] Render dosyaları: $RENDER_COUNT adet işlendi."

# ─── Uzun ömürlü dosyalar (365 gün) ──────────────────────────────────────────
ARCHIVE_PATTERNS=(-name "teklif.pdf" -o -name "bom.xlsx"
                  -o -name "harita.dxf" -o -name "harita.html"
                  -o -name "kurulum_haritasi.html")

echo "[$LOG_DATE] 365+ günlük arşiv dosyaları taranıyor..."
ARCHIVE_COUNT=0
while IFS= read -r -d '' file; do
    if [ "$DRY_RUN" = "1" ]; then
        echo "  DRY: silinecek → $file"
    else
        rm -f "$file"
        echo "  Silindi: $file"
    fi
    ARCHIVE_COUNT=$((ARCHIVE_COUNT + 1))
done < <(find "$PROJECTS_DIR" -type f \( "${ARCHIVE_PATTERNS[@]}" \) -mtime +365 -print0)

echo "[$LOG_DATE] Arşiv dosyaları: $ARCHIVE_COUNT adet işlendi."

# ─── Boş proje dizinlerini temizle ───────────────────────────────────────────
DIR_COUNT=0
while IFS= read -r -d '' dir; do
    if [ "$DRY_RUN" = "1" ]; then
        echo "  DRY: boş dizin → $dir"
    else
        rmdir "$dir" 2>/dev/null && echo "  Boş dizin silindi: $dir"
    fi
    DIR_COUNT=$((DIR_COUNT + 1))
done < <(find "$PROJECTS_DIR" -mindepth 1 -maxdepth 1 -type d -empty -print0)

echo "[$LOG_DATE] Boş dizinler: $DIR_COUNT adet işlendi."

# ─── Disk durumu ─────────────────────────────────────────────────────────────
DISK_USED=$(du -sh "$PROJECTS_DIR" 2>/dev/null | cut -f1)
DISK_FREE=$(df -h "$PROJECTS_DIR" 2>/dev/null | awk 'NR==2 {print $4}')
echo "[$LOG_DATE] Disk: kullanılan=$DISK_USED boş=$DISK_FREE"
echo "[$LOG_DATE] cleanup.sh tamamlandı."
