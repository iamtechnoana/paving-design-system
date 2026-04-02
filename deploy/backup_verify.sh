#!/usr/bin/env bash
# deploy/backup_verify.sh
# ========================
# Yedek sunucudaki dosya sayısını ve toplam boyutu kontrol eder.
# Manuel çalıştır veya aylık cron'a ekle:
#   0 9 1 * * /opt/paving/deploy/backup_verify.sh >> /var/log/paving_backup.log 2>&1

set -euo pipefail

BACKUP_HOST="${BACKUP_HOST:-}"
BACKUP_PATH="${BACKUP_PATH:-/backup/paving}"
BACKUP_KEY="${BACKUP_KEY:-/root/.ssh/paving_backup}"
LOCAL_ROOT="${LOCAL_ROOT:-/data/projects}"

if [[ -z "$BACKUP_HOST" ]]; then
    echo "BACKUP_HOST ayarlı değil."
    exit 1
fi

echo "=== Yedekleme Doğrulama: $(date '+%Y-%m-%d %H:%M') ==="

echo ""
echo "── Yerel (VPS) ──"
LOCAL_COUNT=$(find "$LOCAL_ROOT" -type f 2>/dev/null | wc -l)
LOCAL_SIZE=$(du -sh "$LOCAL_ROOT" 2>/dev/null | cut -f1)
echo "  Dosya sayısı : $LOCAL_COUNT"
echo "  Toplam boyut : $LOCAL_SIZE"

echo ""
echo "── Yedek Sunucu ($BACKUP_HOST) ──"
ssh -i "$BACKUP_KEY" -o ConnectTimeout=10 "$BACKUP_HOST" \
    "find $BACKUP_PATH -type f 2>/dev/null | wc -l; du -sh $BACKUP_PATH 2>/dev/null | cut -f1"

echo ""
echo "Son proje klasörleri (yedek):"
ssh -i "$BACKUP_KEY" -o ConnectTimeout=10 "$BACKUP_HOST" \
    "ls -lt $BACKUP_PATH/ 2>/dev/null | head -5"
