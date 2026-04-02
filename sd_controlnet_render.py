"""
SD + ControlNet Render Pipeline
=================================
Site fotografi + pattern ->
  1. Depth map (ControlNet preprocessor)
  2. SD img2img + ControlNet conditioning
  3. Pattern overlay on site photo (perspective-correct)

Ilk calistirildiginda modeller HuggingFace'den indirilir (~2-3GB).
"""

import torch
import numpy as np
import cv2
from PIL import Image
from pathlib import Path

from core.colors   import COLOR_MAP
from core.patterns import generate as generate_pattern


# ─── MODEL LOADING ──────────────────────────────────────────────────────────

def load_pipeline(device="cuda"):
    from diffusers import StableDiffusionControlNetPipeline, ControlNetModel, UniPCMultistepScheduler
    from controlnet_aux import MidasDetector

    print("  Loading ControlNet depth model...")
    controlnet = ControlNetModel.from_pretrained(
        "lllyasviel/sd-controlnet-depth",
        torch_dtype=torch.float16
    )

    print("  Loading Stable Diffusion base model...")
    pipe = StableDiffusionControlNetPipeline.from_pretrained(
        "runwayml/stable-diffusion-v1-5",
        controlnet=controlnet,
        torch_dtype=torch.float16,
        safety_checker=None,
    )
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config)
    pipe.enable_model_cpu_offload()

    print("  Loading depth estimator (MiDaS)...")
    depth_estimator = MidasDetector.from_pretrained("lllyasviel/Annotators")

    return pipe, depth_estimator


# ─── DEPTH MAP ──────────────────────────────────────────────────────────────

def extract_depth_map(image: Image.Image, depth_estimator) -> Image.Image:
    """Extract depth map from site photo using MiDaS."""
    depth = depth_estimator(image)
    return depth


# ─── PATTERN OVERLAY ────────────────────────────────────────────────────────

def build_pattern_conditioning(site_image: Image.Image, pattern_style: str = "disintegration") -> Image.Image:
    """
    Create a pattern-conditioned image to guide SD generation.
    Blends the algorithmic pattern with the site photo for conditioning.
    """
    w, h = site_image.size

    # Generate algorithmic pattern at same resolution
    cols, rows = w // 20, h // 20
    grid = generate_pattern(pattern_style, rows, cols)

    # Scale grid back to full resolution
    canvas = np.zeros((h, w, 3), dtype=np.uint8)
    cell_h, cell_w = h // rows, w // cols
    for r in range(rows):
        for c in range(cols):
            y1, y2 = r * cell_h, (r + 1) * cell_h
            x1, x2 = c * cell_w, (c + 1) * cell_w
            canvas[y1:y2, x1:x2] = COLOR_MAP[grid[r, c]]["rgb"]

    pattern_img = Image.fromarray(canvas)

    # Blend with site photo (30% site + 70% pattern) for conditioning
    site_arr     = np.array(site_image.convert("RGB")).astype(float)
    pattern_arr  = np.array(pattern_img).astype(float)
    blended      = np.clip(0.3 * site_arr + 0.7 * pattern_arr, 0, 255).astype(np.uint8)

    return Image.fromarray(blended)



# ─── MASTER RENDER FUNCTION ─────────────────────────────────────────────────

def render_site(
    site_image_path: str,
    pattern_style:   str   = "disintegration",
    output_path:     str   = "output/sd_render.png",
    num_steps:       int   = 25,
    guidance_scale:  float = 7.5,
    controlnet_scale:float = 0.8,
    seed:            int   = 42,
):
    """
    Full SD+ControlNet render pipeline.

    Args:
        site_image_path  : path to site photo
        pattern_style    : 'disintegration' | 'gradient' | 'halftone'
        output_path      : where to save the rendered PNG
        num_steps        : SD inference steps (more = better quality, slower)
        guidance_scale   : how strongly SD follows the text prompt
        controlnet_scale : how strongly ControlNet enforces depth geometry (0-1)
        seed             : reproducibility
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    print(f"\n  SD+ControlNet Render [{pattern_style.upper()}]")
    print(f"  {'='*44}")

    # Load site photo
    site_img = Image.open(site_image_path).convert("RGB")
    site_img = site_img.resize((512, 512))
    print(f"  Site photo loaded: {site_image_path}")

    # Load models (first run downloads ~2-3GB)
    print("  Loading models (first run downloads ~2-3GB)...")
    pipe, depth_estimator = load_pipeline()

    # Extract depth map
    print("  Extracting depth map...")
    depth_map = extract_depth_map(site_img, depth_estimator)
    depth_map = depth_map.resize((512, 512))

    # Build pattern conditioning image
    print(f"  Building {pattern_style} pattern conditioning...")
    conditioning_img = build_pattern_conditioning(site_img, pattern_style)

    # SD prompt for paving pattern
    prompt = (
        f"architectural paving design, {pattern_style} stone pattern, "
        "black grey white concrete pavers, top-down perspective, "
        "photorealistic outdoor flooring, high detail"
    )
    negative_prompt = (
        "blurry, low quality, distorted, grass, vegetation, "
        "people, cars, watermark, text"
    )

    # Run SD+ControlNet
    print(f"  Running SD inference ({num_steps} steps)...")
    generator = torch.Generator(device="cuda").manual_seed(seed)

    result = pipe(
        prompt             = prompt,
        negative_prompt    = negative_prompt,
        image              = conditioning_img,
        control_image      = depth_map,
        num_inference_steps= num_steps,
        guidance_scale     = guidance_scale,
        controlnet_conditioning_scale = controlnet_scale,
        generator          = generator,
    )

    rendered = result.images[0]
    rendered.save(output_path)
    print(f"  Saved: {output_path}")

    # Also save depth map for reference
    depth_out = output_path.replace(".png", "_depth.png")
    depth_map.save(depth_out)
    print(f"  Depth map: {depth_out}")

    return rendered, output_path


# ─── DEMO: SYNTHETIC SITE PHOTO ─────────────────────────────────────────────

def create_synthetic_site_photo(output_path: str = "test_site.jpg"):
    """
    Create a realistic-looking outdoor paving area for testing
    (when no real site photo is available).
    """
    w, h = 512, 512
    img = np.ones((h, w, 3), dtype=np.uint8) * 160

    # Concrete texture
    noise = np.random.randint(-25, 25, (h, w, 3))
    img = np.clip(img.astype(int) + noise, 100, 200).astype(np.uint8)

    # Existing paver grid lines
    for i in range(0, h, 40):
        cv2.line(img, (0, i), (w, i), (90, 90, 90), 2)
    for j in range(0, w, 40):
        cv2.line(img, (j, 0), (j, h), (90, 90, 90), 2)

    # Slight perspective warp (simulate photo angle)
    pts1 = np.float32([[0, 0], [w, 0], [0, h], [w, h]])
    pts2 = np.float32([[20, 0], [w-20, 0], [0, h], [w, h]])
    M = cv2.getPerspectiveTransform(pts1, pts2)
    img = cv2.warpPerspective(img, M, (w, h))

    # Add some shadows
    shadow = np.zeros_like(img)
    cv2.rectangle(shadow, (0, 0), (w//3, h), (0, 0, 0), -1)
    img = cv2.addWeighted(img, 1.0, shadow, 0.15, 0)

    cv2.imwrite(output_path, img)
    print(f"  Synthetic site photo saved: {output_path}")
    return output_path


# ─── ENTRY POINT ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    OUTPUT_DIR = "output/sd_renders"
    Path(OUTPUT_DIR).mkdir(parents=True, exist_ok=True)

    # Create synthetic site photo if no real one provided
    if len(sys.argv) > 1:
        site_photo = sys.argv[1]
        print(f"Using provided site photo: {site_photo}")
    else:
        print("No site photo provided — generating synthetic test image...")
        site_photo = create_synthetic_site_photo(f"{OUTPUT_DIR}/test_site.jpg")

    # Render all 3 pattern styles
    for style in ["disintegration", "gradient", "halftone"]:
        rendered_img, out_path = render_site(
            site_image_path  = site_photo,
            pattern_style    = style,
            output_path      = f"{OUTPUT_DIR}/{style}_render.png",
            num_steps        = 25,
            guidance_scale   = 7.5,
            controlnet_scale = 0.8,
            seed             = 42,
        )
        print(f"  Done: {out_path}")

    print(f"\n  All renders complete -> {OUTPUT_DIR}/")
    print("  Next: feed render outputs into paving_pipeline.py for BoM + grid map")
