"""
render_api.py — SD+ControlNet Render FastAPI Servisi
=====================================================
GPU sunucuda (RunPod / Replicate / bare metal) çalışır.
Streamlit uygulamasından HTTP POST ile çağrılır.

Çalıştırma (GPU sunucuda):
    pip install fastapi uvicorn python-multipart
    uvicorn render_api:app --host 0.0.0.0 --port 8000

RunPod Serverless'a dönüştürmek için:
    handler() fonksiyonunu runpod.serverless.start() ile wrap et.
    Bkz: https://docs.runpod.io/serverless/workers/handlers/overview
"""

import base64
import io
import time
from pathlib import Path

import numpy as np
import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image
from pydantic import BaseModel

from core.colors   import COLOR_MAP
from core.patterns import generate as generate_pattern

app = FastAPI(title="Paving Render API", version="1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Production'da Streamlit VPS IP ile kısıtla
    allow_methods=["POST", "GET"],
    allow_headers=["*"],
)

# ─── Model cache — cold start'ı azaltmak için ────────────────────────────────
_pipe            = None
_depth_estimator = None


def load_models():
    global _pipe, _depth_estimator
    if _pipe is not None:
        return _pipe, _depth_estimator

    from diffusers import (StableDiffusionControlNetPipeline,
                           ControlNetModel, UniPCMultistepScheduler)
    from controlnet_aux import MidasDetector

    print("  [render_api] Modeller yükleniyor…")
    t0 = time.time()

    controlnet = ControlNetModel.from_pretrained(
        "lllyasviel/sd-controlnet-depth",
        torch_dtype=torch.float16,
    )
    pipe = StableDiffusionControlNetPipeline.from_pretrained(
        "runwayml/stable-diffusion-v1-5",
        controlnet=controlnet,
        torch_dtype=torch.float16,
        safety_checker=None,
    )
    pipe.scheduler = UniPCMultistepScheduler.from_config(pipe.scheduler.config)
    pipe.enable_model_cpu_offload()

    _pipe            = pipe
    _depth_estimator = MidasDetector.from_pretrained("lllyasviel/Annotators")
    print(f"  [render_api] Modeller hazır ({time.time()-t0:.1f}s)")
    return _pipe, _depth_estimator


# ─── Request / Response şemaları ─────────────────────────────────────────────

class RenderRequest(BaseModel):
    site_photo_b64: str       # base64 encoded JPEG/PNG
    pattern_style:  str       # disintegration | gradient | halftone | pixel_art | disintegration_dense
    prompt_extra:   str = ""  # ek prompt (isteğe bağlı)
    num_steps:      int = 28
    guidance_scale: float = 7.5
    controlnet_scale: float = 0.85
    seed:           int = 42


class RenderResponse(BaseModel):
    render_b64:    str         # base64 encoded PNG render sonucu
    depth_b64:     str         # base64 encoded depth map
    elapsed_sec:   float


# ─── Yardımcı fonksiyonlar ────────────────────────────────────────────────────

def b64_to_pil(b64_str: str) -> Image.Image:
    raw = base64.b64decode(b64_str)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def pil_to_b64(img: Image.Image, fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode()


def build_conditioning(site_img: Image.Image, style: str) -> Image.Image:
    """Pattern overlay + site fotoğrafı karışımı — ControlNet conditioning görüntüsü."""
    w, h   = site_img.size
    cols   = max(4, w // 20)
    rows   = max(4, h // 20)
    grid   = generate_pattern(style, rows, cols)

    canvas = np.zeros((h, w, 3), dtype=np.uint8)
    ch, cw = h // rows, w // cols
    for r in range(rows):
        for c in range(cols):
            canvas[r*ch:(r+1)*ch, c*cw:(c+1)*cw] = COLOR_MAP[int(grid[r, c])]["rgb"]

    pattern_arr = np.array(Image.fromarray(canvas)).astype(float)
    site_arr    = np.array(site_img).astype(float)
    blended     = np.clip(0.25 * site_arr + 0.75 * pattern_arr, 0, 255).astype(np.uint8)
    return Image.fromarray(blended)


# ─── Endpointler ─────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {
        "status": "ok",
        "cuda":   torch.cuda.is_available(),
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "vram_gb": round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1)
                   if torch.cuda.is_available() else 0,
    }


@app.post("/render", response_model=RenderResponse)
def render(req: RenderRequest):
    t0 = time.time()

    try:
        pipe, depth_est = load_models()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Model yüklenemedi: {e}")

    try:
        site_img = b64_to_pil(req.site_photo_b64).resize((512, 512))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Geçersiz görsel: {e}")

    if req.pattern_style not in (
        "disintegration", "disintegration_dense", "gradient", "halftone", "pixel_art"
    ):
        raise HTTPException(status_code=400, detail=f"Geçersiz desen stili: {req.pattern_style}")

    # Depth map
    depth_map = depth_est(site_img).resize((512, 512))

    # Conditioning
    cond_img = build_conditioning(site_img, req.pattern_style)

    # Prompt
    style_label = req.pattern_style.replace("_", " ")
    prompt = (
        f"architectural outdoor paving, {style_label} stone pattern, "
        "black grey white concrete pavers, photorealistic, high resolution, "
        "top perspective, professional architectural photography"
    )
    if req.prompt_extra:
        prompt += f", {req.prompt_extra}"
    neg_prompt = "blurry, low quality, people, cars, vegetation, watermark, text, distorted"

    # Inference
    generator = torch.Generator(device="cuda").manual_seed(req.seed)
    result = pipe(
        prompt                         = prompt,
        negative_prompt                = neg_prompt,
        image                          = cond_img,
        control_image                  = depth_map,
        num_inference_steps            = req.num_steps,
        guidance_scale                 = req.guidance_scale,
        controlnet_conditioning_scale  = req.controlnet_scale,
        generator                      = generator,
    )

    render_img = result.images[0]
    elapsed    = round(time.time() - t0, 2)

    return RenderResponse(
        render_b64  = pil_to_b64(render_img),
        depth_b64   = pil_to_b64(depth_map),
        elapsed_sec = elapsed,
    )


# ─── RunPod Serverless handler (opsiyonel) ───────────────────────────────────
# RunPod'a deploy ediyorsan bu bloğu etkinleştir, FastAPI kısmını devre dışı bırak.
#
# import runpod
#
# def runpod_handler(job):
#     req = RenderRequest(**job["input"])
#     resp = render(req)
#     return {"render_b64": resp.render_b64, "depth_b64": resp.depth_b64,
#             "elapsed_sec": resp.elapsed_sec}
#
# if __name__ == "__main__":
#     runpod.serverless.start({"handler": runpod_handler})


# ─── Entry point (lokal geliştirme) ──────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
