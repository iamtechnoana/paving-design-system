"""
AUTOMATED PAVING DESIGN SYSTEM — Ana Pipeline
===============================================
Pattern üretimi, BoM hesabı ve kurulum haritası için tek giriş noktası.
Tüm iş mantığı core/ paketinde; bu dosya orchestration katmanı.
"""

import cv2
import numpy as np
from pathlib import Path

from core.colors   import COLOR_MAP
from core.patterns import generate, PATTERN_FUNCS
from core.bom      import calculate_bom
from core.pattern_renderer import render_pattern_preview
from core.grid_renderer    import render_grid_map

# BoM raporu (matplotlib) — yalnızca bu dosyada kullanılıyor
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


# ─── Fotoğraftan pattern ─────────────────────────────────────────────────────

def pattern_from_image(image_path: str, rows: int, cols: int) -> np.ndarray:
    """
    Site fotoğrafının luminans değerlerini 3 paver sınıfına eşler.
    SD render çıktısından gerçek pattern grid'i çıkarmak için kullanılır.
    """
    img = cv2.imread(image_path)
    if img is None:
        raise FileNotFoundError(f"Görsel bulunamadı: {image_path}")
    img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    img = cv2.resize(img, (cols, rows), interpolation=cv2.INTER_AREA)

    noise      = np.random.normal(0, 12, img.shape)
    brightness = np.clip(img.astype(float) + noise, 0, 255)

    grid = np.zeros((rows, cols), dtype=np.uint8)
    grid[brightness < 85]                               = 0
    grid[(brightness >= 85) & (brightness < 170)]      = 1
    grid[brightness >= 170]                             = 2
    return grid


# ─── BoM raporu (görsel) ─────────────────────────────────────────────────────

def render_bom_report(bom: dict, grid_rows: int, grid_cols: int, output_path: str) -> str:
    """
    BoM sözlüğünden (calculate_bom çıktısı) pasta grafik + tablo PNG üretir.
    """
    rows_data  = bom["rows"]
    total_adet = bom["total_adet"]
    total_m2   = bom["total_m2"]
    pw         = bom["paver_w_cm"]
    ph         = bom["paver_h_cm"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.5), facecolor="white")

    # Pasta grafik
    pie_colors = [r["hex"] for r in rows_data]
    pie_labels = [f"{r['name']}\n{r['adet']} adet\n{r['m2']} m²" for r in rows_data]
    pie_values = [r["adet"] for r in rows_data]

    wedges, texts, pcts = ax1.pie(
        pie_values, labels=pie_labels, colors=pie_colors,
        autopct="%1.1f%%", startangle=90, textprops={"fontsize": 9},
    )
    for i, (w, p) in enumerate(zip(wedges, pcts)):
        p.set_color("white" if i == 0 else "black")
        p.set_fontweight("bold")
    ax1.set_title("Renk Dağılımı", fontweight="bold", fontsize=12, pad=14)

    # Tablo
    ax2.axis("off")
    headers    = ["Renk / Taş", "Adet", "Alan (m²)", "%"]
    table_rows = [
        [r["name"], r["adet"], f"{r['m2']:.2f}", f"{r['adet']/total_adet*100:.1f}%"]
        for r in rows_data
    ] + [["TOPLAM", total_adet, f"{total_m2:.2f}", "100%"]]

    tbl = ax2.table(cellText=table_rows, colLabels=headers, loc="center", cellLoc="center")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(11)
    tbl.scale(1.3, 2.2)

    for j in range(4):
        tbl[0, j].set_facecolor("#2c2c2c")
        tbl[0, j].set_text_props(color="white", fontweight="bold")
    for i, row in enumerate(rows_data):
        tbl[i + 1, 0].set_facecolor(row["hex"])
        from core.colors import luminans
        tc = "white" if luminans(row["hex"]) < 0.5 else "black"
        tbl[i + 1, 0].set_text_props(color=tc, fontweight="bold")

    area_str = (f"Alan: {grid_cols * pw / 100:.1f}m × "
                f"{grid_rows * ph / 100:.1f}m = {total_m2:.1f} m²")
    ax2.set_title(f"Malzeme Listesi\n{area_str}", fontweight="bold", fontsize=12, pad=14)
    fig.suptitle("KAPLAMA TASARIM SİSTEMİ — BoM Raporu",
                 fontsize=14, fontweight="bold", y=1.02)

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches="tight", facecolor="white", edgecolor="none")
    plt.close()
    return output_path


# ─── Master pipeline ─────────────────────────────────────────────────────────

def run_pipeline(
    image_path:  str   = None,
    style:       str   = "disintegration",
    grid_rows:   int   = 30,
    grid_cols:   int   = 40,
    paver_w_cm:  float = 20,
    paver_h_cm:  float = 20,
    output_dir:  str   = "output",
    color_map:   dict  = None,
) -> dict:
    """
    Tek çağrıyla: pattern → BoM → önizleme → kurulum haritası.
    color_map belirtilmezse varsayılan 3-renk (siyah/gri/beyaz) kullanılır.
    """
    if color_map is None:
        color_map = COLOR_MAP

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    print(f"\n{'='*52}")
    print(f"  KAPLAMA TASARIM SİSTEMİ — [{style.upper()}]")
    print(f"{'='*52}")
    print(f"  Grid   : {grid_cols} × {grid_rows} taş")
    print(f"  Taş    : {paver_w_cm} × {paver_h_cm} cm")
    area_w = grid_cols * paver_w_cm / 100
    area_h = grid_rows * paver_h_cm / 100
    print(f"  Alan   : {area_w:.1f}m × {area_h:.1f}m = {area_w*area_h:.1f} m²")

    # 1. Pattern
    print("\n  [1/4] Desen üretiliyor…")
    if image_path:
        grid = pattern_from_image(image_path, grid_rows, grid_cols)
        print(f"        → fotoğraftan: {image_path}")
    else:
        grid = generate(style, grid_rows, grid_cols)
        print(f"        → algoritmik: {style}")

    # 2. Önizleme
    print("  [2/4] Desen önizlemesi render ediliyor…")
    p_prev = f"{output_dir}/pattern_preview.png"
    render_pattern_preview(grid, color_map=color_map, output_path=p_prev)

    # 3. BoM
    print("  [3/4] Malzeme listesi hesaplanıyor…")
    bom = calculate_bom(grid, paver_w_cm, paver_h_cm, color_map=color_map)

    print(f"\n  MALZEME LİSTESİ")
    print(f"  {'-'*40}")
    for row in bom["rows"]:
        print(f"  {row['name']:<20}  {row['adet']:5d} adet   {row['m2']:6.2f} m²")
    print(f"  {'-'*40}")
    print(f"  {'TOPLAM':<20}  {bom['total_adet']:5d} adet   {bom['total_m2']:6.2f} m²\n")

    p_bom = f"{output_dir}/bom_report.png"
    render_bom_report(bom, grid_rows, grid_cols, p_bom)

    # 4. Kurulum haritası
    print("  [4/4] Kurulum haritası üretiliyor…")
    p_grid = f"{output_dir}/grid_map.png"
    render_grid_map(grid, paver_w_cm, paver_h_cm, color_map=color_map, output_path=p_grid)

    print(f"\n  TAMAMLANDI → {output_dir}/")

    return {
        "grid":    grid,
        "bom":     bom,
        "outputs": {"pattern": p_prev, "bom": p_bom, "grid_map": p_grid},
    }


# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from core.patterns import PATTERN_FUNCS

    for style in PATTERN_FUNCS:
        run_pipeline(
            style      = style,
            grid_rows  = 25,
            grid_cols  = 35,
            paver_w_cm = 20,
            paver_h_cm = 20,
            output_dir = f"output/{style}",
        )

    print("\n  TÜM DESENLER TAMAMLANDI")
