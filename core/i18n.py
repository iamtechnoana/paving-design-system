"""
core/i18n.py — Arayüz ve belge dil desteği
============================================
Varsayılan: Türkçe ("tr").
Yabancı müşteri teklifi için: İngilizce ("en").

Kullanım:
    from core.i18n import get as i18n
    L = i18n("tr")         # veya "en"
    print(L["doc_title"])  # "TAŞ KAPLAMA PROJESİ TEKLİFİ"
"""

_TR: dict = {
    # ── Renk adları (COLOR_MAP fallback + BoM) ───────────────────────────────
    "color_0": "SİYAH",
    "color_1": "GRİ",
    "color_2": "BEYAZ",

    # ── Grid haritası hücre etiketleri ───────────────────────────────────────
    "cell_0": "K",   # Koyu
    "cell_1": "O",   # Orta
    "cell_2": "A",   # Açık

    # ── Grid / HTML export ───────────────────────────────────────────────────
    "grid_title":   "KAPLAMA KURULUM HARİTASI",
    "grid_info":    "hücre = 1 taş",
    "zone_prefix":  "BÖLGE",
    "row_label":    "Satır",
    "col_label":    "Sütun",
    "cells_label":  "hücre",

    # ── PDF belge ─────────────────────────────────────────────────────────────
    "doc_title":        "TAŞ KAPLAMA PROJESİ TEKLİFİ",
    "teklif_no":        "Teklif No",
    "tarih":            "Tarih",
    "sec_musteri":      "MÜŞTERİ BİLGİLERİ",
    "sec_malzeme":      "MALZEME LİSTESİ",
    "sec_odeme":        "ÖDEME BİLGİLERİ",
    "sec_harita":       "KURULUM HARİTASI",
    "lbl_musteri":      "Müşteri Adı / Firma:",
    "lbl_tel":          "Telefon:",
    "lbl_mail":         "E-posta:",
    "lbl_adres":        "Adres:",
    "lbl_vkn":          "VKN:",
    "lbl_proje":        "Proje:",
    "lbl_proje_adres":  "Proje Adresi:",
    "lbl_alan":         "Alan:",

    # ── Tablo sütun başlıkları (PDF + Excel) ─────────────────────────────────
    "col_tas_adi":      "Taş Adı",
    "col_boyut":        "Boyut",
    "col_net_adet":     "Net Adet",
    "col_net_m2":       "Net m²",
    "col_sip_adet":     "Sipariş Adet",
    "col_sip_m2":       "Sipariş Alan (m²)",
    "col_birim":        "Birim Fiyat (TL/m²)",
    "col_iskonto":      "İskonto (%)",
    "col_toplam":       "Satır Toplam (TL)",

    # ── Maliyet özeti satırları ───────────────────────────────────────────────
    "sum_malzeme":      "Malzeme Toplamı:",
    "sum_iscilik":      "İşçilik",          # + " ({x} TL/m²):" eklenir
    "sum_iskonto":      "İskonto",           # + " (-%{x}):" eklenir
    "sum_kdvsiz":       "KDV Hariç:",
    "sum_kdv":          "KDV (%20):",
    "sum_genel":        "GENEL TOPLAM:",

    # ── Ödeme bilgileri ───────────────────────────────────────────────────────
    "lbl_vade":         "Ödeme Vadesi:",
    "lbl_yontem":       "Ödeme Yöntemi:",
    "lbl_notlar":       "Notlar:",

    # ── Excel sayfa / başlık ──────────────────────────────────────────────────
    "excel_title":      "TAŞ KAPLAMA MALZEME LİSTESİ",
    "excel_sheet":      "Malzeme Listesi",
    "excel_musteri":    "Müşteri",
    "excel_proje":      "Proje",
    "excel_adres":      "Proje Adresi",
    "excel_tel_mail":   "Tel / Mail",
    "excel_vkn":        "VKN",
    "excel_sip_no":     "Sipariş No",
    "excel_tarih":      "Tarih",
    "excel_alan":       "Alan",
    "excel_urun_kodu":  "Ürün Kodu",
    "sum_exc_iscilik":  "İşçilik Toplamı:",
    "sum_exc_kdvsiz":   "KDV Hariç Toplam:",
}

_EN: dict = {
    "color_0": "BLACK",
    "color_1": "GREY",
    "color_2": "WHITE",

    "cell_0": "D",   # Dark
    "cell_1": "M",   # Medium
    "cell_2": "L",   # Light

    "grid_title":   "PAVING INSTALLATION MAP",
    "grid_info":    "cell = 1 paver",
    "zone_prefix":  "ZONE",
    "row_label":    "Row",
    "col_label":    "Col",
    "cells_label":  "cells",

    "doc_title":        "STONE PAVING PROJECT QUOTATION",
    "teklif_no":        "Quote No",
    "tarih":            "Date",
    "sec_musteri":      "CLIENT INFORMATION",
    "sec_malzeme":      "MATERIALS LIST",
    "sec_odeme":        "PAYMENT TERMS",
    "sec_harita":       "INSTALLATION MAP",
    "lbl_musteri":      "Client Name / Company:",
    "lbl_tel":          "Telephone:",
    "lbl_mail":         "E-mail:",
    "lbl_adres":        "Address:",
    "lbl_vkn":          "Tax ID:",
    "lbl_proje":        "Project:",
    "lbl_proje_adres":  "Project Address:",
    "lbl_alan":         "Area:",

    "col_tas_adi":      "Stone Name",
    "col_boyut":        "Size",
    "col_net_adet":     "Net Qty",
    "col_net_m2":       "Net m²",
    "col_sip_adet":     "Order Qty",
    "col_sip_m2":       "Order Area (m²)",
    "col_birim":        "Unit Price (TL/m²)",
    "col_iskonto":      "Discount (%)",
    "col_toplam":       "Line Total (TL)",

    "sum_malzeme":      "Materials Total:",
    "sum_iscilik":      "Labour",
    "sum_iskonto":      "Discount",
    "sum_kdvsiz":       "Net (excl. VAT):",
    "sum_kdv":          "VAT (20%):",
    "sum_genel":        "GRAND TOTAL:",

    "lbl_vade":         "Payment Terms:",
    "lbl_yontem":       "Payment Method:",
    "lbl_notlar":       "Notes:",

    "excel_title":      "STONE PAVING MATERIALS LIST",
    "excel_sheet":      "Materials List",
    "excel_musteri":    "Client",
    "excel_proje":      "Project",
    "excel_adres":      "Project Address",
    "excel_tel_mail":   "Tel / Email",
    "excel_vkn":        "Tax ID",
    "excel_sip_no":     "Quote No",
    "excel_tarih":      "Date",
    "excel_alan":       "Area",
    "excel_urun_kodu":  "Product Code",
    "sum_exc_iscilik":  "Labour Total:",
    "sum_exc_kdvsiz":   "Net Total (excl. VAT):",
}


def get(lang: str = "tr") -> dict:
    """Dil koduna göre string sözlüğü döndürür. Bilinmeyen kod → Türkçe."""
    return _EN if lang == "en" else _TR


# Sözlük anahtarları (IDE otomatik tamamlama için referans)
KEYS = list(_TR.keys())
