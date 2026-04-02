"""
core/grid_renderer.py — IKEA tarzı kurulum haritası
=====================================================
Taş başına bir hücre, etiketli, baskıya hazır.
"""

from PIL import Image, ImageDraw

from .colors import COLOR_MAP as _DEFAULT_COLOR_MAP, hex_to_rgb, luminans


# Etiket harfleri: K=Koyu, O=Orta, A=Açık (Türkçe)
_DEFAULT_LABELS = {0: "K", 1: "O", 2: "A"}


def render_grid_map(
    grid,
    paver_w_cm: float,
    paver_h_cm: float,
    color_map: dict = None,
    title: str = "KAPLAMA KURULUM HARİTASI",
    output_path: str = None,
    cell_px: int = None,
    mask=None,
    labels: dict = None,
) -> Image.Image:
    """
    IKEA tarzı kurulum haritası üretir.

    Args:
        grid:        Pattern grid (rows × cols, değerler 0/1/2)
        paver_w_cm:  Taş eni cm
        paver_h_cm:  Taş boyu cm
        color_map:   {0: {"name", "hex", "rgb"}, ...} — varsayılan COLOR_MAP
        title:       Harita başlığı
        output_path: Belirtilirse PNG olarak kaydeder (150 DPI)
        cell_px:     None → grid boyutuna göre otomatik (10–22px arası)
        mask:        bool ndarray (rows × cols). False hücreler boş (gri taralı) gösterilir.

    Döndürür: PIL Image
    """
    import numpy as np

    if color_map is None:
        color_map = _DEFAULT_COLOR_MAP

    rows, cols = grid.shape

    # Otomatik hücre boyutu
    if cell_px is None:
        cell_px = max(10, min(22, 600 // max(rows, cols)))

    # Renk ve etiket hazırlığı
    effective_labels = labels if labels is not None else _DEFAULT_LABELS
    sinif_rgb    = {}
    sinif_etiket = {}
    for k, info in color_map.items():
        sinif_rgb[k]    = info["rgb"] if "rgb" in info else hex_to_rgb(info["hex"])
        sinif_etiket[k] = effective_labels.get(k, str(k))

    margin_top   = 75
    margin_left  = 55
    margin_bot   = 90
    margin_right = 35

    img_w = margin_left + cols * cell_px + margin_right
    img_h = margin_top  + rows * cell_px + margin_bot

    img  = Image.new("RGB", (img_w, img_h), "white")
    draw = ImageDraw.Draw(img)

    # ── Hücreler ──────────────────────────────────────────────────────────────
    for r in range(rows):
        for c in range(cols):
            x1  = margin_left + c * cell_px
            y1  = margin_top  + r * cell_px
            x2, y2 = x1 + cell_px - 1, y1 + cell_px - 1

            if mask is not None and not mask[r, c]:
                # Hariç tutulan hücre — gri outline, taralı arka plan
                draw.rectangle([x1, y1, x2, y2], fill=(235, 235, 235), outline=(180, 180, 180), width=1)
                if cell_px >= 10:
                    draw.line([(x1, y1), (x2, y2)], fill=(190, 190, 190), width=1)
                continue

            k   = int(grid[r, c])
            rgb = sinif_rgb.get(k, (200, 200, 200))
            draw.rectangle([x1, y1, x2, y2], fill=rgb, outline=(200, 200, 200), width=1)

            # Etiket harfi — yalnızca hücre yeterince büyükse
            if cell_px >= 12:
                hex_kod = color_map[k].get("hex", "#888888") if k in color_map else "#888888"
                lum = luminans(hex_kod)
                tc  = (255, 255, 255) if lum < 0.5 else (30, 30, 30)
                lbl = sinif_etiket.get(k, "?")
                draw.text(
                    (x1 + cell_px // 2 - 3, y1 + cell_px // 2 - 5),
                    lbl, fill=tc,
                )

    # ── Sütun numaraları (her 5'te bir + 1. sütun) ───────────────────────────
    for c in range(cols):
        if c == 0 or (c + 1) % 5 == 0:
            x = margin_left + c * cell_px + cell_px // 2
            draw.text((x - 4, margin_top - 20), str(c + 1), fill=(100, 100, 100))

    # ── Satır numaraları (her 5'te bir + 1. satır) ───────────────────────────
    for r in range(rows):
        if r == 0 or (r + 1) % 5 == 0:
            y = margin_top + r * cell_px + cell_px // 2 - 6
            draw.text((5, y), str(r + 1), fill=(100, 100, 100))

    # ── Başlık ────────────────────────────────────────────────────────────────
    draw.text((img_w // 2 - 150, 10), title, fill=(20, 20, 20))
    draw.text(
        (img_w // 2 - 130, 32),
        f"Grid: {cols} × {rows}  |  Taş: {paver_w_cm}×{paver_h_cm} cm  |  1 hücre = 1 taş",
        fill=(80, 80, 80),
    )

    # ── Legend ────────────────────────────────────────────────────────────────
    legend_y = margin_top + rows * cell_px + 14
    lx = margin_left
    for k in sorted(color_map.keys()):
        info = color_map[k]
        name = info.get("ad", info.get("name", f"Sınıf {k}"))
        rgb  = sinif_rgb.get(k, (200, 200, 200))
        draw.rectangle([lx, legend_y, lx + 18, legend_y + 18], fill=rgb, outline=(120, 120, 120))
        lbl_text = f"{sinif_etiket.get(k, '?')} = {name}"
        draw.text((lx + 22, legend_y + 2), lbl_text, fill=(40, 40, 40))
        lx += max(155, len(lbl_text) * 7 + 30)

    if output_path:
        img.save(output_path, dpi=(150, 150))

    return img


# ─── Zone-bazlı render ────────────────────────────────────────────────────────

def render_grid_map_zones(
    grid,
    paver_w_cm: float,
    paver_h_cm: float,
    color_map: dict = None,
    mask=None,
    zone_rows: int = 20,
    zone_cols: int = 25,
    cell_px: int = 32,
    labels: dict = None,
    zone_prefix: str = "BÖLGE",
) -> dict:
    """
    Büyük gridleri bölgelere böler. Her bölge ayrı bir PIL Image döndürür.

    Args:
        zone_rows: bölge başına satır (default 20)
        zone_cols: bölge başına sütun (default 25)
        cell_px:   bölge görsellerinde hücre piksel boyutu (daha büyük = daha okunaklı)

    Döndürür: {"A1": PIL.Image, "A2": PIL.Image, ...}
              Tek bölge durumunda {"A1": <full_grid_image>}
    """
    import math
    from .html_export import zone_name as _zname

    if color_map is None:
        color_map = _DEFAULT_COLOR_MAP

    rows, cols = grid.shape
    n_zr = math.ceil(rows / zone_rows)
    n_zc = math.ceil(cols / zone_cols)

    zones = {}
    for zr in range(n_zr):
        r0 = zr * zone_rows
        r1 = min(r0 + zone_rows, rows)
        for zc in range(n_zc):
            c0 = zc * zone_cols
            c1 = min(c0 + zone_cols, cols)
            zid = _zname(zr, zc)

            sub_grid = grid[r0:r1, c0:c1]
            sub_mask = mask[r0:r1, c0:c1] if mask is not None else None

            # Bölge başlığına göre ofset numaraları göster
            zone_img = render_grid_map(
                sub_grid, paver_w_cm, paver_h_cm,
                color_map=color_map,
                mask=sub_mask,
                cell_px=cell_px,
                labels=labels,
                title=f"{zone_prefix} {zid}  —  {r0+1}–{r1}  ·  {c0+1}–{c1}",
            )
            zones[zid] = zone_img

    return zones
