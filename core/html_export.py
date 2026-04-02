"""
core/html_export.py — Mobil-uyumlu kurulum haritası HTML çıktısı
=================================================================
Büyük gridleri bölgelere (A1, B2...) böler.
Çıktı: standalone HTML — tarayıcıda açılır, mobilde pinch-zoom,
        yazıcıda her bölge ayrı sayfa.

Kullanım:
    html_str = render_grid_html(grid, color_map, mask, ...)
    with open("harita.html", "w", encoding="utf-8") as f:
        f.write(html_str)
"""

import math
import html as _html

import numpy as np
from .colors import COLOR_MAP as _DEFAULT_COLOR_MAP, luminans

_ZONE_ALPHA = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# Otomatik bölgelendirme eşiği
AUTO_ZONE_THRESHOLD = 600   # hücre sayısı
DEFAULT_ZONE_ROWS   = 20    # bölge başına satır
DEFAULT_ZONE_COLS   = 25    # bölge başına sütun


def zone_name(zr: int, zc: int) -> str:
    """Bölge adı: A1, B3, AA1 gibi. 26'yı aşarsa çift harf."""
    if zr < 26:
        letter = _ZONE_ALPHA[zr]
    else:
        letter = _ZONE_ALPHA[zr // 26 - 1] + _ZONE_ALPHA[zr % 26]
    return f"{letter}{zc + 1}"


def _text_color(hex_bg: str) -> str:
    """Arka plan parlaklığına göre siyah veya beyaz metin."""
    return "#ffffff" if luminans(hex_bg) < 0.5 else "#1a1a1a"


def render_grid_html(
    grid: np.ndarray,
    color_map: dict = None,
    mask: np.ndarray = None,
    zone_rows: int = DEFAULT_ZONE_ROWS,
    zone_cols: int = DEFAULT_ZONE_COLS,
    paver_w_cm: float = 20,
    paver_h_cm: float = 20,
    cell_px: int = 32,
    title: str = "KAPLAMA KURULUM HARİTASI",
    labels: dict = None,
    lang: str = "tr",
) -> str:
    """
    Grid'i mobil-uyumlu, zone'lu HTML sayfasına dönüştürür.

    Args:
        grid:       np.ndarray (rows × cols, 0/1/2)
        color_map:  {0: {"hex": ..., "name"/"ad": ...}, ...}
        mask:       bool ndarray — False hücreler boş gösterilir
        zone_rows:  bölge başına satır sayısı
        zone_cols:  bölge başına sütun sayısı
        paver_w_cm: taş eni (cm) — bilgi amaçlı
        paver_h_cm: taş boyu (cm) — bilgi amaçlı
        cell_px:    CSS piksel cinsinden hücre boyutu
        title:      sayfa başlığı
        labels:     {0: "K", 1: "O", 2: "A"} — hücre içi etiket

    Döndürür: str (tam standalone HTML)
    """
    from .i18n import get as _i18n
    _L = _i18n(lang)

    if color_map is None:
        color_map = _DEFAULT_COLOR_MAP
    if labels is None:
        labels = {0: _L["cell_0"], 1: _L["cell_1"], 2: _L["cell_2"]}

    rows, cols = grid.shape
    n_zr = math.ceil(rows / zone_rows)
    n_zc = math.ceil(cols / zone_cols)
    total_zones = n_zr * n_zc

    # Renk meta hazırlığı
    color_meta: dict[int, dict] = {}
    for k, info in color_map.items():
        hex_bg = info.get("hex", "#888888")
        color_meta[k] = {
            "hex":   hex_bg,
            "fg":    _text_color(hex_bg),
            "label": labels.get(k, str(k)),
            "name":  info.get("ad", info.get("name", f"Sınıf {k}")),
        }

    # ── CSS ──────────────────────────────────────────────────────────────────
    cs = cell_px
    css = f"""
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: system-ui, sans-serif; background: #f5f5f5; color: #222; }}
    h1   {{ font-size: 1.1rem; padding: 12px 16px 4px; }}
    .meta {{ font-size: 0.8rem; color: #666; padding: 0 16px 10px; }}
    nav  {{ padding: 8px 16px; display: flex; flex-wrap: wrap; gap: 6px; background: #fff;
            border-bottom: 1px solid #ddd; position: sticky; top: 0; z-index: 10; }}
    nav a {{ font-size: 0.78rem; padding: 4px 10px; background: #2c2c2c; color: #fff;
             border-radius: 4px; text-decoration: none; white-space: nowrap; }}
    nav a:hover {{ background: #555; }}
    .zone {{ margin: 20px 12px; background: #fff; border-radius: 8px;
             box-shadow: 0 1px 6px rgba(0,0,0,.12); overflow: hidden; }}
    .zone-header {{ background: #2c2c2c; color: #fff; padding: 10px 14px;
                    display: flex; align-items: baseline; gap: 12px; }}
    .zone-id {{ font-size: 1.6rem; font-weight: 900; letter-spacing: 1px; }}
    .zone-desc {{ font-size: 0.82rem; opacity: 0.75; }}
    .grid-wrap {{ overflow-x: auto; -webkit-overflow-scrolling: touch; padding: 10px 8px; }}
    table.gtbl {{ border-collapse: collapse; }}
    table.gtbl td {{
        width: {cs}px; height: {cs}px; min-width: {cs}px;
        text-align: center; vertical-align: middle;
        font-size: {max(8, cs // 3 - 1)}px; font-weight: 700;
        border: 1px solid rgba(0,0,0,0.12);
        line-height: 1;
    }}
    table.gtbl .excl {{ background: #e0e0e0 !important; color: #bbb !important; }}
    .row-num {{ font-size: 0.65rem; color: #999; text-align: right;
                padding-right: 4px; min-width: 28px; vertical-align: middle; }}
    .col-num {{ font-size: 0.65rem; color: #999; text-align: center;
                height: 20px; vertical-align: bottom; padding-bottom: 2px; }}
    legend {{ display: flex; flex-wrap: wrap; gap: 10px;
              padding: 10px 14px; border-top: 1px solid #eee; }}
    .lgd-item {{ display: flex; align-items: center; gap: 6px; font-size: 0.82rem; }}
    .lgd-swatch {{ width: 20px; height: 20px; border: 1px solid rgba(0,0,0,.2); border-radius: 3px; flex-shrink: 0; }}
    @media print {{
        nav, .meta {{ display: none; }}
        .zone {{ page-break-after: always; box-shadow: none;
                 border: 1px solid #ccc; margin: 0; border-radius: 0; }}
        body {{ background: white; }}
    }}
    """

    # ── İçindekiler (nav) ─────────────────────────────────────────────────────
    nav_links = ""
    for zr in range(n_zr):
        for zc in range(n_zc):
            zid = zone_name(zr, zc)
            nav_links += f'<a href="#{zid}">{zid}</a>\n'

    # ── Legend ────────────────────────────────────────────────────────────────
    legend_html = ""
    for k in sorted(color_meta.keys()):
        m = color_meta[k]
        legend_html += (
            f'<div class="lgd-item">'
            f'<div class="lgd-swatch" style="background:{m["hex"]}"></div>'
            f'<span><b>{m["label"]}</b> = {_html.escape(m["name"])}</span>'
            f'</div>\n'
        )

    # ── Bölge tabloları ───────────────────────────────────────────────────────
    zones_html = ""
    for zr in range(n_zr):
        r0 = zr * zone_rows
        r1 = min(r0 + zone_rows, rows)
        for zc in range(n_zc):
            c0 = zc * zone_cols
            c1 = min(c0 + zone_cols, cols)
            zid = zone_name(zr, zc)
            z_rows = r1 - r0
            z_cols = c1 - c0

            # Tablo satırları
            table_rows = ""

            # Sütun numaraları (başlık satırı)
            col_num_cells = '<td class="row-num"></td>'  # boş köşe
            for gc in range(c0, c1):
                disp = gc + 1
                col_num_cells += (
                    f'<td class="col-num">'
                    f'{"<b>" if (disp % 5 == 0 or disp == 1) else ""}'
                    f'{disp if (disp % 5 == 0 or disp == 1) else ""}'
                    f'{"</b>" if (disp % 5 == 0 or disp == 1) else ""}'
                    f'</td>'
                )
            table_rows += f"<tr>{col_num_cells}</tr>\n"

            for gr in range(r0, r1):
                disp_row = gr + 1
                row_label = (
                    f'<b>{disp_row}</b>'
                    if (disp_row % 5 == 0 or disp_row == 1)
                    else ""
                )
                row_html = f'<tr><td class="row-num">{row_label}</td>'
                for gc in range(c0, c1):
                    excluded = (mask is not None and not mask[gr, gc])
                    if excluded:
                        row_html += f'<td class="excl">·</td>'
                    else:
                        k = int(grid[gr, gc])
                        m = color_meta.get(k, {"hex": "#888", "fg": "#fff", "label": "?"})
                        row_html += (
                            f'<td style="background:{m["hex"]};color:{m["fg"]}">'
                            f'{m["label"]}</td>'
                        )
                row_html += "</tr>\n"
                table_rows += row_html

            zones_html += f"""
<div class="zone" id="{zid}">
  <div class="zone-header">
    <span class="zone-id">{_L["zone_prefix"]} {zid}</span>
    <span class="zone-desc">
      {_L["row_label"]} {r0+1}–{r1}  ·  {_L["col_label"]} {c0+1}–{c1}  ·
      {z_rows}×{z_cols} {_L["cells_label"]}  ·
      {z_rows * paver_h_cm / 100:.1f}m × {z_cols * paver_w_cm / 100:.1f}m
    </span>
  </div>
  <div class="grid-wrap">
    <table class="gtbl">{table_rows}</table>
  </div>
  <div class="legend">{legend_html}</div>
</div>
"""

    # ── Tam HTML ─────────────────────────────────────────────────────────────
    excl_count = int((~mask).sum()) if mask is not None else 0
    excl_note  = f" · {excl_count:,} hücre hariç tutuldu" if excl_count else ""

    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=10">
  <title>{_html.escape(title)}</title>
  <style>{css}</style>
</head>
<body>
  <h1>{_html.escape(title)}</h1>
  <p class="meta">
    {rows}×{cols} hücre · Taş: {paver_w_cm}×{paver_h_cm} cm ·
    Alan: {rows*paver_h_cm/100:.1f}m × {cols*paver_w_cm/100:.1f}m ·
    {total_zones} bölge{excl_note}
  </p>
  <nav>{nav_links}</nav>
  {zones_html}
</body>
</html>
"""
