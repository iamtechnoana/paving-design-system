# Taş Kaplama Tasarım Sistemi — Tam Mimari

---

## SİSTEM AKIŞI (Genel)

```
MÜŞTERİ FOTOĞRAF + ÖLÇÜ GELİR
           ↓
    ALAN TESPİT ADIMI          ← A / B / C seçeneği
           ↓
    TAŞ KATALOĞU SEÇİMİ        ← 20 taş, görselli
           ↓
    DESEN SEÇİMİ / AI ÖNERİ
           ↓
    SD+CONTROLNET RENDER
           ↓
    ÇIKTILAR
    (Render + BoM + Kurulum Haritası)
           ↓
    TEKLİF OLUŞTUR + ONAYLA
           ↓
    MUHASEBE OTOMATİK BİLDİRİM
    (Mail + Excel)
```

---

## ALAN TESPİT — 3 SEÇENEK

### Seçenek A — AutoCAD DXF/DWG Yükle

```
Kullanıcı AutoCAD'de alanı çizer
       ↓
DXF/DWG dosyası sisteme yüklenir
       ↓
Python ezdxf kütüphanesi dosyayı okur
       ↓
Alan sınırları ve ölçüler otomatik çıkarılır
       ↓
m² hesabı + grid boyutu otomatik belirlenir
```

**Ne zaman kullanılır:** Çalışanlar AutoCAD biliyor, düzensiz veya karmaşık alan şekilleri var, hassasiyet kritik (büyük projeler, 500m²+)

**Gerekli:** AutoCAD lisansı + ezdxf Python kütüphanesi

---

### Seçenek B — Fotoğraf + Manuel Alan Çizimi + Ölçü Girişi

```
Site fotoğrafı yüklenir
       ↓
Kullanıcı fotoğraf üzerine alanı polygon ile işaretler
(Streamlit + st-canvas veya Fabric.js)
       ↓
Gerçek ölçüler manuel girilir (en × boy veya toplam m²)
       ↓
Pixel/m² oranı hesaplanır
       ↓
Grid boyutu + BoM hesabı buradan türetilir
```

**Ne zaman kullanılır:** Dikdörtgen veya basit şekilli alanlar, hızlı proje, AutoCAD gerekmez

**Gerekli:** streamlit-drawable-canvas kütüphanesi

---

### Seçenek C — AI Alan Tespiti (Otomatik)

```
Site fotoğrafı yüklenir
       ↓
SAM (Segment Anything Model) ile zemin segmentasyonu
       ↓
Kullanıcı tespit edilen alanı onaylar / düzenler
       ↓
Kullanıcı sadece gerçek m² girer (AI şekli buldu, ölçü elle)
       ↓
Grid hesabı türetilir
```

**Ne zaman kullanılır:** Hızlı konsept aşaması, düzensiz organik şekiller, kullanıcı AutoCAD bilmez

**Gerekli:** segment-anything (Meta SAM) veya daha hafif: Rembg / OpenCV kontur tespiti

---

### Üç Seçeneğin Karşılaştırması

| | A — AutoCAD | B — Manuel | C — AI Tespit |
|---|---|---|---|
| Hassasiyet | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐⭐ |
| Hız | Yavaş | Orta | Hızlı |
| Teknik bilgi | AutoCAD lazım | Yok | Yok |
| Geliştirme süresi | 3 gün | 1 gün | 4-5 gün |
| Düzensiz şekil | ✓ | Kısmen | ✓ |
| Öneri | Phase 2 | Phase 1 başlangıç | Phase 2 |

---

## TAŞ KATALOĞU

```json
{
  "id": "TAS-001",
  "ad": "Granit Siyah",
  "renk_hex": "#1a1a1a",
  "renk_rgb": [26, 26, 26],
  "boyutlar": ["20x20", "30x30", "40x40", "20x40"],
  "doku_gorseli": "katalog/granit_siyah.jpg",
  "fiyat_m2": 85.0,
  "stok": true
}
```

- 20 taş JSON dosyasında saklanır
- Admin panelinden ekle/çıkar/güncelle yapılabilir
- Taş seçim ekranında görsel + isim + boyut seçimi
- Birden fazla taş seçilebilir (pattern için renk eşleme)

---

## DESEN MOTORU

```
Kullanıcı desen seçer:
  - Disintegration (merkez → dış dağılım)
  - Gradient (diagonal geçiş)
  - Halftone (dairesel)
  - Pixel Art (blok)
  - Rastgele / AI Öner ← YENİ

       ↓

Seçilen taşlar desendeki renk sınıflarına eşlenir:
  Örnek: 3 taş seçildi → Koyu=Granit Siyah, Orta=Gri Kireçtaşı, Açık=Beyaz Mermer

       ↓

Algoritmik grid üretilir
```

**AI Desen Önerisi:**
SD'ye "bu bahçe tipi için önerilen desen stili nedir?" prompt'u gönderilir,
çıkan görsel analiz edilerek en yakın desen stili seçilir.
Ya da: site fotoğrafının stiline göre (modern/klasik/doğal) kural tabanlı öneri.

---

## SD+CONTROLNET RENDER

Mevcut pipeline aynen kullanılır.
Değişen tek şey: taş renkleri artık katalogdan geliyor (hex kodları).

```python
# Örnek: Seçilen taşların renkleri
COLOR_MAP = {
    0: {"name": "Granit Siyah",   "hex": "#1a1a1a"},
    1: {"name": "Gri Kireçtaşı", "hex": "#808080"},
    2: {"name": "Beyaz Mermer",  "hex": "#e8e8e8"},
}
```

---

## ÇIKTILAR

### 1. Render Görseli
Site fotoğrafı üzerinde seçilen taşlar + desen

### 2. Malzeme Listesi (BoM)
```
Taş Adı          Boyut    Adet    m²      Birim Fiyat    Toplam
Granit Siyah     20x20    460     18.40   85 TL/m²       1.564 TL
Gri Kireçtaşı   20x20    391     15.64   65 TL/m²       1.017 TL
Beyaz Mermer     20x20    349     13.96   110 TL/m²      1.536 TL
─────────────────────────────────────────────────────────────────
TOPLAM                  1.200    48.00                   4.117 TL
```

### 3. Kurulum Haritası
IKEA tarzı grid, taş kodu hücre bazlı, PDF/PNG

### 4. Teklif PDF
Otomatik oluşturulur:
- Müşteri bilgileri
- Render görseli
- BoM tablosu
- Toplam fiyat
- Firma logosu + imzalı çıktı

---

## SATIŞ AKIŞI + MUHASEBE OTOMASYonu

### Sorumluluk Haritası

```
STREAMLİT (Tasarım)    CRM (Satış)           n8n (Muhasebe)
─────────────────────  ────────────────────  ─────────────────────
Render üret            Teklif oluştur        Muhasebe maili gönder
BoM hesapla            Müşteriye gönder      Excel BoM üret
PDF/Excel indir        Durumu takip et
"CRM'e Kaydet" →──────→ Fırsat kaydı
                       Onay al
                       "Onaylandı" →────────→ Tetikle
```

### Akış (6 Adım)

```
[1] Streamlit — tasarım tamamlandı
    render.jpg + teklif.pdf + bom.xlsx → storage'a kaydedildi
           ↓
[2] "CRM'e Kaydet" butonuna basılır
           ↓
    ┌──────────────────────────────────────┐
    │  M1 — Manuel                         │
    │  Streamlit → PDF + render indir      │
    │  Satışçı CRM'e elle girer            │
    ├──────────────────────────────────────┤
    │  M2 — Doğrudan CRM API               │
    │  Streamlit → CRM API çağrısı         │
    │  hubspot.crm.deals.create() / REST   │
    │  durum: "Teklif Hazırlandı"          │
    │  (n8n bu adımda kullanılmaz)         │
    └──────────────────────────────────────┘
           ↓
[3] Satışçı CRM'den teklifi müşteriye gönderir
    (CRM'in kendi mail / WhatsApp entegrasyonu)
           ↓
[4] Müşteri onay verir
    (telefon / WhatsApp / mail — mevcut akış değişmez)
           ↓
[5] Satışçı CRM'de durumu "Onaylandı" yapar
           ↓
    ┌──────────────────────────────────────┐
    │  n8n Akış 2: Muhasebe Bildirimi     │
    │  Tetik: CRM Webhook → /webhook/onay  │
    │  (Streamlit bu adımda pasif)         │
    │                                      │
    │  Node 1: storage'dan bom.xlsx indir  │
    │  Node 2: Email → muhasebe            │
    │    Konu: "Yeni Sipariş - [no]"       │
    │    Ek: bom_[siparis_no].xlsx         │
    └──────────────────────────────────────┘
           ↓
[6] Muhasebe siparişi işler
```

> ⚠️ **n8n Akış 1** CRM node'unu kullanır — CRM seçimi belli olmadan yazılamaz.
> **n8n Akış 2** CRM'den bağımsız (webhook POST alır) — CRM seçimi beklenmeden yazılabilir.

**Excel çıktısı (muhasebe için):**
- Taş adı, adet, m², birim fiyat, toplam
- Müşteri adı, proje tarihi, sipariş no
- Streamlit tarafından üretilir, storage'a kaydedilir, n8n URL üzerinden alır

---

## DEPLOYMENT — BULUT MİMARİSİ

### Seçenek 1 — VPS + GPU Cloud API (Önerilen)

```
İnternet
  ↓
Cloudflare CDN + Access (email OTP) — gerçek IP gizli, ücretsiz
  ↓
[VPS — Hetzner/DigitalOcean ~$5/ay]
  - UFW firewall (80/443/22 açık, rest kapalı)
  - fail2ban (SSH brute force koruması)
  - SSH key-only (şifre girişi kapalı)
  - nginx + Let's Encrypt SSL (certbot, otomatik yenileme)
  - Streamlit (127.0.0.1:8501 — dışarıya kapalı)
  - systemd service (7/24, otomatik restart)
       ↓ HTTPS POST (base64 fotoğraf)
[GPU Cloud API — RunPod Serverless]
  - SD v1.5 + ControlNet (Docker image, modeller gömülü)
  - 16-24GB VRAM (RTX 3050 4GB kısıtı yok)
  - Kullanım başına ödeme (~$0.016/render, ~$5-10/ay)
  - min_workers=0 + FlashBoot → cold start 5-15sn
```

**Maliyet:** ~$30-35/ay (VPS $5 + GPU render ~$5-10 + n8n $20)
**Güvenlik kurulum süresi:** ~1 saat (teknik_dokuman.md 3.7 adım adım)
**Performans:** Bulut GPU (16-24GB VRAM, kısıt yok)

---

### Seçenek 2 — Ofis PC + Cloudflare Tunnel

```
[Ofis PC]
  - Streamlit app çalışır (localhost:8501)
  - SD+ControlNet RTX 3050 GPU'da çalışır
  - Cloudflare Tunnel kurulur (ücretsiz)
       ↓
  tasarim.firmaadi.com
       ↓
  Cloudflare Access — email OTP doğrulama
```

**Maliyet:** $20/ay (n8n $20; Airtable çıkarıldı → CRM free tier)
**Gerekli:** Ofis PC'nin sürekli açık olması
**Performans:** RTX 3050 4GB (VRAM kısıtlı)

---

### Seçenek 3 — Tam Bulut GPU (Dedicated)

```
[Bulut GPU Sunucu — RunPod/Lambda Labs ~$80-150/ay]
  - Her şey bulutta çalışır
  - 7/24 erişim garantili
```

**Maliyet:** ~$150+/ay
**Kullanım durumu:** Yüksek render hacmi

---

### Deployment Karşılaştırması

| | VPS + GPU Cloud (Önerilen) | Ofis PC + Cloudflare | Tam Bulut GPU |
|---|---|---|---|
| Maliyet/ay | ~$35 | $40 | ~$150+ |
| 7/24 erişim | ✓ | PC açıksa | ✓ |
| Single point of failure | Yok | Ofis PC | Yok |
| VRAM kısıtı | 16-24GB | 4GB (RTX3050) | Yok |
| Render hızı | Bulut GPU | RTX 3050 | Bulut GPU |
| Ölçekleme | Kolay | Zor | Kolay |
| Öneri | **Başlangıç** | — | Yüksek hacim |

---

## GELİŞTİRME PLANI

### Phase 1 — Çalışan MVP (2 Hafta)
- Streamlit web arayüzü
- VPS deploy: nginx + systemd (7/24 erişim, doğrudan domain)
- Cloudflare Access auth (email OTP)
- Seçenek B (foto + manuel alan)
- 20 taş kataloğu
- Mevcut pipeline entegrasyonu (render + BoM + kurulum haritası)
- GPU Cloud API entegrasyonu (RunPod Serverless / Replicate)
- Teklif PDF oluşturma
- n8n mail + Excel otomasyonu

### Phase 2 — Genişleme (1-2 Hafta)
- Seçenek A: AutoCAD DXF okuma
- Seçenek C: AI alan tespiti (SAM)
- Admin paneli (taş katalog yönetimi)
- CRM entegrasyonu — doğrudan API (CRM seçimine göre ~10-15 saat)
- n8n Akış 2: muhasebe bildirimi (Excel format muhasebe programına göre belirlenir)
- ⚠️ Her ikisi de Aydın Bey'e sorulmadan başlanamaz (teknik_dokuman.md 4.2 + 4.4)

### Phase 3 — Optimizasyon (1 Hafta)
- AI desen önerisi
- Fiyat güncelleme paneli
- Çoklu kullanıcı / yetki sistemi

---

## TEKNOLOJİ YIĞINI (STACK)

| Katman | Araç | Neden |
|---|---|---|
| Web Arayüzü | Streamlit | Python tabanlı, hızlı geliştirme |
| Alan çizimi | streamlit-drawable-canvas | Fotoğraf üzerine polygon |
| AI Render | Stable Diffusion + ControlNet | Mevcut, çalışıyor |
| Görüntü işleme | OpenCV + NumPy | Mevcut |
| Taş kataloğu | JSON + SQLite | Basit, yeterli |
| BoM + Grid | Mevcut pipeline | Değişiklik yok |
| PDF teklif | ReportLab | Python native |
| Excel çıktı | openpyxl | Python native |
| Otomasyon | n8n Cloud Starter | $20/ay, yönetim gerektirmez |
| Proje takip | CRM (TBD) | $0 free tier — HubSpot/Bitrix24/Zoho |
| Deployment | VPS (Hetzner) + nginx | $5/ay |
| GPU Render | RunPod Serverless / Replicate | ~$10/ay |
| Auth | Cloudflare Access | $0 |
| AutoCAD okuma | ezdxf | Phase 2 |
| AI Segmentasyon | OpenCV kontur / SAM | Phase 2 |
