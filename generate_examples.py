"""
Demo Example Generator
=======================
5 farklı senaryo için tam pipeline:
  Sentetik site fotoğrafı → SD+ControlNet render → BoM → Kurulum haritası → SUMMARY
"""

import cv2
import numpy as np
from PIL import Image, ImageDraw
from pathlib import Path
import torch

from core.colors           import COLOR_MAP
from core.patterns         import generate as generate_pattern
from core.bom              import calculate_bom
from core.pattern_renderer import render_pattern_preview
from core.grid_renderer    import render_grid_map

import matplotlib
matplotlib.use("Agg")


# ─── Proje senaryoları ────────────────────────────────────────────────────────

PROJECTS = [
    {
        "id": 1, "name": "Terrace Entrance",
        "desc": "8m × 6m terrace entrance — disintegration from center",
        "w_m": 8.0, "h_m": 6.0, "pw_cm": 20, "ph_cm": 20,
        "style": "disintegration", "scene": "terrace",
    },
    {
        "id": 2, "name": "Garden Pathway",
        "desc": "4m × 12m garden pathway — diagonal gradient",
        "w_m": 4.0, "h_m": 12.0, "pw_cm": 20, "ph_cm": 40,
        "style": "gradient", "scene": "pathway",
    },
    {
        "id": 3, "name": "Plaza Center",
        "desc": "10m × 10m public plaza — circular halftone",
        "w_m": 10.0, "h_m": 10.0, "pw_cm": 30, "ph_cm": 30,
        "style": "halftone", "scene": "plaza",
    },
    {
        "id": 4, "name": "Garden Corner",
        "desc": "6m × 5m garden corner — pixel art pattern",
        "w_m": 6.0, "h_m": 5.0, "pw_cm": 20, "ph_cm": 20,
        "style": "pixel_art", "scene": "garden",
    },
    {
        "id": 5, "name": "Entry Foyer",
        "desc": "5m × 8m interior foyer — dense disintegration",
        "w_m": 5.0, "h_m": 8.0, "pw_cm": 10, "ph_cm": 10,
        "style": "disintegration_dense", "scene": "foyer",
    },
]


# ─── Sentetik site fotoğrafı ──────────────────────────────────────────────────

def create_site_photo(scene: str, w: int = 512, h: int = 512) -> np.ndarray:
    rng = np.random.default_rng(
        {"terrace": 1, "pathway": 2, "plaza": 3, "garden": 4, "foyer": 5}.get(scene, 0)
    )
    base_colors = {
        "terrace": (155, 148, 138),
        "pathway": (140, 135, 125),
        "plaza":   (170, 162, 150),
        "garden":  (148, 145, 130),
        "foyer":   (185, 178, 168),
    }
    bc  = base_colors.get(scene, (155, 148, 138))
    img = np.ones((h, w, 3), dtype=np.uint8)
    img[:] = bc

    noise = rng.integers(-30, 30, (h, w, 3)).astype(np.int16)
    img   = np.clip(img.astype(np.int16) + noise, 80, 230).astype(np.uint8)

    paver_px = {"terrace": 40, "pathway": 50, "plaza": 45, "garden": 38, "foyer": 25}.get(scene, 40)
    for i in range(0, h, paver_px):
        cv2.line(img, (0, i), (w, i), tuple(max(0, c - 50) for c in bc), 2)
    for j in range(0, w, paver_px):
        cv2.line(img, (j, 0), (j, h), tuple(max(0, c - 50) for c in bc), 2)

    if scene == "terrace":
        pts1 = np.float32([[0, 0], [w, 0], [0, h], [w, h]])
        pts2 = np.float32([[30, 0], [w-30, 0], [0, h], [w, h]])
        img  = cv2.warpPerspective(img, cv2.getPerspectiveTransform(pts1, pts2), (w, h))
    elif scene == "pathway":
        pts1 = np.float32([[0, 0], [w, 0], [0, h], [w, h]])
        pts2 = np.float32([[w//3, 0], [2*w//3, 0], [0, h], [w, h]])
        img  = cv2.warpPerspective(img, cv2.getPerspectiveTransform(pts1, pts2), (w, h))
    elif scene == "plaza":
        overlay = img.copy()
        cv2.ellipse(overlay, (w//2, h//2), (w//2, h//2), 0, 0, 360, (0, 0, 0), -1)
        img = cv2.addWeighted(img, 0.85, overlay, 0.15, 0)
    elif scene == "foyer":
        img = np.clip(img.astype(np.int16) + 20, 0, 255).astype(np.uint8)

    return img


# ─── SD+ControlNet render ─────────────────────────────────────────────────────

_pipe             = None
_depth_estimator  = None


def get_models():
    global _pipe, _depth_estimator
    if _pipe is None:
        from diffusers import (StableDiffusionControlNetPipeline,
                               ControlNetModel, UniPCMultistepScheduler)
        from controlnet_aux import MidasDetector

        print("    Modeller yükleniyor (ilk çalıştırmada ~2-3GB indirilir)…")
        controlnet = ControlNetModel.from_pretrained(
            "lllyasviel/sd-controlnet-depth", torch_dtype=torch.float16)
        pipe = StableDiffusionControlNetPipeline.from_pretrained(
            "runwayml/stable-diffusion-v1-5",
            controlnet=controlnet, torch_dtype=torch.float16, safety_checker=None,
        )
        pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config)
        pipe.enable_model_cpu_offload()
        _pipe            = pipe
        _depth_estimator = MidasDetector.from_pretrained("lllyasviel/Annotators")
        print("    Modeller hazır.")
    return _pipe, _depth_estimator


def sd_render(site_np: np.ndarray, grid: np.ndarray, style: str,
              out_path: str, seed: int = 42) -> str:
    """SD+ControlNet render. site_np: BGR numpy array."""
    from PIL import Image as PILImage

    pipe, depth_est = get_models()

    site_pil = PILImage.fromarray(cv2.cvtColor(site_np, cv2.COLOR_BGR2RGB)).resize((512, 512))
    depth    = depth_est(site_pil).resize((512, 512))

    # Pattern conditioning overlay — core/colors.COLOR_MAP kullanılıyor
    rows, cols = grid.shape
    canvas     = np.zeros((512, 512, 3), dtype=np.uint8)
    ch, cw     = 512 // rows, 512 // cols
    for r in range(rows):
        for c in range(cols):
            canvas[r*ch:(r+1)*ch, c*cw:(c+1)*cw] = COLOR_MAP[int(grid[r, c])]["rgb"]

    pattern_pil = PILImage.fromarray(canvas)
    site_arr    = np.array(site_pil).astype(float)
    pat_arr     = np.array(pattern_pil).astype(float)
    cond_pil    = PILImage.fromarray(
        np.clip(0.25 * site_arr + 0.75 * pat_arr, 0, 255).astype(np.uint8)
    )

    prompt = (
        f"architectural outdoor paving, {style.replace('_', ' ')} stone pattern, "
        "black grey white concrete pavers, photorealistic, high resolution, "
        "top perspective, professional architectural photography"
    )
    neg = "blurry, low quality, people, cars, vegetation, watermark, text, distorted"

    gen    = torch.Generator(device="cuda").manual_seed(seed)
    result = pipe(
        prompt=prompt, negative_prompt=neg,
        image=cond_pil, control_image=depth,
        num_inference_steps=28, guidance_scale=7.5,
        controlnet_conditioning_scale=0.85,
        generator=gen,
    )
    result.images[0].save(out_path)
    return out_path


# ─── Özet kart ───────────────────────────────────────────────────────────────

def create_summary_card(project: dict, render_path: str, preview_path: str,
                         bom_path: str, grid_path: str, out_path: str):
    W, H = 1400, 900
    card = Image.new("RGB", (W, H), (245, 245, 245))
    draw = ImageDraw.Draw(card)

    draw.rectangle([0, 0, W, 60], fill=(30, 30, 30))
    draw.text((20, 12), f"PROJECT {project['id']}: {project['name'].upper()}", fill="white")
    draw.text((20, 35), project["desc"], fill=(180, 180, 180))

    def paste(path, box, size):
        try:
            im = Image.open(path).convert("RGB").resize(size, Image.LANCZOS)
            card.paste(im, box)
        except Exception:
            draw.rectangle([box[0], box[1], box[0]+size[0], box[1]+size[1]], fill=(200, 200, 200))
            draw.text((box[0]+10, box[1]+10), f"[{Path(path).name}]", fill=(80, 80, 80))

    paste(render_path,  (20,  80),  (440, 380))
    paste(preview_path, (480, 80),  (440, 380))
    paste(bom_path,     (20,  480), (860, 400))
    paste(grid_path,    (940, 80),  (440, 800))

    for txt, x, y in [
        ("SD+ControlNet Render", 20, 468),
        ("Algorithmic Pattern",  480, 468),
        ("Bill of Materials",    20, 888),
        ("Installation Grid Map", 940, 888),
    ]:
        draw.rectangle([x, y-18, x+len(txt)*7+10, y+2], fill=(50, 50, 50))
        draw.text((x+4, y-16), txt, fill="white")

    card.save(out_path, quality=95)
    print(f"    Summary: {out_path}")


# ─── BoM raporu (matplotlib) ─────────────────────────────────────────────────

def render_bom_report(bom: dict, project: dict, out_path: str):
    import matplotlib.pyplot as plt

    rows_data  = bom["rows"]
    total_adet = bom["total_adet"]
    total_m2   = bom["total_m2"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6), facecolor="white")

    pie_colors = [r["hex"] for r in rows_data]
    pie_values = [r["adet"] for r in rows_data]
    pie_labels = [f"{r['name']}\n{r['adet']} pcs\n{r['m2']} m²" for r in rows_data]

    wedges, texts, pcts = ax1.pie(
        pie_values, labels=pie_labels, colors=pie_colors,
        autopct="%1.1f%%", startangle=90, textprops={"fontsize": 9},
    )
    for i, (w, p) in enumerate(zip(wedges, pcts)):
        p.set_color("white" if i == 0 else "black")
        p.set_fontweight("bold")
    ax1.set_title("Color Distribution", fontweight="bold", fontsize=12, pad=12)

    ax2.axis("off")
    table_rows = [
        [r["name"], r["adet"], f"{r['m2']:.2f}", f"{r['adet']/total_adet*100:.1f}%"]
        for r in rows_data
    ] + [["TOTAL", total_adet, f"{total_m2:.2f}", "100%"]]

    tbl = ax2.table(
        cellText=table_rows,
        colLabels=["Color", "Pieces", "Area (m²)", "Share"],
        loc="center", cellLoc="center",
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(11)
    tbl.scale(1.3, 2.2)
    for j in range(4):
        tbl[0, j].set_facecolor("#2c2c2c")
        tbl[0, j].set_text_props(color="white", fontweight="bold")
    for i, row in enumerate(rows_data):
        tbl[i+1, 0].set_facecolor(row["hex"])
        from core.colors import luminans
        tc = "white" if luminans(row["hex"]) < 0.5 else "black"
        tbl[i+1, 0].set_text_props(color=tc, fontweight="bold")

    ax2.set_title(
        f"Bill of Materials\n"
        f"Area: {project['w_m']}m × {project['h_m']}m = {project['w_m']*project['h_m']:.0f} m²  "
        f"|  Paver: {project['pw_cm']}×{project['ph_cm']}cm",
        fontweight="bold", fontsize=11, pad=12,
    )
    fig.suptitle(
        f"Project {project['id']}: {project['name']} — BoM Report",
        fontsize=13, fontweight="bold", y=1.01,
    )
    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close()


# ─── Ana pipeline ─────────────────────────────────────────────────────────────

def run_project(project: dict, base_dir: str = "output/examples"):
    pid    = project["id"]
    name   = project["name"].replace(" ", "_").lower()
    style  = project["style"]
    pw, ph = project["pw_cm"], project["ph_cm"]
    w_m, h_m = project["w_m"], project["h_m"]

    out  = Path(f"{base_dir}/project_{pid:02d}_{name}")
    out.mkdir(parents=True, exist_ok=True)

    cols = int(w_m * 100 / pw)
    rows = int(h_m * 100 / ph)

    print(f"\n  {'='*54}")
    print(f"  PROJECT {pid}: {project['name']}")
    print(f"  {project['desc']}")
    print(f"  Grid: {cols} × {rows} = {cols*rows:,} taş")
    print(f"  {'='*54}")

    # 1. Sentetik site fotoğrafı
    print("  [1/5] Site fotoğrafı üretiliyor…")
    site_np   = create_site_photo(project["scene"])
    site_path = str(out / "site_photo.jpg")
    cv2.imwrite(site_path, site_np)

    # 2. SD+ControlNet render
    print("  [2/5] SD+ControlNet render…")
    render_path = str(out / "sd_render.png")
    algo_grid   = generate_pattern(style, rows, cols, seed=pid * 7)
    sd_render(site_np, algo_grid, style, render_path, seed=pid * 7)

    # 3. Pattern grid → SD render çıktısından luminans ile
    print("  [3/5] Pattern grid çıkarılıyor…")
    from paving_pipeline import pattern_from_image
    grid = pattern_from_image(render_path, rows, cols)

    # 4. Önizleme
    preview_path = str(out / "pattern_preview.png")
    render_pattern_preview(grid, color_map=COLOR_MAP, output_path=preview_path)

    # 5. BoM
    print("  [4/5] BoM hesaplanıyor…")
    bom = calculate_bom(grid, pw, ph, color_map=COLOR_MAP)
    for row in bom["rows"]:
        print(f"    {row['name']:<10}  {row['adet']:5d} pcs   {row['m2']:.2f} m²")
    print(f"    {'TOTAL':<10}  {bom['total_adet']:5d} pcs   {bom['total_m2']:.2f} m²")

    bom_path = str(out / "bom_report.png")
    render_bom_report(bom, project, bom_path)

    # 6. Kurulum haritası
    print("  [5/5] Kurulum haritası üretiliyor…")
    grid_path = str(out / "grid_map.png")
    render_grid_map(grid, pw, ph, color_map=COLOR_MAP,
                    title=f"INSTALLATION MAP — {project['name'].upper()}",
                    output_path=grid_path)

    # 7. Özet kart
    summary_path = str(out / "SUMMARY.jpg")
    create_summary_card(project, render_path, preview_path, bom_path, grid_path, summary_path)

    print(f"  TAMAMLANDI → {out}/")
    return out


# ─── Main ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n  KAPLAMA TASARIM SİSTEMİ — Demo Örnekler")
    print("  " + "=" * 52)

    for project in PROJECTS:
        run_project(project, base_dir="output/examples")

    print("\n  " + "=" * 52)
    print("  TÜM 5 PROJE TAMAMLANDI")
    print("  output/examples/")
    for p in PROJECTS:
        n = p["name"].replace(" ", "_").lower()
        print(f"    project_{p['id']:02d}_{n}/SUMMARY.jpg")
    print("  " + "=" * 52)
