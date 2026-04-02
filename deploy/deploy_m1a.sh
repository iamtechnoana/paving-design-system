#!/usr/bin/env bash
# deploy/deploy_m1a.sh
# =====================
# Hetzner CX22 (Ubuntu 22.04) üzerinde M1a kurulumu.
# Temiz bir sunucuda tek seferlik çalıştırılır.
#
# Kullanım:
#   scp deploy/deploy_m1a.sh root@SUNUCU_IP:/tmp/
#   ssh root@SUNUCU_IP "bash /tmp/deploy_m1a.sh"
#
# Gereksinimler:
#   - Ubuntu 22.04 LTS (Hetzner minimal image)
#   - Root erişimi
#   - Domain → sunucu IP'ye yönlendirilmiş (A kaydı)
#
# Öncesinde .env dosyasını hazırla (deploy/.env.example'dan kopyala):
#   scp .env root@SUNUCU_IP:/opt/paving/.env

set -euo pipefail

APP_DIR="/opt/paving"
DATA_DIR="/data/projects"
DOMAIN="${DOMAIN:-tasarim.firmaadi.com}"   # ortam değişkeni veya buraya yaz
APP_USER="paving"
PYTHON_VERSION="3.11"

echo "╔══════════════════════════════════════════════════╗"
echo "║  Taş Kaplama Tasarım Sistemi — M1a Deploy        ║"
echo "║  Hetzner CX22 + Ubuntu 22.04                     ║"
echo "╚══════════════════════════════════════════════════╝"
echo ""

# ── 1. Sistem güncellemesi ────────────────────────────────────────────────────
echo "▸ Sistem güncelleniyor..."
apt-get update -qq
apt-get upgrade -y -qq
apt-get install -y -qq \
    python${PYTHON_VERSION} python${PYTHON_VERSION}-venv python3-pip \
    nginx certbot python3-certbot-nginx \
    git curl rsync htop ufw fail2ban libgl1-mesa-glx libglib2.0-0

# ── 2. Uygulama kullanıcısı ───────────────────────────────────────────────────
echo "▸ Kullanıcı oluşturuluyor: $APP_USER"
id "$APP_USER" &>/dev/null || useradd -m -s /bin/bash "$APP_USER"

# ── 3. Uygulama dizini ────────────────────────────────────────────────────────
echo "▸ Dizinler oluşturuluyor..."
mkdir -p "$APP_DIR" "$DATA_DIR"
chown "$APP_USER:$APP_USER" "$APP_DIR" "$DATA_DIR"
chmod 750 "$DATA_DIR"

# ── 4. Kaynak kodunu kopyala (git veya scp sonrası) ───────────────────────────
# Yerel makineden:
#   rsync -av --exclude '__pycache__' --exclude '.env' \
#         ./ root@SUNUCU:$APP_DIR/
echo "▸ Kod bekleniyor: $APP_DIR"
echo "  Eğer kod henüz yüklenmemişse Ctrl+C ile dur, kopyala, tekrar çalıştır."
ls "$APP_DIR/app.py" 2>/dev/null && echo "  ✓ app.py bulundu" || {
    echo "  ✗ $APP_DIR/app.py yok. Kodu kopyalayıp tekrar çalıştırın."
    exit 1
}

# ── 5. Python sanal ortamı + bağımlılıklar ────────────────────────────────────
echo "▸ Python venv kuruluyor..."
sudo -u "$APP_USER" python${PYTHON_VERSION} -m venv "$APP_DIR/venv"
sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install --upgrade pip -q
# GPU bağımlılıklarını atla (M1a'da render yok)
grep -v "torch\|diffusers\|transformers\|accelerate\|controlnet" \
    "$APP_DIR/requirements.txt" > /tmp/requirements_m1a.txt
sudo -u "$APP_USER" "$APP_DIR/venv/bin/pip" install -r /tmp/requirements_m1a.txt -q
echo "  ✓ Bağımlılıklar kuruldu"

# ── 6. systemd servisi ────────────────────────────────────────────────────────
echo "▸ systemd servisi oluşturuluyor..."
cat > /etc/systemd/system/paving.service <<EOF
[Unit]
Description=Taş Kaplama Tasarım Sistemi (Streamlit)
After=network.target

[Service]
User=${APP_USER}
WorkingDirectory=${APP_DIR}
EnvironmentFile=${APP_DIR}/.env
ExecStart=${APP_DIR}/venv/bin/streamlit run app.py \
    --server.port 8501 \
    --server.address 127.0.0.1 \
    --server.headless true \
    --server.enableCORS false \
    --server.enableXsrfProtection true
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable paving
systemctl start paving
echo "  ✓ Servis başlatıldı"

# ── 7. nginx ─────────────────────────────────────────────────────────────────
echo "▸ nginx yapılandırılıyor..."
cp "$APP_DIR/deploy/nginx_files.conf" /etc/nginx/sites-available/paving.conf
# Domain adını güncelle
sed -i "s/tasarim.firmaadi.com/${DOMAIN}/g" /etc/nginx/sites-available/paving.conf
# SSL satırlarını geçici olarak kapat (certbot öncesi)
sed -i 's|ssl_certificate|# ssl_certificate|g' /etc/nginx/sites-available/paving.conf
sed -i 's|ssl_certificate_key|# ssl_certificate_key|g' /etc/nginx/sites-available/paving.conf
sed -i 's|listen 443 ssl http2|listen 80|g' /etc/nginx/sites-available/paving.conf

ln -sf /etc/nginx/sites-available/paving.conf /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
echo "  ✓ nginx aktif (HTTP)"

# ── 8. Güvenlik duvarı ────────────────────────────────────────────────────────
echo "▸ UFW güvenlik duvarı yapılandırılıyor..."
ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow ssh
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
echo "  ✓ UFW aktif"

# ── 8b. fail2ban (SSH brute force koruması) ───────────────────────────────────
echo "▸ fail2ban yapılandırılıyor..."
systemctl enable fail2ban
systemctl start fail2ban
echo "  ✓ fail2ban aktif"

# ── 9. SSL (Let's Encrypt) ────────────────────────────────────────────────────
echo "▸ SSL sertifikası alınıyor: $DOMAIN"
echo "  NOT: Domain A kaydı bu sunucuya yönlendirilmiş olmalı!"
certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos \
    --email admin@"${DOMAIN#*.}" --redirect || {
    echo "  ⚠ certbot başarısız — domain DNS hazır olmayabilir."
    echo "    Manuel olarak çalıştır: certbot --nginx -d $DOMAIN"
}

# ── Özet ─────────────────────────────────────────────────────────────────────
echo ""
echo "╔══════════════════════════════════════════════════╗"
echo "║  M1a Deployment Tamamlandı                       ║"
echo "╠══════════════════════════════════════════════════╣"
echo "║  URL    : https://${DOMAIN}"
echo "║  Log    : journalctl -u paving -f"
echo "║  Restart: systemctl restart paving"
echo "║  Data   : $DATA_DIR"
echo "╚══════════════════════════════════════════════════╝"
echo ""
echo "SONRAKI ADIMLAR:"
echo "  1. $APP_DIR/.env dosyasini duzenle:"
echo "     STORAGE_BASE_URL, FIRMA_ADI, FIRMA_ADRES, FIRMA_VKN, FIRMA_IBAN"
echo "  2. systemctl restart paving"
echo "  3. Cleanup cron kur: crontab -e"
echo "     0 3 * * * $APP_DIR/deploy/cleanup.sh >> /var/log/paving_cleanup.log 2>&1"
echo "  4. Cloudflare Access kur (email OTP)"
echo "  5. Aydin Bey ile M1a testi yap"
echo "  6. M1b icin RunPod endpoint ID'si al → RENDER_API_URL ekle"
