"""
TAŞ KAPLAMA TASARIM SİSTEMİ — Streamlit Web Uygulaması
========================================================
Milestone 1: Web Arayüzü + Alan Tespiti (A/B) + Render + BoM + Kurulum Haritası
"""

import json
import os
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

import numpy as np
import streamlit as st
from PIL import Image, ImageDraw

from core.i18n             import get as i18n
from core.colors           import (COLOR_MAP, luminans, hex_to_rgb, color_map_from_catalog,
                                   slots_to_color_map, SLOT_ROLES, SLOT_LABELS, SLOT_EMOJIS,
                                   SLOT_KEYS, make_slot)
from core.patterns         import generate as generate_pattern, PATTERN_FUNCS, PATTERN_LABELS
from core.bom              import calculate_bom
from core.pattern_renderer import render_pattern_preview_pil
from core.grid_renderer    import render_grid_map, render_grid_map_zones
from core.html_export      import render_grid_html, AUTO_ZONE_THRESHOLD
from core.dxf_export       import export_grid_dxf
from core.storage          import get_storage, make_project_id
from core.db               import get_db as _get_project_db

# ─── Sayfa yapılandırması ────────────────────────────────────────────────────
st.set_page_config(
    page_title="Taş Kaplama Tasarım Sistemi",
    page_icon="🪨",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ─── Sabitler ────────────────────────────────────────────────────────────────
KATALOG_PATH = Path(__file__).parent / "katalog.json"
OUTPUT_DIR   = Path(__file__).parent / "output" / "proje"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

DESENLER = PATTERN_LABELS  # core/patterns.py — 5 stil

DESEN_EMOJILERI = {
    "disintegration":       "💠",
    "disintegration_dense": "🔷",
    "gradient":             "🌊",
    "halftone":             "⭕",
    "pixel_art":            "🟦",
}

ADIMLAR_LISTESI = [
    "1️⃣ Proje & Müşteri",
    "2️⃣ Alan Tespiti",
    "3️⃣ Taş Seçimi",
    "4️⃣ Desen Seçimi",
    "5️⃣ Render",
    "6️⃣ Çıktılar & Teklif",
]


# ─── Katalog yükleme ─────────────────────────────────────────────────────────
@st.cache_data
def load_katalog():
    with open(KATALOG_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return data["taslar"]


# ─── Session state init ───────────────────────────────────────────────────────
def init_session():
    defaults = {
        "adim":       1,
        "musteri":    {},
        "alan":       {},          # yontem, m2, en, boy
        "slots": [],               # [{slot, role, stone_id, ad, hex, fiyat_m2, boyut}, ...]
        "desen":      "disintegration",
        "grid":       None,
        "bom":        None,
        "render_img": None,        # np.array veya None
        "grid_map":   None,        # PIL.Image
        "bom_rapor":  None,        # PIL.Image
        "render_running": False,
        "project_id": None,        # storage project ID (üretilince dolar)
        "waste_pct":    10,         # fire payı % (varsayılan %10)
        "iscilik_m2":   0,         # işçilik TL/m² (0 = dahil edilmez)
        "exclusion_mask": None,    # np.ndarray bool (rows×cols) — False=hariç, None=hepsi dahil
        "canvas_key": 0,           # artırılınca canvas sıfırlanır
        "render_elapsed": None,    # son render süresi (saniye, float)
        "render_just_done": False, # True → bir sonraki frame'de toast göster
        "lang": "tr",              # "tr" | "en" — belge dili
        "status": "draft",         # draft / completed / sent / approved
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ─── DB yardımcıları ──────────────────────────────────────────────────────────

def _get_cf_user() -> str | None:
    """Cloudflare Access header'dan kullanıcı e-posta adresini okur."""
    try:
        return st.context.headers.get("Cf-Access-Authenticated-User-Email")
    except AttributeError:
        return None


def autosave() -> None:
    """Mevcut wizard state'ini SQLite'a kaydeder (adım geçişlerinde çağrılır)."""
    project_id = st.session_state.get("project_id")
    if not project_id:
        return
    _get_project_db().upsert(
        project_id,
        {
            "adim":       st.session_state.adim,
            "status":     st.session_state.get("status", "draft"),
            "musteri":    st.session_state.musteri,
            "alan":       st.session_state.alan,
            "slots":      st.session_state.slots,
            "desen":      st.session_state.desen,
            "bom":        st.session_state.bom,
            "waste_pct":  st.session_state.waste_pct,
            "iscilik_m2": st.session_state.iscilik_m2,
        },
        user_id=_get_cf_user(),
    )


def _load_project(project_id: str) -> bool:
    """
    DB'den projeyi yükler, session_state'i günceller. Başarılıysa True döner.
    Binary alanlar (grid, render_img, site_photo vb.) None kalır —
    kullanıcının fotoğrafı yeniden yüklemesi / render'ı yeniden üretmesi gerekir.
    """
    data = _get_project_db().load(project_id)
    if not data:
        return False

    # Geçici / binary alanları sıfırla
    transient_defaults = {
        "grid": None, "render_img": None, "grid_map": None, "bom_rapor": None,
        "render_running": False, "render_elapsed": None, "render_just_done": False,
        "exclusion_mask": None, "canvas_key": 0, "crm_kayit_tamam": False,
    }
    for k, v in transient_defaults.items():
        st.session_state[k] = v

    # Kalıcı alanları yükle
    for key in ("project_id", "adim", "status", "musteri", "alan",
                "slots", "desen", "bom", "waste_pct", "iscilik_m2"):
        if key in data:
            st.session_state[key] = data[key]

    return True


# ─── Yardımcı fonksiyonlar ────────────────────────────────────────────────────
def renk_kart(hex_kod: str, size: tuple = (60, 40)) -> Image.Image:
    """Hex renk kodundan küçük renk karesi üretir."""
    img = Image.new("RGB", size, hex_kod)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, size[0]-1, size[1]-1], outline="#888888", width=1)
    return img


def _taslak_overlay(render_img) -> Image.Image:
    """
    Render görseline yarı-saydam 'TASLAK' bant yerleştirir.

    Args:
        render_img: PIL.Image veya np.ndarray (RGB)

    Döndürür: PIL.Image (RGBA kanalı düşürülmüş RGB)
    """
    if isinstance(render_img, np.ndarray):
        pil = Image.fromarray(render_img).convert("RGBA")
    else:
        pil = render_img.convert("RGBA")

    w, h = pil.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw   = ImageDraw.Draw(overlay)

    # Yarı-saydam koyu bant (alt %18)
    band_h = max(28, h // 6)
    odraw.rectangle(
        [0, h - band_h, w, h],
        fill=(20, 20, 20, 160),
    )
    # Metin
    text = "TASLAK GORUNUM — Gercek tas rengi ve doku farklilik gosterebilir"
    odraw.text((8, h - band_h + 6), text, fill=(255, 220, 80, 230))

    combined = Image.alpha_composite(pil, overlay)
    return combined.convert("RGB")




def grid_boyutu_hesapla(alan_m2: float, en_m: float, boy_m: float,  # noqa: F841
                         paver_w_cm: float, paver_h_cm: float) -> tuple:
    """Fiziksel alandan grid satır/sütun sayısını hesaplar."""
    cols = max(4, int(round(en_m  / (paver_w_cm / 100))))
    rows = max(4, int(round(boy_m / (paver_h_cm / 100))))
    return rows, cols


# Desen üretimi, BoM, önizleme ve kurulum haritası → core/ paketinden


# ─── SAYFA: Adım 1 — Proje & Müşteri ─────────────────────────────────────────
def adim_proje_bilgi():
    st.header("Proje ve Müşteri Bilgileri")

    with st.form("proje_form"):
        col1, col2 = st.columns(2)

        with col1:
            st.subheader("Müşteri")
            ad      = st.text_input("Ad Soyad / Firma Unvanı", value=st.session_state.musteri.get("ad", ""))
            tel     = st.text_input("Telefon",                   value=st.session_state.musteri.get("tel", ""))
            mail    = st.text_input("E-posta",                   value=st.session_state.musteri.get("mail", ""))
            adres   = st.text_area("Adres",                      value=st.session_state.musteri.get("adres", ""), height=80)

        with col2:
            st.subheader("Faturalama (isteğe bağlı)")
            vkn     = st.text_input("VKN / TC No",            value=st.session_state.musteri.get("vkn", ""))
            vd      = st.text_input("Vergi Dairesi",          value=st.session_state.musteri.get("vd", ""))
            proje_ad = st.text_input("Proje Adı",             value=st.session_state.musteri.get("proje_ad", ""))
            proje_adres = st.text_input("Proje Adresi / Yeri",
                                         value=st.session_state.musteri.get("proje_adres", ""))

        submitted = st.form_submit_button("Devam → Alan Tespiti", type="primary")

    if submitted:
        if not ad:
            st.error("Müşteri adı zorunludur.")
            return

        st.session_state.musteri = {
            "ad": ad, "tel": tel, "mail": mail, "adres": adres,
            "vkn": vkn, "vd": vd, "proje_ad": proje_ad, "proje_adres": proje_adres,
        }
        if not st.session_state.project_id:
            st.session_state.project_id = make_project_id(ad)
        st.session_state.alan["yontem"] = "B"
        st.session_state.adim = 2
        autosave()
        st.rerun()


# ─── SAYFA: Adım 2 — Alan Tespiti ────────────────────────────────────────────
def adim_alan_tespiti():
    st.header("Alan Tespiti")
    _alan_b_manuel()


def _alan_b_manuel():
    st.subheader("Seçenek B — Fotoğraf + Manuel Ölçü Girişi")

    uploaded = st.file_uploader(
        "Site fotoğrafı yükleyin (jpg, png)",
        type=["jpg", "jpeg", "png"],
        key="site_photo_upload",
    )

    if uploaded:
        img = Image.open(uploaded).convert("RGB")
        st.session_state.alan["site_photo"] = np.array(img)
        st.image(img, caption="Yüklenen fotoğraf", use_container_width=True)

    st.divider()
    st.subheader("Alan Ölçüleri")

    col1, col2, col3 = st.columns(3)
    with col1:
        en  = st.number_input("En (metre)", min_value=0.5, max_value=500.0,
                               value=float(st.session_state.alan.get("en", 8.0)),
                               step=0.5, format="%.1f")
    with col2:
        boy = st.number_input("Boy (metre)", min_value=0.5, max_value=500.0,
                               value=float(st.session_state.alan.get("boy", 6.0)),
                               step=0.5, format="%.1f")
    with col3:
        m2  = en * boy
        st.metric("Toplam Alan", f"{m2:.1f} m²")

    st.divider()
    st.subheader("Taş Boyutu")
    col4, col5 = st.columns(2)
    with col4:
        paver_w = st.number_input("Taş eni (cm)", min_value=5, max_value=100,
                                   value=int(st.session_state.alan.get("paver_w", 20)),
                                   step=5)
    with col5:
        paver_h = st.number_input("Taş boyu (cm)", min_value=5, max_value=100,
                                   value=int(st.session_state.alan.get("paver_h", 20)),
                                   step=5)

    rows, cols = grid_boyutu_hesapla(m2, en, boy, paver_w, paver_h)
    st.info(f"Grid: **{cols} × {rows}** taş = **{cols*rows:,}** adet toplam")

    col_nav1, col_nav2 = st.columns([1, 5])
    with col_nav1:
        if st.button("← Geri"):
            st.session_state.adim = 1
            st.rerun()
    with col_nav2:
        if st.button("Devam → Taş Seçimi", type="primary"):
            st.session_state.alan.update({
                "yontem": "B", "en": en, "boy": boy, "m2": m2,
                "paver_w": paver_w, "paver_h": paver_h,
                "grid_rows": rows, "grid_cols": cols,
            })
            st.session_state.adim = 3
            autosave()
            st.rerun()



# ─── SAYFA: Adım 3 — Taş Seçimi ──────────────────────────────────────────────
def adim_tas_secimi():
    st.header("Taş Kataloğu Seçimi")
    st.caption(
        "Her renk sınıfı için bir taş seçin: "
        f"**{SLOT_KEYS[0]}** = {SLOT_EMOJIS[0]} {SLOT_LABELS[0]}  "
        f"**{SLOT_KEYS[1]}** = {SLOT_EMOJIS[1]} {SLOT_LABELS[1]}  "
        f"**{SLOT_KEYS[2]}** = {SLOT_EMOJIS[2]} {SLOT_LABELS[2]}"
    )

    katalog = load_katalog()
    slots = st.session_state.slots
    slot_by_index = {s["slot"]: s for s in slots}

    # ── 3 slot kutusu ────────────────────────────────────────────────────────
    st.subheader("Renk Sınıfları")
    slot_cols = st.columns(3)
    for slot_idx in range(3):
        with slot_cols[slot_idx]:
            s = slot_by_index.get(slot_idx)
            if s:
                st.image(renk_kart(s["hex"], size=(150, 40)), use_container_width=True)
                st.markdown(f"**{SLOT_EMOJIS[slot_idx]} {SLOT_LABELS[slot_idx]}**: {s['ad']}")
                st.caption(f"{s['fiyat_m2']:.0f} TL/m²  |  {s['boyut']}")
                if st.button("Kaldır", key=f"slot_kaldir_{slot_idx}"):
                    st.session_state.slots = [x for x in st.session_state.slots
                                              if x["slot"] != slot_idx]
                    st.rerun()
            else:
                st.image(renk_kart("#cccccc", size=(150, 40)), use_container_width=True)
                st.markdown(f"**{SLOT_EMOJIS[slot_idx]} {SLOT_LABELS[slot_idx]}**: *Boş*")

    st.divider()

    # ── Filtre ───────────────────────────────────────────────────────────────
    col_f1, col_f2 = st.columns([3, 1])
    with col_f1:
        filtre = st.text_input("Taş adına göre filtrele", placeholder="örn: granit, mermer...")
    with col_f2:
        sadece_stok = st.checkbox("Sadece stokta olanlar", value=True)

    filtrelenmis = [
        t for t in katalog
        if (filtre.lower() in t["ad"].lower() if filtre else True)
        and (t["stok"] if sadece_stok else True)
    ]

    # Hangi stone_id hangi slot'ta?
    atanmis = {s["stone_id"]: s["slot"] for s in slots}

    # ── Kart düzeni — 4 sütun ────────────────────────────────────────────────
    for row_start in range(0, len(filtrelenmis), 4):
        row_taslar = filtrelenmis[row_start:row_start+4]
        kart_cols = st.columns(4)
        for i, tas in enumerate(row_taslar):
            with kart_cols[i]:
                st.image(renk_kart(tas["renk_hex"], size=(200, 50)), use_container_width=True)

                stok_badge = "✅" if tas["stok"] else "❌ Stok yok"
                st.markdown(f"**{tas['ad']}** {stok_badge}")
                st.caption(f"{tas['fiyat_m2']:.0f} TL/m²")

                boyut_key = f"boyut_{tas['id']}"
                secili_boyut = st.selectbox(
                    "Boyut",
                    options=tas["boyutlar"],
                    index=tas["boyutlar"].index(tas["varsayilan_boyut"])
                    if tas["varsayilan_boyut"] in tas["boyutlar"] else 0,
                    key=boyut_key,
                    label_visibility="collapsed",
                )

                # K / O / A atama butonları
                mevcut_slot = atanmis.get(tas["id"])
                btn_cols = st.columns(3)
                for slot_idx in range(3):
                    with btn_cols[slot_idx]:
                        btn_type = "primary" if mevcut_slot == slot_idx else "secondary"
                        if st.button(SLOT_KEYS[slot_idx], key=f"ata_{tas['id']}_{slot_idx}",
                                     use_container_width=True, type=btn_type):
                            if mevcut_slot == slot_idx:
                                # Aynı butona ikinci kez basıldı → kaldır
                                st.session_state.slots = [
                                    x for x in st.session_state.slots
                                    if x["slot"] != slot_idx
                                ]
                            else:
                                new_slot = make_slot(slot_idx, tas, boyut=secili_boyut)
                                # Bu slot'u ve varsa bu taşın eski atamasını temizle
                                st.session_state.slots = [
                                    x for x in st.session_state.slots
                                    if x["slot"] != slot_idx and x["stone_id"] != tas["id"]
                                ] + [new_slot]
                            st.rerun()

    st.divider()

    col_nav1, col_nav2 = st.columns([1, 5])
    with col_nav1:
        if st.button("← Geri"):
            st.session_state.adim = 2
            st.rerun()
    with col_nav2:
        if st.button("Devam → Desen Seçimi", type="primary",
                     disabled=len(st.session_state.slots) == 0):
            st.session_state.adim = 4
            autosave()
            st.rerun()


# ─── SAYFA: Adım 4 — Desen Seçimi ────────────────────────────────────────────
def adim_desen_secimi():
    st.header("Desen Seçimi")

    alan   = st.session_state.alan
    rows_g = alan.get("grid_rows", 20)
    cols_g = alan.get("grid_cols", 25)
    tas_sinif = slots_to_color_map(st.session_state.slots)

    # Canlı önizleme — küçük grid
    prev_rows = min(rows_g, 15)
    prev_cols = min(cols_g, 20)

    desen_cols = st.columns(2)
    desen_keys = list(DESENLER.keys())

    for i, desen_key in enumerate(desen_keys):
        col = desen_cols[i % 2]
        with col:
            emoji = DESEN_EMOJILERI[desen_key]
            label = DESENLER[desen_key]
            secili = st.session_state.desen == desen_key

            # Önizleme görsel üret
            prev_grid = generate_pattern(desen_key, prev_rows, prev_cols)
            prev_img  = render_pattern_preview_pil(prev_grid, color_map=tas_sinif, cell_px=18)

            border = "3px solid #FF4B4B" if secili else "2px solid #dddddd"
            st.markdown(
                f'<div style="border:{border};border-radius:8px;padding:8px;margin-bottom:12px">',
                unsafe_allow_html=True,
            )
            st.image(prev_img, use_container_width=True)
            btn_label = f"{emoji} {'✓ ' if secili else ''}{label}"
            if st.button(btn_label, key=f"desen_{desen_key}", use_container_width=True,
                          type="primary" if secili else "secondary"):
                st.session_state.desen = desen_key
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

    st.divider()
    col_nav1, col_nav2 = st.columns([1, 5])
    with col_nav1:
        if st.button("← Geri"):
            st.session_state.adim = 3
            st.rerun()
    with col_nav2:
        if st.button("Devam → Render", type="primary"):
            st.session_state.adim = 5
            autosave()
            st.rerun()


# ─── SAYFA: Adım 5 — Render ───────────────────────────────────────────────────
def adim_render():
    st.header("Görsel Render")

    alan      = st.session_state.alan
    desen     = st.session_state.desen
    rows_g    = alan.get("grid_rows", 20)
    cols_g    = alan.get("grid_cols", 25)
    paver_w   = alan.get("paver_w", 20)
    paver_h   = alan.get("paver_h", 20)
    tas_sinif = slots_to_color_map(st.session_state.slots)

    # Grid — CPU'da, anlık (yalnızca desen/boyut değişince yenilenir)
    if st.session_state.grid is None:
        st.session_state.grid = generate_pattern(desen, rows_g, cols_g)

    grid = st.session_state.grid

    # Fire payı + işçilik — bom'dan önce tanımlanmalı
    _col_w, _col_i = st.columns(2)
    with _col_w:
        waste_pct = st.slider(
            "Fire Payı (%)", min_value=0, max_value=25,
            value=st.session_state.waste_pct, step=1,
            help="Kenar kesimi, kırık ve nakliye firesi. Sipariş miktarına eklenir.",
            key="waste_slider",
        )
        if waste_pct != st.session_state.waste_pct:
            st.session_state.waste_pct = waste_pct
            st.session_state.bom = None
    with _col_i:
        iscilik_m2 = st.number_input(
            "İşçilik (TL/m²)", min_value=0, max_value=5000,
            value=st.session_state.iscilik_m2, step=10,
            help="Döşeme işçiliği m² birim fiyatı. 0 girince teklif tutarına eklenmez.",
            key="iscilik_input",
        )
        if iscilik_m2 != st.session_state.iscilik_m2:
            st.session_state.iscilik_m2 = iscilik_m2

    tab1, tab2 = st.tabs(["📐 Algoritmik Önizleme", "🎨 Gerçekçi AI Render"])

    # ── Tab 1: Algoritmik önizleme (< 1 saniye, GPU gerekmez) ────────────────
    with tab1:
        mask = st.session_state.exclusion_mask

        prev_img = render_pattern_preview_pil(grid, color_map=tas_sinif, cell_px=12, mask=mask)
        st.image(prev_img, caption=f"Desen: {DESENLER[desen]}", use_container_width=True)

        # ── Alan şekillendirme (exclusion editor) ─────────────────────────────
        with st.expander("✂️ Alan Şekillendirme — Hariç Tutulan Hücreler", expanded=False):
            st.caption(
                "Dikdörtgen çizerek hücreler dışarıda bırakılabilir (L-şekil, havuz kenarı, merdiven dolgusu...)  \n"
                "Gri × işaretli hücreler malzeme listesine eklenmez."
            )

            MAX_CANVAS_W = 700
            cell_px_edit = max(8, min(20, MAX_CANVAS_W // max(cols_g, 1)))
            canvas_w     = cols_g * cell_px_edit
            canvas_h     = rows_g * cell_px_edit

            # Mevcut maskle arka plan görüntüsü üret
            bg_pil = render_pattern_preview_pil(
                grid, color_map=tas_sinif, cell_px=cell_px_edit, mask=mask
            )

            try:
                from streamlit_drawable_canvas import st_canvas

                canvas_result = st_canvas(
                    fill_color="rgba(255, 60, 60, 0.25)",
                    stroke_width=1,
                    stroke_color="rgba(200, 0, 0, 0.7)",
                    background_image=bg_pil,
                    update_streamlit=True,
                    height=canvas_h,
                    width=canvas_w,
                    drawing_mode="rect",
                    key=f"exc_canvas_{st.session_state.canvas_key}",
                )

                # Çizilen dikdörtgenleri → mask hücrelerine çevir
                if canvas_result.json_data is not None:
                    objects = canvas_result.json_data.get("objects", [])
                    if objects:
                        import numpy as _np
                        new_mask = _np.ones((rows_g, cols_g), dtype=bool)
                        for obj in objects:
                            if obj["type"] != "rect":
                                continue
                            left = obj["left"]
                            top  = obj["top"]
                            w    = obj["width"]  * obj.get("scaleX", 1)
                            h    = obj["height"] * obj.get("scaleY", 1)
                            r0 = max(0, int(top  // cell_px_edit))
                            c0 = max(0, int(left // cell_px_edit))
                            r1 = min(rows_g - 1, int((top  + h - 1) // cell_px_edit))
                            c1 = min(cols_g - 1, int((left + w - 1) // cell_px_edit))
                            new_mask[r0:r1 + 1, c0:c1 + 1] = False

                        prev = st.session_state.exclusion_mask
                        import numpy as _np2
                        changed = (prev is None) or not _np2.array_equal(new_mask, prev)
                        if changed:
                            st.session_state.exclusion_mask = new_mask
                            st.session_state.bom = None
                            mask = new_mask

            except ImportError:
                st.warning("streamlit-drawable-canvas kurulu değil: `pip install streamlit-drawable-canvas`")

            # Özet + reset
            excl_count = int((~mask).sum()) if mask is not None else 0
            total_cells = rows_g * cols_g
            col_info, col_reset = st.columns([3, 1])
            with col_info:
                if excl_count > 0:
                    st.info(
                        f"**{excl_count:,}** hücre hariç tutuldu  "
                        f"({excl_count / total_cells * 100:.1f}%)  |  "
                        f"Dahil: **{total_cells - excl_count:,}** hücre"
                    )
                else:
                    st.success("Tüm hücreler dahil (dikdörtgen alan)")
            with col_reset:
                if st.button("Tümünü Dahil Et", key="mask_reset"):
                    st.session_state.exclusion_mask = None
                    st.session_state.bom = None
                    st.session_state.canvas_key += 1
                    st.rerun()

        # Mask değiştiyse BoM'u yenile
        if st.session_state.bom is None:
            bom_data = calculate_bom(
                grid, paver_w, paver_h,
                color_map=tas_sinif,
                waste_percent=waste_pct,
                mask=st.session_state.exclusion_mask,
            )
            st.session_state.bom = bom_data["rows"]
        bom_rows = st.session_state.bom

        st.subheader("Malzeme Listesi (Özet)")
        toplam_adet         = sum(r["adet"]          for r in bom_rows)
        toplam_adet_siparis = sum(r["adet_siparis"]  for r in bom_rows)
        toplam_m2           = sum(r["m2"]            for r in bom_rows)
        toplam_m2_siparis   = sum(r["m2_siparis"]    for r in bom_rows)
        toplam_tutar        = sum(r["toplam"]        for r in bom_rows)

        bom_cols = st.columns(len(bom_rows) + 1)
        for i, row in enumerate(bom_rows):
            with bom_cols[i]:
                st.image(renk_kart(row["renk_hex"], size=(80, 30)))
                st.metric(row["ad"], f"{row['adet_siparis']:,} adet",
                          help=f"Net: {row['adet']:,} adet | +%{waste_pct} fire")
                st.caption(
                    f"{row['m2_siparis']:.1f} m²  |  "
                    f"{row['birim_fiyat']:.0f} TL/m²  |  "
                    f"**{row['toplam']:,.0f} TL**"
                )
        with bom_cols[-1]:
            st.metric("SİPARİŞ TOPLAM", f"{toplam_adet_siparis:,} adet",
                      help=f"Net: {toplam_adet:,} adet | +%{waste_pct} fire")
            st.caption(f"{toplam_m2_siparis:.1f} m² | **{toplam_tutar:,.0f} TL**")

        # ── Maliyet özeti ─────────────────────────────────────────────────────
        iscilik_m2  = st.session_state.iscilik_m2
        iscilik_tl  = round(toplam_m2_siparis * iscilik_m2, 2)
        kdvsiz      = round(toplam_tutar + iscilik_tl, 2)
        kdv_tl      = round(kdvsiz * 0.20, 2)
        genel_toplam = round(kdvsiz + kdv_tl, 2)

        st.divider()
        mc1, mc2, mc3, mc4 = st.columns(4)
        mc1.metric("Malzeme",
                   f"{toplam_tutar:,.0f} TL",
                   help=f"Sipariş alanı bazlı ({toplam_m2_siparis:.1f} m²)")
        mc2.metric(f"İşçilik ({iscilik_m2} TL/m²)",
                   f"{iscilik_tl:,.0f} TL" if iscilik_m2 > 0 else "—",
                   help="Döşeme işçiliği")
        mc3.metric("KDV (%20)", f"{kdv_tl:,.0f} TL")
        mc4.metric("Genel Toplam", f"{genel_toplam:,.0f} TL")

        if st.button("Desen Yenile (yeni seed)", key="yenile_desen"):
            st.session_state.grid = None
            st.session_state.bom  = None
            st.session_state.exclusion_mask = None
            st.session_state.canvas_key += 1
            st.rerun()

    # ── Tab 2: Gerçekçi AI Render ─────────────────────────────────────────────
    with tab2:
        site_photo = alan.get("site_photo")

        # ── Disclaimer ────────────────────────────────────────────────────────
        st.warning(
            "**TASLAK GÖRSELİ** — Bu render yapay zeka (Stable Diffusion) tarafından "
            "üretilmekte olup yalnızca genel kompozisyon ve desen yerleşimi hakkında "
            "fikir vermek amacıyla tasarlanmıştır. "
            "Gerçek taş rengi, doku ve yüzey kalitesi farklılık gösterebilir. "
            "Nihai görünüm için taş örneklerini yerinde inceleyiniz."
        )

        # ── Seçili taş karşılaştırma paneli ──────────────────────────────────
        slots_mevcut = st.session_state.get("slots", [])
        if slots_mevcut:
            with st.expander("Seçili Taşlar — Renk & Doku Referansı", expanded=False):
                cols_tas = st.columns(len(slots_mevcut))
                for i, slot in enumerate(slots_mevcut):
                    with cols_tas[i]:
                        hex_kod = slot.get("hex", "#888888")
                        ad      = slot.get("ad", f"Taş {i+1}")
                        boyut   = slot.get("boyut", "")
                        kw      = slot.get("prompt_keywords", "")
                        # Renk karesi
                        swatch = renk_kart(hex_kod, size=(80, 50))
                        st.image(swatch, use_container_width=False)
                        st.caption(f"**{ad}**")
                        if boyut:
                            st.caption(boyut)
                        if kw:
                            st.caption(f"*{kw}*")

        if site_photo is None:
            st.info("2. adımda site fotoğrafı yüklenmiş olmalıdır.")
        else:
            col_r1, col_r2 = st.columns(2)
            with col_r1:
                st.image(site_photo, caption="Orijinal fotoğraf", use_container_width=True)
            with col_r2:
                if st.session_state.render_img is not None:
                    render_display = _taslak_overlay(st.session_state.render_img)
                    elapsed_cap = (
                        f"  ·  {st.session_state.render_elapsed}s"
                        if st.session_state.render_elapsed else ""
                    )
                    st.image(render_display,
                             caption=f"SD+ControlNet render (TASLAK){elapsed_cap}",
                             use_container_width=True)
                else:
                    st.markdown(
                        "<div style='height:200px;display:flex;align-items:center;"
                        "justify-content:center;background:#f0f0f0;border-radius:8px;"
                        "color:#888'>Render bekleniyor</div>",
                        unsafe_allow_html=True,
                    )

            st.divider()
            from core.render_client import render_available, health_check, _is_runpod

            if not render_available():
                st.warning(
                    "GPU render servisi yapılandırılmamış. "
                    "`RENDER_API_URL` ortam değişkenini ayarlayın."
                )
            elif st.session_state.render_running:
                # ── Render devam ediyor: progress bar göster ──────────────
                bar       = st.progress(0.05, text="Hazırlanıyor…")
                status_el = st.empty()

                def _on_poll(msg: str, pct: float):
                    bar.progress(pct, text=msg)
                    status_el.caption(f"⏳ {msg}")

                _sd_render_basla(site_photo, desen, on_poll=_on_poll)
                # _sd_render_basla → st.rerun() çağırır, buraya dönülmez
            else:
                # ── Render tamamlandı: toast + yeniden render butonu ──────
                if st.session_state.render_just_done:
                    elapsed = st.session_state.render_elapsed
                    st.toast(f"Render tamamlandi! ({elapsed}s)", icon="✅")
                    st.session_state.render_just_done = False

                # ── Bilgi satırı: warm/cold tahmin ────────────────────────
                health = health_check()
                if health and "error" not in health:
                    if _is_runpod():
                        warm_workers = health.get("workerCount", health.get("workers", {}).get("running", 0))
                        if warm_workers and int(warm_workers) > 0:
                            zaman_tahmin = "~22–30 saniye (worker hazir)"
                            zaman_icon   = "☁️⚡"
                        else:
                            zaman_tahmin = "~35–55 saniye (cold start dahil)"
                            zaman_icon   = "☁️"
                        st.caption(
                            f"{zaman_icon} RunPod Serverless  |  "
                            f"Tahmini sure: {zaman_tahmin}  |  "
                            "~$0.06–0.15/render"
                        )
                    else:
                        st.caption(
                            f"GPU: {health.get('device','?')}  |  "
                            f"VRAM: {health.get('vram_gb','?')} GB  |  "
                            "Tahmini sure: ~25 saniye"
                        )
                else:
                    st.caption("☁️ RunPod Serverless  |  Tahmini sure: ~22–55 saniye")

                if st.session_state.render_img is None:
                    st.info(
                        "Algoritmik onizlemeyi begendiyseniz gercekci render olusturabilirsiniz. "
                        "Render sirasinda bu sayfadan ayrilmayiniz."
                    )
                else:
                    elapsed_str = (
                        f"  |  Son render: {st.session_state.render_elapsed}s"
                        if st.session_state.render_elapsed else ""
                    )
                    st.caption(f"Render hazir{elapsed_str}  — yeni desen veya seed ile tekrar olusturabilirsiniz.")

                if st.button("🎨 Gercekci Render Olustur", type="primary",
                             key="render_baslat"):
                    st.session_state.render_running = True
                    st.rerun()

    st.divider()
    col_nav1, col_nav2 = st.columns([1, 5])
    with col_nav1:
        if st.button("← Geri"):
            st.session_state.adim = 4
            st.rerun()
    with col_nav2:
        if st.button("Devam → Çıktılar & Teklif", type="primary"):
            _L = i18n(st.session_state.lang)
            km = render_grid_map(
                st.session_state.grid, paver_w, paver_h, color_map=tas_sinif,
                mask=st.session_state.exclusion_mask,
                title=_L["grid_title"],
                labels={0: _L["cell_0"], 1: _L["cell_1"], 2: _L["cell_2"]},
            )
            st.session_state.grid_map = km
            _storage_save_pil(km, "kurulum_haritasi.png")
            st.session_state.adim = 6
            st.session_state.status = "completed"
            autosave()
            st.rerun()


def _sd_render_basla(site_photo: np.ndarray, desen: str, on_poll=None):
    """Render API'ye istek atar (RunPod veya FastAPI), sonucu session state'e ve storage'a yazar."""
    import time as _time
    from core.render_client import render_site
    t0 = _time.time()
    render_img, depth_img, hata = render_site(
        site_photo, pattern_style=desen, on_poll=on_poll,
        stone_slots=st.session_state.get("slots", []),
    )
    elapsed = round(_time.time() - t0, 1)
    if hata:
        st.warning(f"Render hatası: {hata}")
        st.session_state.render_just_done = False
    else:
        st.session_state.render_img       = render_img
        st.session_state.render_elapsed   = elapsed
        st.session_state.render_just_done = True
        render_url = _storage_save_pil(render_img, "render.jpg", "image/jpeg")
        project_id = st.session_state.get("project_id")
        if project_id and render_url:
            _get_project_db().update_files(project_id, render_url=render_url)
    st.session_state.render_running = False
    st.rerun()


def _storage_save_pil(img, filename: str, mime: str = "image/png") -> str:
    """PIL Image'ı storage'a kaydeder, URL döndürür (hata olursa boş string)."""
    from io import BytesIO
    project_id = st.session_state.get("project_id")
    if not project_id:
        return ""
    try:
        fmt = "JPEG" if "jpeg" in mime or filename.endswith(".jpg") else "PNG"
        buf = BytesIO()
        img.save(buf, format=fmt, quality=90 if fmt == "JPEG" else None)
        return get_storage().save(project_id, filename, buf.getvalue())
    except Exception:
        return ""


def _storage_save_bytes(data: bytes, filename: str) -> str:
    """Ham bytes'ı storage'a kaydeder, URL döndürür."""
    project_id = st.session_state.get("project_id")
    if not project_id:
        return ""
    try:
        return get_storage().save(project_id, filename, data)
    except Exception:
        return ""


def _crm_kaydet(musteri: dict, alan: dict, bom_rows: list, slots: list,
                desen: str, project_id: str):
    """
    M2 — Doğrudan CRM API entegrasyonu.
    CRM_API_URL ortam değişkeni ayarlandığında çalışır.
    CRM seçimine göre bu fonksiyon M2'de tamamlanacak:
      HubSpot:  hubspot.crm.deals.basic_api.create(...)
      Bitrix24: requests.post(BITRIX_WEBHOOK + "/crm.deal.add.json", ...)
      Diğer:    requests.post(CRM_API_URL, json=payload)
    """
    from datetime import datetime
    crm_api_url   = os.environ.get("CRM_API_URL", "")
    toplam_tutar  = sum(r["toplam"] for r in bom_rows)
    storage       = get_storage()

    # signed_url: STORAGE_TOKEN_KEY varsa HMAC imzalı URL, yoksa sade URL
    # (M1: nginx static + plain URL; M2: R2 presigned)
    payload = {
        "project_id":     project_id,
        "tarih":          datetime.now().strftime("%Y-%m-%d %H:%M"),
        "musteri":        musteri,
        "alan_m2":        alan.get("m2", 0),
        "desen":          desen,
        "toplam_tutar":   toplam_tutar,
        "render_url":     storage.signed_url(project_id, "render.jpg"),
        "teklif_pdf_url": storage.signed_url(project_id, "teklif.pdf"),
        "bom_xlsx_url":   storage.signed_url(project_id, "bom.xlsx"),
        "taslar":         [{"ad": s["ad"], "boyut": s["boyut"], "fiyat_m2": s["fiyat_m2"]} for s in slots],
        "bom":            [{"ad": r["ad"], "adet": r["adet"], "m2": r["m2"], "toplam": r["toplam"]} for r in bom_rows],
    }

    # M2'de CRM seçimine göre bu blok değiştirilecek
    try:
        import httpx
        resp = httpx.post(crm_api_url, json=payload, timeout=15)
        resp.raise_for_status()
        crm_id = resp.json().get("id", "")
        st.session_state["crm_kayit_tamam"] = True
        st.session_state.status = "sent"
        _get_project_db().update_status(project_id, "sent", crm_id=crm_id or None)
    except Exception as e:
        st.error(f"CRM kaydı başarısız: {e}")
    st.rerun()


# ─── SAYFA: Adım 6 — Çıktılar & Teklif ──────────────────────────────────────
def adim_ciktilar():
    st.header("Çıktılar & Teklif PDF")

    grid     = st.session_state.grid
    bom_rows = st.session_state.bom
    alan     = st.session_state.alan
    musteri  = st.session_state.musteri
    tas_sinif = slots_to_color_map(st.session_state.slots)
    paver_w  = alan.get("paver_w", 20)
    paver_h  = alan.get("paver_h", 20)

    if grid is None or bom_rows is None:
        st.error("Önce render adımını tamamlayın.")
        return

    # Kurulum haritası (hazır değilse üret)
    _L = i18n(st.session_state.lang)
    if st.session_state.grid_map is None:
        st.session_state.grid_map = render_grid_map(
            grid, paver_w, paver_h, color_map=tas_sinif,
            mask=st.session_state.exclusion_mask,
            title=_L["grid_title"],
            labels={0: _L["cell_0"], 1: _L["cell_1"], 2: _L["cell_2"]},
        )

    tab_bom, tab_harita, tab_teklif, tab_crm = st.tabs(
        ["📋 Malzeme Listesi", "🗺️ Kurulum Haritası", "📄 Teklif PDF", "🔗 CRM'e Kaydet"]
    )

    # ── Malzeme Listesi ───────────────────────────────────────────────────────
    with tab_bom:
        waste_pct  = st.session_state.waste_pct
        iscilik_m2 = st.session_state.iscilik_m2
        st.subheader(f"Detaylı Malzeme Listesi (Fire: %{waste_pct}  |  İşçilik: {iscilik_m2} TL/m²)")

        toplam_adet         = sum(r["adet"]          for r in bom_rows)
        toplam_adet_siparis = sum(r["adet_siparis"]  for r in bom_rows)
        toplam_m2           = sum(r["m2"]            for r in bom_rows)
        toplam_m2_siparis   = sum(r["m2_siparis"]    for r in bom_rows)
        malzeme_toplam      = round(sum(r["toplam"]  for r in bom_rows), 2)
        iscilik_toplam      = round(toplam_m2_siparis * iscilik_m2, 2)
        kdvsiz              = round(malzeme_toplam + iscilik_toplam, 2)
        kdv                 = round(kdvsiz * 0.20, 2)
        toplam_kdvli        = round(kdvsiz + kdv, 2)

        import pandas as pd
        df = pd.DataFrame(bom_rows)[["ad", "boyut", "adet", "m2", "adet_siparis", "m2_siparis", "birim_fiyat", "toplam"]]
        df.columns = ["Taş Adı", "Boyut", "Net Adet", "Net m²",
                      f"Sipariş Adet (+%{waste_pct})", f"Sipariş m² (+%{waste_pct})",
                      "Birim Fiyat (TL/m²)", "Malzeme Toplam (TL)"]
        df["Malzeme Toplam (TL)"]   = df["Malzeme Toplam (TL)"].map("{:,.0f}".format)
        df["Birim Fiyat (TL/m²)"]  = df["Birim Fiyat (TL/m²)"].map("{:.0f}".format)
        df["Net m²"]                = df["Net m²"].map("{:.2f}".format)
        df[f"Sipariş m² (+%{waste_pct})"] = df[f"Sipariş m² (+%{waste_pct})"].map("{:.2f}".format)
        st.dataframe(df, use_container_width=True, hide_index=True)

        st.caption(f"Net: tasarımın gerektirdiği.  Sipariş: net × (1 + %{waste_pct}) fire.  Malzeme Toplam = sipariş m² × birim fiyat.")

        # Maliyet özeti
        col_m1, col_m2, col_m3, col_m4, col_m5, col_m6 = st.columns(6)
        col_m1.metric("Net Alan",         f"{toplam_m2:.1f} m²")
        col_m2.metric(f"Sipariş (+%{waste_pct})", f"{toplam_m2_siparis:.1f} m²",
                      delta=f"+{toplam_m2_siparis - toplam_m2:.1f} m² fire")
        col_m3.metric("Malzeme",          f"{malzeme_toplam:,.0f} TL")
        col_m4.metric(f"İşçilik",
                      f"{iscilik_toplam:,.0f} TL" if iscilik_m2 > 0 else "—",
                      help=f"{iscilik_m2} TL/m² × {toplam_m2_siparis:.1f} m²")
        col_m5.metric("KDV Hariç",        f"{kdvsiz:,.0f} TL")
        col_m6.metric("KDV Dahil (%20)",  f"{toplam_kdvli:,.0f} TL")

        # Excel indir + storage'a kaydet
        excel_bytes = _bom_excel_olustur(bom_rows, musteri, alan,
                                         malzeme_toplam, iscilik_toplam, kdv, toplam_kdvli,
                                         lang=st.session_state.lang)
        if excel_bytes:
            _storage_save_bytes(excel_bytes, "bom.xlsx")
        st.download_button(
            "⬇️ Excel İndir (Muhasebe)",
            data=excel_bytes,
            file_name=f"bom_{musteri.get('ad','proje').replace(' ','_')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    # ── Kurulum Haritası ──────────────────────────────────────────────────────
    with tab_harita:
        grid_rows, grid_cols = grid.shape
        total_cells = grid_rows * grid_cols
        use_zones   = total_cells > AUTO_ZONE_THRESHOLD

        proje_adi = musteri.get("ad", "proje").replace(" ", "_")

        if use_zones:
            # ── Zone modu ─────────────────────────────────────────────────────
            zone_r = st.selectbox(
                "Bölge başına satır", [10, 15, 20, 25], index=2, key="zone_rows_sel"
            )
            zone_c = st.selectbox(
                "Bölge başına sütun", [15, 20, 25, 30], index=2, key="zone_cols_sel"
            )
            import math as _math
            n_zr = _math.ceil(grid_rows / zone_r)
            n_zc = _math.ceil(grid_cols / zone_c)
            st.caption(
                f"Grid: {grid_rows}x{grid_cols} ({total_cells:,} hücre)  ·  "
                f"**{n_zr * n_zc} bölge** ({n_zr} satir x {n_zc} sütun)"
            )

            zones = render_grid_map_zones(
                grid, paver_w, paver_h,
                color_map=tas_sinif,
                mask=st.session_state.exclusion_mask,
                zone_rows=zone_r, zone_cols=zone_c,
                labels={0: _L["cell_0"], 1: _L["cell_1"], 2: _L["cell_2"]},
                zone_prefix=_L["zone_prefix"],
            )
            zone_keys = list(zones.keys())
            sel_zone = st.selectbox("Görüntülenecek bölge", zone_keys, key="zone_sel")
            st.subheader(f"Kurulum Haritası — Bölge {sel_zone}")
            st.image(zones[sel_zone], use_container_width=True)

            # Seçili bölge PNG indir
            buf = BytesIO()
            zones[sel_zone].save(buf, format="PNG", dpi=(150, 150))
            dl_cols = st.columns(2)
            dl_cols[0].download_button(
                f"⬇️ Bölge {sel_zone} PNG",
                data=buf.getvalue(),
                file_name=f"bolge_{sel_zone}_{proje_adi}.png",
                mime="image/png",
            )
            # Tüm bölgeler ZIP
            import zipfile, io as _io
            zip_buf = _io.BytesIO()
            with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for zid, zimg in zones.items():
                    zb = _io.BytesIO()
                    zimg.save(zb, format="PNG", dpi=(150, 150))
                    zf.writestr(f"bolge_{zid}.png", zb.getvalue())
            dl_cols[1].download_button(
                "⬇️ Tüm Bölgeler (ZIP)",
                data=zip_buf.getvalue(),
                file_name=f"harita_tum_bolgeler_{proje_adi}.zip",
                mime="application/zip",
            )

        else:
            # ── Tek görsel modu ───────────────────────────────────────────────
            st.subheader("Kurulum Haritası")
            st.image(st.session_state.grid_map, use_container_width=True)
            buf = BytesIO()
            st.session_state.grid_map.save(buf, format="PNG", dpi=(150, 150))
            st.download_button(
                "⬇️ Harita İndir (PNG, 150 DPI)",
                data=buf.getvalue(),
                file_name=f"kurulum_haritasi_{proje_adi}.png",
                mime="image/png",
            )

        # ── HTML (mobil) — her zaman ──────────────────────────────────────────
        st.divider()
        st.markdown("#### 📱 Mobil Harita (HTML)")
        st.caption(
            "Telefonda açılır, pinch-zoom yapılabilir. "
            "Sahadaki usta doğrudan hücre kodunu görür."
        )
        html_content = render_grid_html(
            grid, color_map=tas_sinif,
            mask=st.session_state.exclusion_mask,
            paver_w_cm=paver_w, paver_h_cm=paver_h,
            title=f"{_L['grid_title']} — {musteri.get('proje_ad', '')} {musteri.get('ad', '')}",
            labels={0: _L["cell_0"], 1: _L["cell_1"], 2: _L["cell_2"]},
            lang=st.session_state.lang,
        )
        dl_html_col, dl_dxf_col = st.columns(2)
        dl_html_col.download_button(
            "⬇️ Mobil HTML İndir",
            data=html_content.encode("utf-8"),
            file_name=f"harita_mobil_{proje_adi}.html",
            mime="text/html",
        )

        # ── DXF / AutoCAD ─────────────────────────────────────────────────────
        try:
            dxf_bytes = export_grid_dxf(
                grid, paver_w_cm=paver_w, paver_h_cm=paver_h,
                color_map=tas_sinif,
                mask=st.session_state.exclusion_mask,
                proje_ad=f"{musteri.get('proje_ad','')} — {musteri.get('ad','')}",
                labels={0: _L["cell_0"], 1: _L["cell_1"], 2: _L["cell_2"]},
            )
            dl_dxf_col.download_button(
                "⬇️ AutoCAD DXF İndir",
                data=dxf_bytes,
                file_name=f"kurulum_{proje_adi}.dxf",
                mime="application/dxf",
            )
        except ImportError:
            dl_dxf_col.caption("DXF: `pip install ezdxf`")

    # ── Teklif PDF ────────────────────────────────────────────────────────────
    with tab_teklif:
        st.subheader("Teklif PDF Oluştur")

        col_t1, col_t2 = st.columns(2)
        with col_t1:
            odeme_vadesi = st.selectbox("Ödeme Vadesi", ["Peşin", "Net 15 gün", "Net 30 gün", "Net 45 gün"])
            odeme_yontemi = st.selectbox("Ödeme Yöntemi", ["Havale / EFT", "Çek", "Kredi Kartı"])
        with col_t2:
            iskonto = st.number_input("İskonto (%)", min_value=0.0, max_value=50.0, value=0.0, step=1.0)
            notlar  = st.text_area("Notlar", height=80, placeholder="Özel talimat veya notlar...")

        if st.button("📄 Teklif PDF Oluştur", type="primary"):
            with st.spinner("PDF oluşturuluyor…"):
                pdf_bytes = _teklif_pdf_olustur(
                    musteri=musteri,
                    alan=alan,
                    bom_rows=bom_rows,
                    iscilik_m2=st.session_state.iscilik_m2,
                    iskonto_pct=iskonto,
                    odeme_vadesi=odeme_vadesi,
                    odeme_yontemi=odeme_yontemi,
                    notlar=notlar,
                    grid_map=st.session_state.grid_map,
                    render_img=st.session_state.render_img,
                    lang=st.session_state.lang,
                )
            if pdf_bytes:
                pdf_url = _storage_save_bytes(pdf_bytes, "teklif.pdf")
                st.session_state["teklif_pdf_url"] = pdf_url
            st.success("PDF hazır!")
            st.download_button(
                "⬇️ Teklif PDF İndir",
                data=pdf_bytes,
                file_name=f"teklif_{musteri.get('ad','musteri').replace(' ','_')}.pdf",
                mime="application/pdf",
            )

    # ── CRM'e Kaydet ──────────────────────────────────────────────────────────
    with tab_crm:
        st.subheader("CRM'e Kaydet")

        crm_api_ready = bool(os.environ.get("CRM_API_URL", ""))

        if crm_api_ready:
            # M2: Doğrudan CRM API entegrasyonu aktif
            crm_kayitli = st.session_state.get("crm_kayit_tamam", False)
            if crm_kayitli:
                st.success("CRM'e kaydedildi ✓")
                if st.button("Tekrar Gönder", key="crm_tekrar"):
                    st.session_state["crm_kayit_tamam"] = False
                    st.rerun()
            else:
                if st.button("🔗 CRM'e Kaydet", type="primary", key="crm_gonder"):
                    _crm_kaydet(musteri, alan, bom_rows, st.session_state.slots,
                                st.session_state.desen, st.session_state.get("project_id",""))
        else:
            # M1: Manuel akış — dosyaları indir, n8n webhook URL'lerini göster
            st.info(
                "**M1 — Manuel / n8n Akışı**  \n"
                "`CRM_API_URL` ayarlandığında bu sekme otomatik aktif olur.  \n"
                "Şimdilik: aşağıdaki URL'leri n8n workflow'una kopyalayın."
            )
            project_id = st.session_state.get("project_id", "")
            if project_id:
                _stor = get_storage()
                render_url = _stor.signed_url(project_id, "render.jpg")
                pdf_url    = _stor.signed_url(project_id, "teklif.pdf")
                xlsx_url   = _stor.signed_url(project_id, "bom.xlsx")

                st.markdown("**Dosya URL'leri** (n8n / mail gönderimi için):")
                col_u1, col_u2, col_u3 = st.columns(3)
                with col_u1:
                    if render_url:
                        st.markdown(f"[Render PNG]({render_url})")
                    else:
                        st.caption("Render: henüz yok")
                with col_u2:
                    if pdf_url:
                        st.markdown(f"[Teklif PDF]({pdf_url})")
                    else:
                        st.caption("PDF: henüz üretilmedi")
                with col_u3:
                    if xlsx_url:
                        st.markdown(f"[BoM Excel]({xlsx_url})")
                    else:
                        st.caption("Excel: henüz yok")

                if not render_url:
                    st.caption(
                        "URL'ler boş görünüyorsa `STORAGE_BASE_URL` ortam değişkenini ayarlayın.  \n"
                        "`deploy/nginx_files.conf` ve `deploy/.env.example` dosyalarına bakın."
                    )
                st.caption(f"Proje ID: `{project_id}`")

    st.divider()
    col_nav1, col_nav2 = st.columns([1, 5])
    with col_nav1:
        if st.button("← Geri"):
            st.session_state.adim = 5
            st.rerun()
    with col_nav2:
        if st.button("🔄 Yeni Proje Başlat"):
            for key in ["adim", "musteri", "alan", "slots", "desen",
                        "grid", "bom", "render_img", "grid_map", "bom_rapor",
                        "render_running", "project_id", "teklif_pdf_url",
                        "crm_kayit_tamam", "waste_pct", "exclusion_mask", "canvas_key"]:
                if key in st.session_state:
                    del st.session_state[key]
            st.rerun()


# ─── Excel BoM üretici ────────────────────────────────────────────────────────
def _bom_excel_olustur(bom_rows: list, musteri: dict, alan: dict,
                        malzeme_toplam: float, iscilik_toplam: float,
                        kdv: float, toplam_kdvli: float,
                        lang: str = "tr") -> bytes:
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from datetime import date
        import random

        L  = i18n(lang)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = L["excel_sheet"]

        bold        = Font(bold=True)
        header_fill = PatternFill("solid", fgColor="2C2C2C")
        header_font = Font(bold=True, color="FFFFFF")
        thin        = Side(style="thin")
        border      = Border(left=thin, right=thin, top=thin, bottom=thin)

        # Başlık
        ws.merge_cells("A1:J1")
        ws["A1"] = L["excel_title"]
        ws["A1"].font = Font(bold=True, size=14)
        ws["A1"].alignment = Alignment(horizontal="center")

        # Müşteri bilgileri
        bilgiler = [
            (L["excel_musteri"],   musteri.get("ad", "")),
            (L["excel_proje"],     musteri.get("proje_ad", "")),
            (L["excel_adres"],     musteri.get("proje_adres", "")),
            (L["excel_tel_mail"],  f"{musteri.get('tel','')} / {musteri.get('mail','')}"),
            (L["excel_vkn"],       musteri.get("vkn", "")),
            (L["excel_sip_no"],    f"SP-{date.today().strftime('%Y%m%d')}-{random.randint(100,999)}"),
            (L["excel_tarih"],     date.today().strftime("%d.%m.%Y")),
            (L["excel_alan"],      f"{alan.get('en',0):.1f}m x {alan.get('boy',0):.1f}m = {alan.get('m2',0):.1f} m2"),
        ]
        for i, (lbl, val) in enumerate(bilgiler, start=2):
            ws[f"A{i}"] = lbl;  ws[f"A{i}"].font = bold
            ws[f"B{i}"] = val

        row = len(bilgiler) + 3

        # Tablo başlıkları
        headers = [L["excel_urun_kodu"], L["col_tas_adi"], L["col_boyut"],
                   L["col_net_adet"], L["col_net_m2"],
                   L["col_sip_adet"], L["col_sip_m2"],
                   L["col_birim"], L["col_iskonto"], L["col_toplam"]]
        for j, h in enumerate(headers, start=1):
            c = ws.cell(row=row, column=j, value=h)
            c.font        = header_font
            c.fill        = header_fill
            c.alignment   = Alignment(horizontal="center")
            c.border      = border

        row += 1
        for item in bom_rows:
            ws.cell(row=row, column=1,  value=item["id"])
            ws.cell(row=row, column=2,  value=item["ad"])
            ws.cell(row=row, column=3,  value=item["boyut"])
            ws.cell(row=row, column=4,  value=item["adet"])
            ws.cell(row=row, column=5,  value=item["m2"])
            ws.cell(row=row, column=6,  value=item["adet_siparis"])
            ws.cell(row=row, column=7,  value=item["m2_siparis"])
            ws.cell(row=row, column=8,  value=item["birim_fiyat"])
            ws.cell(row=row, column=9,  value=0)
            ws.cell(row=row, column=10, value=item["toplam"])
            for j in range(1, 11):
                ws.cell(row=row, column=j).border = border
            row += 1

        # Toplamlar (10 sütun: A-J)
        kdvsiz = malzeme_toplam + iscilik_toplam
        toplam_rows = [
            ("", "", "", "", "", "", "", L["sum_malzeme"],       "", malzeme_toplam),
        ]
        if iscilik_toplam > 0:
            toplam_rows.append(
                ("", "", "", "", "", "", "", L["sum_exc_iscilik"], "", iscilik_toplam)
            )
        toplam_rows += [
            ("", "", "", "", "", "", "", L["sum_exc_kdvsiz"],  "", kdvsiz),
            ("", "", "", "", "", "", "", L["sum_kdv"],         "", kdv),
            ("", "", "", "", "", "", "", L["sum_genel"],       "", toplam_kdvli),
        ]
        for tr in toplam_rows:
            for j, val in enumerate(tr, start=1):
                c = ws.cell(row=row, column=j, value=val)
                if j in (8, 10):
                    c.font = bold
            row += 1

        # Sütun genişlikleri (A–J)
        for col_idx, width in enumerate([12, 22, 12, 12, 12, 14, 14, 22, 12, 20], start=1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

        buf = BytesIO()
        wb.save(buf)
        return buf.getvalue()

    except ImportError:
        return b""


# ─── Teklif PDF üretici ───────────────────────────────────────────────────────
def _teklif_pdf_olustur(musteri: dict, alan: dict, bom_rows: list,
                         iscilik_m2: float,
                         iskonto_pct: float, odeme_vadesi: str,
                         odeme_yontemi: str, notlar: str,
                         grid_map: Image.Image, render_img,
                         lang: str = "tr") -> bytes:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import cm
        from reportlab.lib import colors
        from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer,
                                         Table, TableStyle, Image as RLImage)
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from datetime import date
        import random

        L   = i18n(lang)
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4,
                                 leftMargin=2*cm, rightMargin=2*cm,
                                 topMargin=2*cm, bottomMargin=2*cm)
        styles  = getSampleStyleSheet()
        story   = []

        bold_style  = ParagraphStyle("Bold",   parent=styles["Normal"], fontName="Helvetica-Bold")
        title_style = ParagraphStyle("Title",  parent=styles["Title"],  fontSize=16, spaceAfter=4)
        h2_style    = ParagraphStyle("H2",     parent=styles["Heading2"])
        small_style = ParagraphStyle("Small",  parent=styles["Normal"], fontSize=8)

        # Firma bilgisi (env'den okunur, bos olabilir)
        firma_adi   = os.environ.get("FIRMA_ADI",   "")
        firma_adres = os.environ.get("FIRMA_ADRES", "")
        firma_tel   = os.environ.get("FIRMA_TEL",   "")
        firma_vkn   = os.environ.get("FIRMA_VKN",   "")
        firma_iban  = os.environ.get("FIRMA_IBAN",  "")

        if firma_adi:
            firma_lines = [firma_adi]
            if firma_adres: firma_lines.append(firma_adres)
            if firma_tel:   firma_lines.append(firma_tel)
            if firma_vkn:   firma_lines.append(f"VKN: {firma_vkn}")
            if firma_iban:  firma_lines.append(f"IBAN: {firma_iban}")
            story.append(Paragraph("<br/>".join(firma_lines), bold_style))
            story.append(Spacer(1, 0.3*cm))

        # Başlık
        story.append(Paragraph(L["doc_title"], title_style))
        siparis_no = f"TKL-{date.today().strftime('%Y%m%d')}-{random.randint(100,999)}"
        story.append(Paragraph(f"{L['teklif_no']}: {siparis_no}   |   {L['tarih']}: {date.today().strftime('%d.%m.%Y')}", small_style))
        story.append(Spacer(1, 0.4*cm))

        # Müşteri bilgileri tablosu
        musteri_data = [
            [L["sec_musteri"], ""],
            [L["lbl_musteri"],     musteri.get("ad", "")],
            [L["lbl_tel"],         musteri.get("tel", "")],
            [L["lbl_mail"],        musteri.get("mail", "")],
            [L["lbl_adres"],       musteri.get("adres", "")],
            [L["lbl_vkn"],         musteri.get("vkn", "")],
            [L["lbl_proje"],       musteri.get("proje_ad", "")],
            [L["lbl_proje_adres"], musteri.get("proje_adres", "")],
            [L["lbl_alan"],        f"{alan.get('en',0):.1f}m x {alan.get('boy',0):.1f}m = {alan.get('m2',0):.1f} m2"],
        ]
        t_musteri = Table(musteri_data, colWidths=[5*cm, 12*cm])
        t_musteri.setStyle(TableStyle([
            ("SPAN",       (0, 0), (1, 0)),
            ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#2C2C2C")),
            ("TEXTCOLOR",  (0, 0), (1, 0), colors.white),
            ("FONTNAME",   (0, 0), (1, 0), "Helvetica-Bold"),
            ("FONTNAME",   (0, 1), (0, -1), "Helvetica-Bold"),
            ("FONTSIZE",   (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f5f5")]),
            ("GRID",       (0, 0), (-1, -1), 0.5, colors.grey),
            ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_musteri)
        story.append(Spacer(1, 0.5*cm))

        # Malzeme listesi tablosu
        waste_pct  = st.session_state.get("waste_pct", 10)
        story.append(Paragraph(L["sec_malzeme"], h2_style))
        bom_header = [L["col_tas_adi"], L["col_boyut"],
                      L["col_net_adet"], L["col_net_m2"],
                      f"{L['col_sip_adet']} (+{waste_pct}%)", L["col_net_m2"],
                      L["col_birim"], L["col_toplam"]]
        bom_data   = [bom_header]
        for row in bom_rows:
            bom_data.append([
                row["ad"], row["boyut"],
                f"{row['adet']:,}",         f"{row['m2']:.2f}",
                f"{row['adet_siparis']:,}", f"{row['m2_siparis']:.2f}",
                f"{row['birim_fiyat']:.0f}", f"{row['toplam']:,.0f}",
            ])

        # Maliyet özeti hesabı
        malzeme_toplam    = sum(r["toplam"] for r in bom_rows)
        toplam_m2_siparis = sum(r["m2_siparis"] for r in bom_rows)
        iscilik_toplam    = round(toplam_m2_siparis * iscilik_m2, 2)
        ara_toplam        = round(malzeme_toplam + iscilik_toplam, 2)

        if iskonto_pct > 0:
            iskonto_tutar = round(ara_toplam * iskonto_pct / 100, 2)
            kdvsiz        = round(ara_toplam - iskonto_tutar, 2)
        else:
            iskonto_tutar = 0
            kdvsiz        = ara_toplam

        kdv          = round(kdvsiz * 0.20, 2)
        toplam_kdvli = round(kdvsiz + kdv, 2)

        # Özet satırları (her zaman bom_data'ya eklenir — 8 sütun)
        data_rows_end = len(bom_rows)  # header=0, data=1..N
        bom_data.append(["", "", "", "", "", "", L["sum_malzeme"], f"{malzeme_toplam:,.0f} TL"])
        if iscilik_m2 > 0:
            bom_data.append(["", "", "", "", "", "",
                             f"{L['sum_iscilik']} ({iscilik_m2:.0f} TL/m2):", f"{iscilik_toplam:,.0f} TL"])
        if iskonto_pct > 0:
            bom_data.append(["", "", "", "", "", "",
                             f"{L['sum_iskonto']} (-{iskonto_pct:.0f}%):", f"-{iskonto_tutar:,.0f} TL"])
        bom_data.append(["", "", "", "", "", "", L["sum_kdvsiz"], f"{kdvsiz:,.0f} TL"])
        bom_data.append(["", "", "", "", "", "", L["sum_kdv"],    f"{kdv:,.0f} TL"])
        bom_data.append(["", "", "", "", "", "", L["sum_genel"],  f"{toplam_kdvli:,.0f} TL"])

        # 8 sütun: Taş Adı | Boyut | Net Adet | Net m² | Sipariş | Sip m² | Birim | Toplam
        t_bom = Table(bom_data, colWidths=[3.5*cm, 1.8*cm, 1.8*cm, 1.8*cm, 2*cm, 1.8*cm, 2.5*cm, 2.8*cm])
        t_bom.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2C2C2C")),
            ("TEXTCOLOR",  (0, 0), (-1, 0), colors.white),
            ("FONTNAME",   (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTNAME",   (6, data_rows_end + 1), (6, -1), "Helvetica-Bold"),  # özet etiket col
            ("FONTNAME",   (7, -1), (7, -1), "Helvetica-Bold"),                 # genel toplam
            ("FONTSIZE",   (0, 0), (-1, -1), 8),
            # Yalnızca veri satırlarına alternatif arka plan
            ("ROWBACKGROUNDS", (0, 1), (-1, data_rows_end),
             [colors.white, colors.HexColor("#f9f9f9")]),
            ("GRID",       (0, 0), (-1, data_rows_end), 0.5, colors.grey),
            ("ALIGN",      (2, 0), (-1, -1), "RIGHT"),
            ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_bom)
        story.append(Spacer(1, 0.5*cm))

        # Ödeme bilgileri
        odeme_data = [
            [L["sec_odeme"], ""],
            [L["lbl_vade"],   odeme_vadesi],
            [L["lbl_yontem"], odeme_yontemi],
        ]
        if notlar:
            odeme_data.append([L["lbl_notlar"], notlar])

        t_odeme = Table(odeme_data, colWidths=[5*cm, 12*cm])
        t_odeme.setStyle(TableStyle([
            ("SPAN",       (0, 0), (1, 0)),
            ("BACKGROUND", (0, 0), (1, 0), colors.HexColor("#444444")),
            ("TEXTCOLOR",  (0, 0), (1, 0), colors.white),
            ("FONTNAME",   (0, 0), (1, 0), "Helvetica-Bold"),
            ("FONTNAME",   (0, 1), (0, -1), "Helvetica-Bold"),
            ("FONTSIZE",   (0, 0), (-1, -1), 9),
            ("GRID",       (0, 0), (-1, -1), 0.5, colors.grey),
            ("VALIGN",     (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t_odeme)
        story.append(Spacer(1, 0.5*cm))

        # Kurulum haritası (yeni sayfada)
        if grid_map:
            from reportlab.platypus import PageBreak
            story.append(PageBreak())
            story.append(Paragraph(L["sec_harita"], h2_style))
            story.append(Spacer(1, 0.3*cm))

            # PIL Image → temp PNG
            gm_buf = BytesIO()
            grid_map.save(gm_buf, format="PNG")
            gm_buf.seek(0)

            max_w = 17*cm
            orig_w, orig_h = grid_map.size
            ratio = orig_h / orig_w
            rl_img = RLImage(gm_buf, width=max_w, height=max_w * ratio)
            story.append(rl_img)

        doc.build(story)
        return buf.getvalue()

    except ImportError as e:
        st.error(f"reportlab kütüphanesi eksik: {e}")
        return b""


# ─── Sidebar ─────────────────────────────────────────────────────────────────
def sidebar():
    with st.sidebar:
        st.image(
            renk_kart("#1a1a1a", size=(200, 60)),
            use_container_width=True,
        )
        st.title("Taş Kaplama\nTasarım Sistemi")
        st.divider()

        st.subheader("İlerleme")
        for i, adim_adi in enumerate(ADIMLAR_LISTESI, start=1):
            mevcut = st.session_state.adim == i
            tamamlandi = st.session_state.adim > i
            if tamamlandi:
                st.markdown(f"~~{adim_adi}~~ ✅")
            elif mevcut:
                st.markdown(f"**→ {adim_adi}**")
            else:
                st.markdown(f"<span style='color:#999'>{adim_adi}</span>",
                            unsafe_allow_html=True)

        st.divider()

        # Proje özeti
        if st.session_state.musteri.get("ad"):
            st.caption("**Müşteri:**")
            st.write(st.session_state.musteri["ad"])
        if st.session_state.alan.get("m2"):
            st.caption("**Alan:**")
            st.write(f"{st.session_state.alan['m2']:.1f} m²")
        if st.session_state.slots:
            st.caption("**Seçilen taşlar:**")
            for s in sorted(st.session_state.slots, key=lambda x: x["slot"]):
                st.write(f"• {SLOT_EMOJIS[s['slot']]} {s['ad']}")
        if st.session_state.desen:
            st.caption("**Desen:**")
            st.write(DESENLER.get(st.session_state.desen, ""))

        st.divider()

        # Belge dili seçimi
        st.caption("**Belge Dili / Document Language**")
        lang_sec = st.radio(
            "lang_radio",
            ["🇹🇷 Türkçe", "🇬🇧 English"],
            index=0 if st.session_state.lang == "tr" else 1,
            horizontal=True,
            label_visibility="collapsed",
        )
        yeni_lang = "tr" if "Türkçe" in lang_sec else "en"
        if yeni_lang != st.session_state.lang:
            st.session_state.lang = yeni_lang
            st.rerun()

        # ── Son Projeler ──────────────────────────────────────────────────────
        st.divider()
        st.caption("**Son Projeler**")
        try:
            projeler = _get_project_db().list_projects(limit=8)
        except Exception:
            projeler = []

        if not projeler:
            st.caption("Henüz kayıtlı proje yok.")
        else:
            _DURUM_EMOJI = {
                "draft": "📝", "completed": "✅",
                "sent": "📤", "approved": "🎉",
            }
            current_pid = st.session_state.get("project_id")
            for p in projeler:
                emoji  = _DURUM_EMOJI.get(p["status"], "•")
                label  = p["musteri_ad"]
                proje  = p["proje_ad"]
                tarih  = p["updated_at"][:10] if p["updated_at"] else "—"
                is_current = p["id"] == current_pid

                col_info, col_btn = st.columns([3, 1])
                with col_info:
                    name_md = f"**{label}**" if is_current else label
                    st.markdown(f"{emoji} {name_md}")
                    st.caption(f"Adım {p['step']}/6 · {tarih}")
                with col_btn:
                    btn_label = "✓" if is_current else "Aç"
                    if st.button(btn_label, key=f"load_{p['id']}",
                                 disabled=is_current,
                                 use_container_width=True):
                        if _load_project(p["id"]):
                            st.rerun()

        st.caption("v1.0 — Milestone 1")


# ─── Ana router ───────────────────────────────────────────────────────────────
def main():
    init_session()
    sidebar()

    adim = st.session_state.adim

    if adim == 1:
        adim_proje_bilgi()
    elif adim == 2:
        adim_alan_tespiti()
    elif adim == 3:
        adim_tas_secimi()
    elif adim == 4:
        adim_desen_secimi()
    elif adim == 5:
        adim_render()
    elif adim == 6:
        adim_ciktilar()


if __name__ == "__main__":
    main()
