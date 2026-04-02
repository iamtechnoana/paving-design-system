#!/usr/bin/env bash
# deploy/backup.sh
# =================
# /data/projects/ dizinini uzak sunucuya rsync ile yedekler.
# Cron'a ekle (haftalık Pazar 02:00):
#   0 2 * * 0 /opt/paving/deploy/backup.sh >> /var/log/paving_backup.log 2>&1
#
# Gerekli kurulum (bir kez):
#   ssh-keygen -t ed25519 -f /root/.ssh/paving_backup -N ""
#   ssh-copy-id -i /root/.ssh/paving_backup.pub backup@YEDEK_SUNUCU_IP
#
# Ortam değişkenleri (.env veya cron environment'ından):
#   BACKUP_HOST  = backup@192.168.1.100   (yedek sunucu kullanıcı@IP)
#   BACKUP_PATH  = /backup/paving         (yedek sunucuda hedef dizin)
#   BACKUP_KEY   = /root/.ssh/paving_backup
#   LOCAL_ROOT   = /data/projects         (Streamlit'in STORAGE_LOCAL_ROOT)
#   SLACK_WEBHOOK= https://hooks.slack.com/...  (opsiyonel bildirim)

set -euo pipefail

# ── Yapılandırma ──────────────────────────────────────────────────────────────
LOCAL_ROOT="${LOCAL_ROOT:-/data/projects}"
BACKUP_HOST="${BACKUP_HOST:-}"
BACKUP_PATH="${BACKUP_PATH:-/backup/paving}"
BACKUP_KEY="${BACKUP_KEY:-/root/.ssh/paving_backup}"
SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"
LOG_PREFIX="[paving-backup $(date '+%Y-%m-%d %H:%M')]"

# ── Kontroller ────────────────────────────────────────────────────────────────
if [[ -z "$BACKUP_HOST" ]]; then
    echo "$LOG_PREFIX HATA: BACKUP_HOST ayarlı değil. Çıkılıyor."
    exit 1
fi

if [[ ! -d "$LOCAL_ROOT" ]]; then
    echo "$LOG_PREFIX HATA: $LOCAL_ROOT dizini yok."
    exit 1
fi

# ── Yedekleme ─────────────────────────────────────────────────────────────────
echo "$LOG_PREFIX Başlıyor: $LOCAL_ROOT → $BACKUP_HOST:$BACKUP_PATH"
START=$(date +%s)

rsync \
    --archive \
    --compress \
    --delete \
    --checksum \
    --human-readable \
    --stats \
    -e "ssh -i $BACKUP_KEY -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15" \
    "$LOCAL_ROOT/" \
    "$BACKUP_HOST:$BACKUP_PATH/"

EXIT_CODE=$?
END=$(date +%s)
ELAPSED=$(( END - START ))

# ── Sonuç ─────────────────────────────────────────────────────────────────────
if [[ $EXIT_CODE -eq 0 ]]; then
    SIZE=$(du -sh "$LOCAL_ROOT" | cut -f1)
    MSG="✅ Yedekleme tamam ($SIZE, ${ELAPSED}s)"
    echo "$LOG_PREFIX $MSG"
else
    MSG="❌ Yedekleme başarısız (rsync exit: $EXIT_CODE, ${ELAPSED}s)"
    echo "$LOG_PREFIX $MSG"
fi

# ── Slack bildirimi (opsiyonel) ───────────────────────────────────────────────
if [[ -n "$SLACK_WEBHOOK" ]]; then
    curl -s -X POST "$SLACK_WEBHOOK" \
        -H "Content-Type: application/json" \
        -d "{\"text\": \"Paving VPS backup: $MSG\"}" \
        || true   # bildirim hatası yedeklemeyi durdurmaz
fi

exit $EXIT_CODE
