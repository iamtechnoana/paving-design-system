# Taş Kaplama Tasarım Sistemi — Teknik Dokümantasyon
## Baştan Sona Tam Teknik Yapı

---

## BÖLÜM 1 — MEVCUT DURUM (Şu An Çalışan)

### 1.1 Ortam

```
İşletim Sistemi  : Windows 11
GPU              : NVIDIA RTX 3050 4GB Laptop (CUDA 12.1)
Python           : 3.12.x (Anaconda env: "paving")
Proje Klasörü    : C:\Users\90531\Desktop\AGENTLAR\paving-demo\
```

### 1.2 Kurulu Kütüphaneler

```
torch==2.5.1+cu121       # GPU destekli derin öğrenme
diffusers==0.37.1        # Stable Diffusion pipeline
transformers==5.3.0      # HuggingFace model yönetimi
controlnet-aux==0.0.10   # ControlNet preprocessor'lar (MiDaS depth)
accelerate==1.13.0       # GPU bellek optimizasyonu
opencv-python==4.13.0    # Görüntü işleme
numpy                    # Matris/dizi işlemleri
matplotlib               # BoM grafik ve rapor
pillow (PIL)             # Görüntü üretimi (kurulum haritası)
```

### 1.3 Mevcut Dosya Yapısı

```
paving-demo/
├── paving_pipeline.py          ← Ana pipeline (pattern + BoM + grid)
├── sd_controlnet_render.py     ← SD+ControlNet render motoru
├── generate_examples.py        ← 5 demo proje üretici
├── output/
│   ├── examples/
│   │   ├── project_01_terrace_entrance/
│   │   │   ├── site_photo.jpg
│   │   │   ├── sd_render.png
│   │   │   ├── pattern_preview.png
│   │   │   ├── bom_report.png
│   │   │   ├── grid_map.png
│   │   │   └── SUMMARY.jpg
│   │   ├── project_02_garden_pathway/
│   │   ├── project_03_plaza_center/
│   │   ├── project_04_garden_corner/
│   │   └── project_05_entry_foyer/
│   ├── sd_renders/             ← Ham SD render çıktıları
│   └── full_pipeline/          ← SD render → BoM + grid entegre
├── proposal.md
├── proposal_turkce.md
├── sistem_mimarisi.md
├── proje_plani.md
└── teknik_dokuman.md           ← Bu dosya
```

---

## BÖLÜM 2 — MEVCUT PIPELINE TEKNİK DETAYI

### 2.1 SD + ControlNet Render (sd_controlnet_render.py)

**Amaç:** Site fotoğrafına seçilen deseni perspektif koruyarak yapıştırmak.

**Adım adım akış:**

```
1. Site fotoğrafı yüklenir (PNG/JPG)
         ↓
2. MiDaS Depth Estimator → Depth Map üretir
   - Yüzeyin 3D geometrisi gri tonlamalı harita olarak kodlanır
   - Perspektif, eğim, derz hizalaması korunur
         ↓
3. Algoritmik Pattern Grid üretilir (seçilen stile göre)
   - Disintegration: Radyal olasılık alanı + exponential scatter noise
   - Gradient: Diyagonal geçiş + Gaussian noise
   - Halftone: Merkez-uzaklık fonksiyonu + normal noise
   - Pixel Art: Block quantization + mesafe fonksiyonu
         ↓
4. Pattern Grid → 512x512 RGB görsel olarak render edilir
         ↓
5. Site fotoğrafı (%25) + Pattern görseli (%75) blend edilir
   → Conditioning image oluşur
         ↓
6. StableDiffusionControlNetPipeline çalışır:
   - init_image    : Blended conditioning image
   - control_image : Depth map
   - prompt        : "architectural paving, [style] stone pattern..."
   - negative_prompt: "blurry, people, vegetation..."
   - steps         : 28
   - guidance_scale: 7.5
   - controlnet_conditioning_scale: 0.85
         ↓
7. SD render PNG olarak kaydedilir (~25 saniye / RTX 3050)
```

**Kullanılan modeller (HuggingFace, otomatik indirilir):**
```
runwayml/stable-diffusion-v1-5     (~4GB, bir kez indirilir)
lllyasviel/sd-controlnet-depth     (~1.5GB, bir kez indirilir)
lllyasviel/Annotators (MiDaS)      (~500MB, bir kez indirilir)
```

**Mevcut sınırlama:**
- Şu an taş renkleri sabit: siyah (#1a1a1a), gri (#808080), beyaz (#e0e0e0)
- Gerçek taş kataloğu entegrasyonu yapılmadı (web app aşamasında gelecek)

---

### 2.2 Pattern + BoM + Kurulum Haritası (paving_pipeline.py)

**Amaç:** SD render çıktısından veya algoritmik grid'den BoM ve kurulum haritası üretmek.

#### Pattern Üreteci Fonksiyonlar

```python
# Her fonksiyon (rows, cols, seed) alır → numpy grid döner
# Grid değerleri: 0=Siyah, 1=Gri, 2=Beyaz

pattern_disintegration(rows, cols)
# Radyal olasılık alanı: merkez=siyah, dış=beyaz
# dist = sqrt((r-cy)² + (c-cx)²) / max_r
# val  = dist + exponential(0.08) - 0.15

pattern_gradient(rows, cols)
# Diyagonal geçiş: sol-üst=siyah, sağ-alt=beyaz
# val = (r + c) / (rows + cols - 2) + normal(0, 0.08)

pattern_halftone(rows, cols)
# Dairesel: merkez=siyah, kenar=beyaz
# dist = sqrt((r-cy)² + (c-cx)²) / max_r
# val  = dist + normal(0, 0.05)
```

**Yeni desen eklemek için:**
```python
# 1. Yeni fonksiyon yaz
def pattern_yeni_stil(rows, cols, seed=42):
    # ... algoritma ...
    return grid  # numpy array, değerler 0/1/2

# 2. Registry'e ekle
PATTERN_FUNCS = {
    "disintegration": pattern_disintegration,
    "gradient":       pattern_gradient,
    "halftone":       pattern_halftone,
    "yeni_stil":      pattern_yeni_stil,   # ← bunu ekle
}
```

#### BoM Hesaplama

```python
def calculate_bom(grid, paver_w_cm, paver_h_cm):
    paver_m2 = (paver_w_cm / 100) * (paver_h_cm / 100)
    counts = {
        "BLACK": int(np.sum(grid == 0)),
        "GREY":  int(np.sum(grid == 1)),
        "WHITE": int(np.sum(grid == 2)),
    }
    areas = {name: round(cnt * paver_m2, 2) for name, cnt in counts.items()}
    return counts, areas, total, total_area
```

**Çalışma süresi:** < 1 saniye (numpy vektörel işlem)

#### Kurulum Haritası (grid_map.png)

```
Her hücre = 1 fiziksel taş
Hücre içi etiket: B=Siyah, G=Gri, W=Beyaz
Satır numaraları: Sol kenar, 5'er aralık
Sütun numaraları: Üst kenar, 5'er aralık
Legend: Alt kısım, renk açıklamaları
Çıktı: PNG, 150 DPI, A1/A0 baskıya hazır
```

---

### 2.3 Demo Örnekleri (generate_examples.py)

5 farklı senaryo, her biri tam pipeline çalıştırır:

| # | Alan | Desen | Taş | Grid | Toplam |
|---|---|---|---|---|---|
| 1 | 8×6m | Disintegration | 20×20cm | 40×30 | 1.200 |
| 2 | 4×12m | Gradient | 20×40cm | 20×30 | 600 |
| 3 | 10×10m | Halftone | 30×30cm | 33×33 | 1.089 |
| 4 | 6×5m | Pixel Art | 20×20cm | 30×25 | 750 |
| 5 | 5×8m | Disintegration | 10×10cm | 50×80 | 4.000 |

**Her proje çıktısı:**
- `site_photo.jpg` — Sentetik site fotoğrafı (CV2 ile üretildi)
- `sd_render.png` — SD+ControlNet render
- `pattern_preview.png` — Algoritmik desen önizleme
- `bom_report.png` — Pasta grafik + tablo
- `grid_map.png` — Kurulum haritası
- `SUMMARY.jpg` — 4 çıktı tek görselde (1400×900px)

---

## BÖLÜM 3 — YAPILACAK: WEB UYGULAMASI

### 3.1 Genel Mimari

```
┌─────────────────────────────────────────────────────┐
│  KULLANICI TARAYICISI                               │
│  (ofisten, evden, telefondan)                       │
└──────────────────┬──────────────────────────────────┘
                   │ HTTPS
                   ▼
┌─────────────────────────────────────────────────────┐
│  CLOUDFLARE ACCESS (email OTP auth)                 │
│  tasarim.firmaadi.com                               │
└──────────────────┬──────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────┐
│  VPS — Hetzner/DigitalOcean (~$5/ay)                │
│  ├── nginx reverse proxy                            │
│  ├── systemd service (7/24)                         │
│  ├── Streamlit App (port 8501, CPU only)            │
│  │   ├── UI katmanı                                 │
│  │   ├── paving_pipeline.py (BoM, grid)             │
│  │   └── render_api.py (HTTP POST → GPU API)        │
│  ├── n8n bağlantısı (Cloud Starter - $20/ay)        │
│  └── Taş kataloğu (catalog.json / SQLite)           │
└──────────────────┬──────────────────────────────────┘
                   │ HTTP POST (render isteği)
                   ▼
┌─────────────────────────────────────────────────────┐
│  GPU CLOUD API                                      │
│  RunPod Serverless VEYA Replicate                   │
│  ├── SD v1.5 + ControlNet                           │
│  ├── 16-24GB VRAM (kısıt yok)                       │
│  └── ~$0.03/render (kullanım başına)                │
└──────────────────┬──────────────────────────────────┘
                   │ render sonucu → VPS → kullanıcı
                   ▼
          n8n Webhook tetikler
                   ▼
┌─────────────────────────────────────────────────────┐
│  n8n CLOUD ($20/ay)                                 │
│  ├── Akış 1: Teklif maili → müşteri                 │
│  ├── Akış 2: Muhasebe maili + Excel → muhasebe      │
│  └── CRM güncelleme (webhook)                       │
└─────────────────────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────┐
│  CRM — Proje takip panosu (free tier)               │
│  ⚠️  Hangi CRM: Aydın Bey'e sorulacak              │
│     HubSpot Free / Bitrix24 Free / Zoho Free        │
│  Durum: Hazırlandı→Gönderildi→Onaylandı→Üretimde   │
│  Airtable ÇIKARILDI → $20/ay tasarruf               │
└─────────────────────────────────────────────────────┘
```

---

### 3.2 Streamlit Uygulama Akışı (Sayfa Sayfa)

#### Sayfa 1 — Proje Girişi
```
- Müşteri adı, proje adı, tarih
- Site fotoğrafı yükleme (JPG/PNG)
- Alan girişi: en(m) × boy(m) manuel — grid otomatik hesaplanır
    [A] Seçenek A: DXF/DWG yükle → M2
    [C] Seçenek C: AI otomatik tespit → M3 (ihtiyaca göre değerlendirilir)
```

#### Sayfa 2 — Taş Seçimi
```
- 20 taş görselli grid olarak gösterilir
- Her taş kartı: fotoğraf + isim + boyut seçenekleri + m² fiyatı
- 2-3 taş seçilebilir (pattern için renk eşleme)
- Seçilen taşlar: Koyu / Orta / Açık rollere atanır
```

#### Sayfa 3 — Desen Seçimi
```
- Desen küçük önizlemeleri gösterilir
- [Disintegration] [Gradient] [Halftone] [Pixel Art]
- [AI Öner] butonu → site fotoğrafı stiline göre öneri (Phase 3)
- Desen yoğunluğu slider (az ↔ çok)
```

#### Sayfa 4 — Render
```
- "Render Oluştur" butonu
- Progress bar (SD 28 adım)
- Sonuç görseli ekranda
- Beğenilmezse: "Yeniden Dene" (farklı seed ile)
- Onaylandıysa: "Devam Et" →
```

#### Sayfa 5 — Çıktılar + Teklif
```
- Render görseli
- BoM tablosu (taş adı, adet, m², fiyat, KDV, toplam)
- Kurulum haritası önizleme
- İndir: [Render PNG] [BoM PDF] [Kurulum Haritası PDF] [Tümünü ZIP]
- Teklif fiyatı: otomatik hesaplı, düzenlenebilir
- "Teklifi Gönder" butonu → n8n tetikler
```

---

### 3.3 Eş Zamanlı Kullanım — Render Kuyruğu

**Sorun:** İki kullanıcı aynı anda render isterse tek GPU kilitlenir.

**Çözüm:** Basit FIFO kuyruğu

```python
import queue
import threading

render_queue = queue.Queue()

def render_worker():
    while True:
        job = render_queue.get()
        # SD render çalıştır
        render_queue.task_done()

# Arka planda tek worker thread
threading.Thread(target=render_worker, daemon=True).start()

# Kullanıcı render istediğinde
render_queue.put(job)
st.info("Sırada X istek var, bekleniyor...")
```

**Kullanıcı deneyimi:** "Render kuyruğa alındı, sıra: 2" mesajı gösterilir.

---

### 3.4 Kimlik Doğrulama

**Mimari karar: Cloudflare Access (uygulama katmanında auth yok)**

VPS doğrudan domain'e bağlı (Cloudflare Tunnel yok).
Cloudflare Access VPS'in önüne konulur → email OTP ile korunur.

```
İstek → Cloudflare Access (email OTP) → VPS nginx → Streamlit
```

- Cloudflare Access ücretsiz, 50 kullanıcıya kadar
- Kurulum ~15 dakika, Cloudflare dashboard'dan yapılır, kod değişikliği yok
- İzin verilen email listesi dashboard'dan yönetilir
- 2FA, brute force koruması, session yönetimi Cloudflare tarafından karşılanır
- `streamlit-authenticator` kütüphanesi **kullanılmıyor**

**Kurulum adımları (M1a deployment'ında yapılacak):**
```
1. Cloudflare dashboard → Access → Applications → Add an application
2. Application type: Self-hosted
3. Domain: tasarim.firmaadi.com (VPS IP'ye yönlendirilmiş)
4. Policy: Email → izin verilen adresler listesi
5. Bitti — artık URL'ye erişim önce email OTP istiyor
```

---

### 3.5 Taş Kataloğu Yapısı (catalog.json)

```json
{
  "stones": [
    {
      "id": "TAS-001",
      "ad": "Granit Siyah",
      "renk_hex": "#1a1a1a",
      "renk_rgb": [26, 26, 26],
      "ton": "koyu",
      "boyutlar": ["20x20", "30x30", "40x40", "20x40"],
      "varsayilan_boyut": "20x20",
      "gorsel": "katalog/granit_siyah.jpg",
      "fiyat_m2": 85.0,
      "stok": true,
      "aciklama": "Siyah granit, parlak yüzey"
    }
  ]
}
```

**Yeni taş eklemek (Phase 1 — elle):**
1. Taş fotoğrafını `katalog/` klasörüne koy
2. `catalog.json` dosyasına yeni obje ekle
3. Sistemi yeniden başlat

**Yeni taş eklemek (Phase 3 — Admin Panel):**
- Streamlit admin sayfasında form doldur
- Fotoğraf yükle
- Kaydet → catalog.json güncellenir otomatik

---

### 3.6 Streamlit → CRM Entegrasyon Yöntemi

**Karar: M1'de manuel (seçenek 3), M2'de doğrudan API (seçenek 1)**

| | Seçenek 1 — CRM API | Seçenek 2 — n8n aracı | Seçenek 3 — Manuel |
|---|---|---|---|
| **Nasıl** | `hubspot.crm.deals.create()` | Streamlit → n8n → CRM | PDF/render indir, CRM'e elle gir |
| **İş yükü** | 10-15 saat (API entegrasyon) | 3-5 saat | 0 saat |
| **CRM bağımlılığı** | Yüksek (her CRM farklı) | Orta (n8n node değişir) | Yok |
| **Hata riski** | Düşük (otomatik) | Düşük | Yüksek (çift iş) |
| **M1'de kullanım** | ✗ | ✗ | **✅ Geçici çözüm** |
| **M2'de kullanım** | **✅ Hedef** | ✗ (gereksiz katman) | ✗ |

> **n8n aracı (seçenek 2) neden elendi:** Streamlit'ten webhook atmak n8n'i sadece bir pass-through olarak kullanmak demek — doğrudan CRM API'ye gitmekten daha az güvenilir, ek gecikme ekliyor, n8n bağımlılığı yaratıyor. n8n'in değeri CRM → muhasebe otomasyonunda, Streamlit → CRM köprüsünde değil.

---

### 3.6b Sorumluluk Ayrımı: Streamlit / CRM / n8n

```
┌─────────────────────┐    ┌─────────────────────┐    ┌─────────────────────┐
│     STREAMLİT       │    │        CRM          │    │        n8n          │
│   (Tasarım Aracı)   │    │  (Satış Sürecinin   │    │  (Muhasebe          │
│                     │    │      Sahibi)        │    │   Otomasyonu)       │
├─────────────────────┤    ├─────────────────────┤    ├─────────────────────┤
│ • Render üret       │    │ • Teklif oluştur    │    │ • Muhasebe maili    │
│ • BoM hesapla       │    │ • Müşteriye gönder  │    │ • Excel BoM üret    │
│ • Kurulum haritası  │    │ • Takip et          │    │ • Sipariş kaydı     │
│ • PDF/Excel indir   │    │ • Durum güncelle    │    │                     │
│ • CRM'e kaydet →   │    │ • Onay al           │    │ ← CRM webhook ile   │
│   [tek çıkış noktası│    │ → Webhook gönder →  │    │   tetiklenir        │
└─────────────────────┘    └─────────────────────┘    └─────────────────────┘
```

**Kritik fark:** Streamlit artık doğrudan mail göndermez. Teklif gönderme CRM'in işi.

---

### 3.7 Yeni Akış (6 Adım)

```
1. Streamlit'te tasarım tamamlanır
   → render + BoM + kurulum haritası hazır
   → dosyalar storage'a kaydedildi (render.jpg, teklif.pdf, bom.xlsx)

2. "CRM'e Kaydet" butonuna basılır
   → Streamlit → n8n /webhook/crm-kaydet → CRM API
   → CRM'de yeni fırsat/teklif oluşur:
      müşteri bilgileri, render URL, BoM, fiyat, storage linkleri

3. Satışçı CRM üzerinden teklifi müşteriye gönderir
   → CRM'in kendi mail/WhatsApp entegrasyonu kullanılır
   → Streamlit bu adımda pasif

4. Müşteri onay verir (telefon / WhatsApp / mail)
   → Satışçı CRM'de durumu "Onaylandı" olarak işaretler

5. CRM webhook tetiklenir → n8n /webhook/onaylandi
   → Streamlit bu adımda pasif

6. n8n muhasebe otomasyonu çalışır:
   → Excel BoM dosyası oluşturulur
   → Muhasebeye mail gönderilir (Excel ekte)
```

---

### 3.8 n8n Akış Detayı (Güncel)

#### Akış 1 — CRM Kaydı (M1: Manuel / M2: Doğrudan API)

**M1 — Manuel akış (geçici):**
```
Streamlit → PDF + render indir
Satışçı → CRM'e elle girer
```

**M2 — Doğrudan CRM API (kalıcı):**
```python
# CRM seçimine göre — HubSpot örneği:
from hubspot import HubSpot
client = HubSpot(access_token=HUBSPOT_TOKEN)
client.crm.deals.basic_api.create(SimplePublicObjectInputForCreate(
    properties={
        "dealname":   f"{musteri_adi} — {proje_adi}",
        "amount":     str(toplam_tutar),
        "dealstage":  "appointmentscheduled",  # "Teklif Hazırlandı"
        "render_url": render_url,
        "pdf_url":    teklif_pdf_url,
    }
))

# Bitrix24 örneği:
requests.post(f"{BITRIX_WEBHOOK}/crm.deal.add.json", json={
    "fields": {"TITLE": proje_adi, "OPPORTUNITY": toplam_tutar, ...}
})
```
> ⚠️ CRM seçimi belli olmadan M2 kodu yazılamaz. 10-15 saat iş kalemi.
> n8n bu akışta kullanılmaz — doğrudan CRM API çağrısı yapılır.

#### Akış 2 — Muhasebe Bildirimi (CRM → Muhasebe)

```
Tetikleyici: CRM Webhook → POST /webhook/onaylandi
  (Satışçı CRM'de "Onaylandı" işaretleyince CRM otomatik gönderir)
    ↓
Veri: {
  project_id, siparis_no, musteri_adi, musteri_vkn,
  toplam_tutar, kdv, toplam_kdvli, bom_xlsx_url, tarih
}
    ↓
Node 1: HTTP Request → bom_xlsx_url'den Excel indir
    ↓
Node 2: Email (SMTP) →
  Kime    : muhasebe@firmaadi.com
  Konu    : "Yeni Onaylanan Sipariş - [siparis_no]"
  İçerik  : Sipariş özeti HTML
  Ekler   : bom_[siparis_no].xlsx
```

> Bu akış CRM seçiminden bağımsız — tetikleyici sadece bir webhook POST'tur.
> CRM seçimi belli olmasa da akışın muhasebe kısmı önceden yazılabilir.

---

### 3.7 Deployment Adımları (VPS + GPU Cloud API)

Toplam tahmini süre: **~2 saat** (M1a güvenlik dahil)

---

#### ADIM 1 — VPS Hazırlık (~10 dk)

```bash
# Hetzner/DigitalOcean: Ubuntu 22.04 LTS, 2 vCPU, 2GB RAM, 40GB disk
# Oluşturma sırasında SSH public key ekle

# İlk bağlantı
ssh root@<VPS_IP>

# Sistem güncelle
apt update && apt upgrade -y

# Uygulama kullanıcısı oluştur (root ile çalışma)
adduser ubuntu
usermod -aG sudo ubuntu
```

---

#### ADIM 2 — SSH Güvenliği (~10 dk)

```bash
# /etc/ssh/sshd_config içinde şu satırları ayarla:
PasswordAuthentication no      # şifre ile giriş kapat
PermitRootLogin no              # root SSH girişini kapat
PubkeyAuthentication yes        # key-only

sudo systemctl restart ssh

# Test: yeni terminalde key ile bağlan, sonra root şifresi ile dene (reddedilmeli)
```

> **Not:** Key'i kaybetmeden önce VPS provider panelinden "Emergency Console" erişimi olduğunu doğrula.

---

#### ADIM 3 — UFW Firewall (~5 dk)

```bash
sudo apt install ufw -y

# Varsayılan: her şeyi reddet
sudo ufw default deny incoming
sudo ufw default allow outgoing

# Sadece gerekli portlar
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 80/tcp    # HTTP (Let's Encrypt challenge + redirect)
sudo ufw allow 443/tcp   # HTTPS

sudo ufw enable
sudo ufw status verbose

# Beklenen çıktı:
# 22/tcp   ALLOW IN   Anywhere
# 80/tcp   ALLOW IN   Anywhere
# 443/tcp  ALLOW IN   Anywhere
```

---

#### ADIM 4 — fail2ban (~5 dk)

```bash
sudo apt install fail2ban -y

# /etc/fail2ban/jail.local oluştur:
cat > /etc/fail2ban/jail.local << 'EOF'
[DEFAULT]
bantime  = 1h
findtime = 10m
maxretry = 5

[sshd]
enabled = true
port    = ssh
logpath = %(sshd_log)s
backend = %(sshd_backend)s
EOF

sudo systemctl enable fail2ban
sudo systemctl start fail2ban

# Kontrol
sudo fail2ban-client status sshd
```

---

#### ADIM 5 — Uygulama Kurulumu (~20 dk)

```bash
su - ubuntu

# Python ortamı
sudo apt install python3.11 python3.11-venv python3-pip git -y
python3.11 -m venv ~/.venv
source ~/.venv/bin/activate

# Kod
git clone <repo_url> paving-demo
cd paving-demo
pip install -r requirements.txt

# Proje dizini
sudo mkdir -p /data/projects
sudo chown ubuntu:ubuntu /data/projects

# Ortam değişkenleri: /home/ubuntu/paving-demo/.env
STORAGE_BACKEND=local
STORAGE_LOCAL_ROOT=/data/projects
STORAGE_BASE_URL=https://tasarim.firmaadi.com/files
RENDER_API_URL=https://api.runpod.io/v2/<endpoint_id>
RUNPOD_API_KEY=<api_key>
```

---

#### ADIM 6 — systemd Servisi (~5 dk)

```ini
# /etc/systemd/system/paving.service
[Unit]
Description=Paving Streamlit App
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/paving-demo
EnvironmentFile=/home/ubuntu/paving-demo/.env
ExecStart=/home/ubuntu/.venv/bin/streamlit run app.py \
    --server.port 8501 \
    --server.address 127.0.0.1 \
    --server.headless true
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable paving
sudo systemctl start paving
sudo systemctl status paving
```

> `--server.address 127.0.0.1` kritik — Streamlit'i sadece localhost'a bağlar,
> dışarıdan doğrudan erişim mümkün olmaz.

---

#### ADIM 7 — nginx + SSL (~15 dk)

```bash
sudo apt install nginx certbot python3-certbot-nginx -y

# /etc/nginx/sites-available/paving
server {
    listen 80;
    server_name tasarim.firmaadi.com;
    # Let's Encrypt challenge için zorunlu, sonrası HTTPS redirect
    location /.well-known/acme-challenge/ { root /var/www/html; }
    location / { return 301 https://$host$request_uri; }
}

server {
    listen 443 ssl http2;
    server_name tasarim.firmaadi.com;

    ssl_certificate     /etc/letsencrypt/live/tasarim.firmaadi.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tasarim.firmaadi.com/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    ssl_ciphers         HIGH:!aNULL:!MD5;

    # Streamlit reverse proxy
    location / {
        proxy_pass         http://127.0.0.1:8501;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade $http_upgrade;
        proxy_set_header   Connection "upgrade";
        proxy_set_header   Host $host;
        proxy_read_timeout 120s;  # render süresi için yeterli
    }

    # Storage dosyaları
    location /files/ {
        alias /data/projects/;
        autoindex off;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/paving /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx

# SSL sertifikası al (Cloudflare DNS proxy KAPALI olmalı, sonra açılır)
sudo certbot --nginx -d tasarim.firmaadi.com

# Otomatik yenileme testi
sudo certbot renew --dry-run
```

---

#### ADIM 8 — Cloudflare Access (~15 dk)

VPS IP'sini gizler + email OTP katmanı ekler. Ücretsiz, kod değişikliği yok.

```
1. Cloudflare DNS: A kaydı → VPS IP  [Proxy: ON (turuncu bulut)]
   → Gerçek IP gizlenir, Cloudflare CDN üzerinden geçer

2. Cloudflare Zero Trust → Access → Applications → Add
   Application type: Self-hosted
   Domain: tasarim.firmaadi.com
   Policy: Email OTP → izin verilen e-posta adresleri

3. Sonuç:
   tasarim.firmaadi.com → Cloudflare Access (OTP) → nginx → Streamlit
   Cloudflare olmadan doğrudan VPS IP:443 → nginx cevap verir ama
   Streamlit'e ulaşmak için yine de Cloudflare Access gerekir (nginx'e
   Cloudflare IP check eklenebilir, isteğe bağlı)
```

---

#### ADIM 9 — Streamlit Authenticator (opsiyonel, iç yedek) (~10 dk)

Cloudflare Access yeterli. Ek katman istenirse:

```bash
pip install streamlit-authenticator
```

```python
# app.py başına ekle
import streamlit_authenticator as stauth
import yaml

with open("auth.yaml") as f:
    config = yaml.safe_load(f)

authenticator = stauth.Authenticate(
    config["credentials"], config["cookie"]["name"],
    config["cookie"]["key"], config["cookie"]["expiry_days"],
)
name, auth_status, username = authenticator.login("Giriş", "main")

if auth_status is False:
    st.error("Kullanıcı adı veya şifre hatalı")
    st.stop()
elif auth_status is None:
    st.warning("Lütfen giriş yapın")
    st.stop()
```

> Cloudflare Access + fail2ban + SSH key-only genellikle yeterlidir.
> streamlit-authenticator sadece "kullanıcı bazlı log" gerekirse ekle.

---

#### ADIM 10 — GPU API Entegrasyon (M1b)

```bash
# RunPod Endpoint oluştur → endpoint_id al
# .env dosyasını güncelle:
RENDER_API_URL=https://api.runpod.io/v2/<endpoint_id>
RUNPOD_API_KEY=<api_key>

# Servisi yeniden başlat
sudo systemctl restart paving

# Test
curl -X POST https://tasarim.firmaadi.com  # Cloudflare Access OTP sorar
```

---

#### Güvenlik Katmanları Özeti

```
İnternet
   ↓
Cloudflare CDN + Access (email OTP)   ← gerçek IP gizli
   ↓
UFW Firewall (sadece 80/443/22)
   ↓
fail2ban (SSH brute force koruması)
   ↓
nginx (SSL termination, reverse proxy)
   ↓
Streamlit (127.0.0.1:8501, dışarıya kapalı)
   ↓
[opsiyonel] streamlit-authenticator
```

---

## BÖLÜM 3.8 — DOSYA DEPOLAMA STRATEJİSİ

### Mimari

Streamlit kodu storage backend'i doğrudan bilmez. Tek arayüz:

```python
from core.storage import get_storage
s = get_storage()
url = s.save("2026-03_ahmet-kaya_042", "render.jpg", png_bytes)
url = s.get_url("2026-03_ahmet-kaya_042", "teklif.pdf")
```

Backend seçimi `.env` değişkeniyle yapılır — kod değişmez:

```
STORAGE_BACKEND=local   → /data/projects/<id>/<file>  (M1)
STORAGE_BACKEND=r2      → R2 bucket: paving-files/<id>/<file>  (M2)
```

### M1 — Yerel Disk (Hetzner CX22)

```
/data/projects/
└── 2026-03_ahmet-kaya_042/
    ├── render.jpg          ← SD render (90 gün → silinir)
    ├── kurulum_haritasi.png
    ├── teklif.pdf          ← 365 gün → silinir
    └── bom.xlsx
```

**Kapasite hesabı:**

| Kalem | Boyut |
|---|---|
| Disk toplam | 40 GB |
| OS + bağımlılıklar | ~12 GB |
| Kullanılabilir | ~28 GB |
| Ortalama proje boyutu | ~15 MB (render + PDF + Excel) |
| Kapasite | ~1.800 proje |
| Cleanup sonrası efektif | pratik olarak sınırsız |

**nginx `/files/` servisi:** `deploy/nginx_files.conf`

n8n ve CRM URL tabanlı erişir:
```
https://tasarim.firmaadi.com/files/2026-03_ahmet-kaya_042/teklif.pdf
```

### Otomatik Temizlik (cron)

`deploy/cleanup.sh` — VPS'te cron ile çalışır (`0 3 * * *`):

| Dosya | Saklama süresi |
|---|---|
| `render.jpg`, `*.png` (render/önizleme) | 90 gün |
| `teklif.pdf`, `bom.xlsx`, `*.dxf`, `*.html` | 365 gün |
| Boş proje dizinleri | Her gece temizlenir |

```bash
# Cron kurulumu (VPS'te bir kez):
crontab -e
# Eklenecek satır:
0 3 * * * /home/ubuntu/paving-demo/deploy/cleanup.sh >> /var/log/paving_cleanup.log 2>&1

# Kuru geçiş (silmeden ne silineceğini göster):
DRY_RUN=1 bash deploy/cleanup.sh
```

### M2 Geçişi → Cloudflare R2

**Ne zaman:** disk %70 dolu iken veya M2 milestone'da.

**Geçiş adımları:**

```bash
# 1. .env'e R2 kimlik bilgilerini ekle
R2_ACCOUNT_ID=<account_id>
R2_ACCESS_KEY=<access_key_id>
R2_SECRET_KEY=<secret_access_key>
R2_BUCKET=paving-files
R2_PUBLIC_URL=https://files.firmaadi.com

# 2. Migration scriptini çalıştır (kuru geçiş)
DRY_RUN=1 python deploy/migrate_to_r2.py

# 3. Gerçek migration + yerel silme
python deploy/migrate_to_r2.py --delete-local

# 4. Backend'i değiştir
# .env: STORAGE_BACKEND=local  →  STORAGE_BACKEND=r2

# 5. Servisi yeniden başlat
sudo systemctl restart paving
```

`deploy/migrate_to_r2.py` — her proje dosyasını R2'ye yükler, DB'deki `render_url` ve `files` alanlarını günceller, yüklemeyi doğrular.

**Maliyet:** Cloudflare R2 — 10 GB depolama ücretsiz, sonrası $0.015/GB/ay.

---

## BÖLÜM 4 — AÇIK KALAN KONULAR

### 4.1 Aydın Bey'den Beklenecekler

| Öncelik | # | Bilgi | Neden Gerekli | Hangi Aşama |
|---|---|---|---|---|
| 🔴 Şart | 1 | 20 taş kataloğu (isim, renk, boyut, fiyat) | Sistemin temeli | M1 başlamak için şart |
| 🔴 Şart | 2 | Gerçek site fotoğrafı (1-2 adet) | Pipeline kalibrasyon | M1 test |
| 🟡 M2 öncesi | 3 | **CRM kararı** (4.2'ye bak) | M2 scope ve fiyat kilitlenemez | M2 başlamak için şart |
| 🟡 M2 öncesi | 4 | **Muhasebe programı** (4.4'e bak) | Excel format + tetikleyici | M2 başlamak için şart |
| 🟡 M2 öncesi | 5 | Firma logosu (PNG) | Teklif PDF | M2 |
| 🟡 M2 öncesi | 6 | Firma VKN, adres, IBAN | Teklif PDF + Excel | M2 |
| 🟡 M2 öncesi | 7 | Muhasebe mail adresi | n8n akışı | M2 |
| 🟡 M2 öncesi | 8 | SMTP bilgileri (host, port, kullanıcı, şifre) | n8n mail | M2 |
| 🟢 Esnek | 9 | Sistem dili tercihi (TR/EN) | Arayüz | M1 |

---

### 4.2 ⚠️ M2 Blocker: CRM Kararı

**Durum:** Aydın Bey CRM kullanmak istiyor, hangi CRM olduğu belli değil.

**Neden kritik:**

| Etki | Açıklama |
|---|---|
| Entegrasyon kodu | Her CRM'in REST API'si farklı — n8n node'ları değişir |
| Webhook desteği | Bazı CRM'ler webhook destekler (onay → otomatik bildirim), bazıları desteklemez |
| Veri modeli | CRM'de hangi alanlar var → n8n payload yapısı değişir |
| M2 süresi | Webhook varsa ~5 saat, yoksa poll mekanizması yazılır ~+8 saat |
| M2 fiyatı | CRM belli olmadan scope kilitlenemez, $1,800 tahmini değişebilir |

**Sorulacak sorular (Aydın Bey ile görüşmede):**

```
1. Şu an CRM kullanıyor musunuz? Hangisi?
   → Varsa: Hangi plan? API/webhook erişiminiz var mı?

2. Kullanmıyorsa: HubSpot Free önerir miyiz?
   → Sınırsız müşteri, Türkçe UI, webhook desteği var, ücretsiz
   → Alternatifleri: Bitrix24 Free (5 kullanıcı), Zoho CRM Free (3 kullanıcı)

3. CRM'i kimler kullanacak?
   → Sadece satış mı? Muhasebe de mi? → kullanıcı sayısı free tier'ı etkiler

4. Müşteri onayı bugün nasıl geliyor?
   → Telefon / WhatsApp / mail?
   → CRM entegrasyonu bu akışı dijitalleştirmeli mi, yoksa sadece kayıt mı tutacak?
```

**Olası senaryolara göre M2 yaklaşımı:**

| Senaryo | n8n Yapısı | Ek Süre |
|---|---|---|
| HubSpot Free (önerilen) | n8n HubSpot node — kayıt oluştur / güncelle | 0 |
| Bitrix24 | n8n Bitrix24 node | 0 |
| Zoho CRM | n8n Zoho CRM node | 0 |
| Bilinmeyen / özel CRM | n8n HTTP Request node — REST API çağrısı | +4 saat |
| CRM yok, webhook yok | n8n → Google Sheets veya Airtable fallback | +2 saat |
| CRM yok, CRM istemez | Sistem içinde basit proje listesi (Streamlit sayfası) | M3'e taşı |

**Karar verilene kadar:** M2'de CRM entegrasyonu yerine n8n akışlarının geri kalanı (mail + Excel) tamamlanır. CRM bağlantısı ayrı bir iş kalemi olarak eklenir.

---

### 4.3 Mimari Kararlar Bekleyen

| Konu | Seçenekler | Etki | Karar |
|---|---|---|---|
| **CRM seçimi** | HubSpot / Bitrix24 / Zoho / Bilinmiyor | M2 scope + fiyat | ⚠️ Belirsiz |
| **Muhasebe programı** | Luca / Paraşüt / Logo / Excel / e-fatura | Excel format + tetikleyici | ⚠️ Belirsiz |
| **CRM webhook planı** | HubSpot Free sınırlı / Bitrix24 tam / Zoho sınırlı | n8n akış #2 tetikleyicisi | ⚠️ CRM'e bağlı |
| Render beğenilmezse? | Kaç kez yeniden dene hakkı var | UX + RunPod maliyet | Belirsiz |
| Mobil öncelik var mı? | Streamlit masaüstü odaklı | Mobil için ayrı geliştirme gerekir | Sorulmadı |

---

### 4.4 ⚠️ M2 Blocker: Muhasebe Programı ve Excel Formatı

**Durum:** Muhasebeye "Excel gönderilecek" yazıyor ama hangi program, hangi format, ne zaman belli değil.

#### Sorulacak sorular:

```
1. Muhasebe hangi programı kullanıyor?
   → Luca / Paraşüt / Logo / Mikro / Zirve / e-Dönüşüm / Düz Excel?
   → Her birinin import formatı farklı — bu cevap Excel şablonunu belirler

2. Excel'de hangi alanlar kesinlikle olmalı?
   → Teklif aşamasında bazı bilgiler belli olmayabilir:
      ✅ Her zaman var: müşteri adı, proje, taş listesi, m², tutar, KDV
      ⚠️ Onay sonrası netleşir: ödeme vadesi, IBAN, VKN, vergi dairesi
   → Muhasebe hangi aşamada bildirim istiyor?

3. e-Fatura entegrasyonu gerekiyor mu?
   → Türkiye'de e-fatura zorunluluğu: yıllık 3M TL üzeri ciro
   → Varsa: tamamen farklı scope (GİB entegrasyonu), M2'ye sığmaz → M3 veya ayrı proje

4. Onay bildirimi tetikleyicisi:
   → CRM'de "Onaylandı" → otomatik mı?
   → Yoksa muhasebe her sabah toplu mail mi alacak?
```

#### Muhasebe programına göre M2 yaklaşımı:

| Program | Format | n8n Entegrasyonu | Ek Süre |
|---|---|---|---|
| **Düz Excel** | openpyxl, özel şablon | E-posta eki olarak gönder | 0 — zaten planlandı |
| **Paraşüt** | CSV import veya API | Paraşüt API — fatura oluştur | +8 saat |
| **Logo / Mikro** | CSV/XML import formatı | Dosya üret, FTP/mail ile ilet | +4 saat |
| **Luca** | CSV import | Dosya üret, mail ile ilet | +3 saat |
| **e-Fatura** | UBL-TR XML (GİB standardı) | Tamamen farklı scope | M3+ / ayrı proje |

#### Excel alanları — teklif vs. onay aşaması:

| Alan | Teklif aşamasında | Onay sonrasında |
|---|---|---|
| Müşteri adı / firma | ✅ var | ✅ var |
| Proje adı / adresi | ✅ var | ✅ var |
| Taş listesi (ad, adet, m², fiyat) | ✅ var | ✅ var |
| KDV hariç / dahil toplam | ✅ var | ✅ var |
| VKN / vergi dairesi | ⚠️ girilmişse | ✅ genelde var |
| IBAN | ❌ teklif formunda yok | ✅ firma sabit verisi |
| Ödeme vadesi | ❌ müşteriyle konuşulmadan bilinmez | ✅ onay sırasında kararlaşır |
| Sipariş no | ✅ otomatik üretilir | ✅ |
| Teslimat adresi | ❌ | ✅ |

**Öneri:** Excel iki bölüm — üst kısım teklif verisi (hemen dolabilir), alt kısım ödeme/fatura verisi (onay sonrası elle tamamlanır). Muhasebe onay mailini aldığında alt kısmı doldurur.

#### CRM webhook planı (CRM seçimine bağlı):

| CRM | Ücretsiz planda webhook | Not |
|---|---|---|
| HubSpot Free | ⚠️ Sınırlı (sadece form/contact) | Deal webhook → Starter $20/ay gerekir |
| HubSpot Starter | ✅ Tam workflow + webhook | $20/ay — bütçeye eklenebilir |
| Bitrix24 Free | ✅ Tam webhook desteği | Ücretsiz, kısıtsız |
| Zoho CRM Free | ⚠️ Workflow yok | Standard $14/ay gerekir |

> **Kritik:** HubSpot Free seçilirse "Onaylandı → otomatik bildirim" çalışmaz.
> Ya Bitrix24'e yönlendir (ücretsiz + webhook) ya da HubSpot Starter ($20/ay) öner.

---

## BÖLÜM 5 — TEKNOLOJİ YIĞINI (STACK) ÖZET

| Katman | Araç | Versiyon | Maliyet | Durum |
|---|---|---|---|---|
| GPU Runtime | PyTorch CUDA | 2.5.1+cu121 | $0 | ✅ Kurulu |
| AI Render | Stable Diffusion v1.5 | — | $0 | ✅ Çalışıyor |
| Perspektif | ControlNet Depth | — | $0 | ✅ Çalışıyor |
| Görüntü işleme | OpenCV | 4.13 | $0 | ✅ Kurulu |
| BoM + Grid | Mevcut pipeline | — | $0 | ✅ Çalışıyor |
| Web Arayüzü | Streamlit | latest | $0 | 🔲 Yapılacak |
| Alan çizimi | streamlit-drawable-canvas | — | $0 | 🔲 Yapılacak |
| Taş kataloğu | JSON + SQLite | — | $0 | 🔲 Yapılacak |
| PDF teklif | ReportLab | — | $0 | 🔲 Yapılacak |
| Excel çıktı | openpyxl | — | $0 | 🔲 Yapılacak |
| Otomasyon | n8n Cloud | Starter | $20/ay | 🔲 Yapılacak |
| Proje takip | CRM (TBD) | free tier | $0 | ⚠️ CRM seçimi sorulacak |
| Deployment | VPS (Hetzner) | nginx+systemd | $5/ay | 🔲 M1a |
| GPU Render | RunPod Serverless / Replicate | FastAPI | ~$10/ay | 🔲 M1b |
| Auth | Cloudflare Access | email OTP | $0 | 🔲 M1a |
| AutoCAD okuma | ezdxf | — | $0 | 🔲 M2 |
| AI Alan Tespiti | OpenCV kontur / SAM | — | $0 | 🔲 M3 (değerlendirilecek) |
| Admin Panel | Streamlit sayfası | — | $0 | 🔲 Phase 3 |

---

## BÖLÜM 6 — MİLESTONE ÖZET

| | M1 | M2 | M3 |
|---|---|---|---|
| **İçerik** | M1a: VPS+nginx+Cloudflare Access+algoritmik preview / M1b: GPU API entegrasyonu | Teklif + mail + Excel + CRM entegrasyonu | AI alan tespiti + AI öneri + Admin |
| **Süre** | ~2 hafta | ~1.5 hafta | ~1.5 hafta |
| **Saat** | ~60 saat | ~40 saat | ~30 saat |
| **Tutar** | $2,700 | $1,800 | $1,350 |
| **Toplam** | | | **$5,850 / ~130 saat** |

**Aylık işletme maliyeti:** ~$35/ay (VPS $5 + GPU render ~$10 + n8n $20 + CRM $0 free tier)
*(Airtable $20/ay çıkarıldı — CRM zaten proje takibini karşılıyor)*
