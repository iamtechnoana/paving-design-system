"""
handler.py — RunPod Serverless Entry Point
==========================================
Bu dosya Docker image'ın CMD'sinde çalışır.
render_api.py'deki tüm render mantığını RunPod job formatına sarar.

Deploy:
    docker build -t paving-render .
    docker push <registry>/paving-render:latest
    RunPod → Serverless → New Endpoint → image URL gir

Job input formatı:
    {
        "input": {
            "site_photo_b64": "<base64 JPEG>",
            "pattern_style":  "disintegration",
            "seed":           42,
            "num_steps":      28,
            "guidance_scale": 7.5,
            "controlnet_scale": 0.85,
            "prompt_extra":   ""
        }
    }

Job output formatı (başarıda):
    {
        "render_b64":  "<base64 PNG>",
        "depth_b64":   "<base64 PNG>",
        "elapsed_sec": 24.3
    }

Job output formatı (hata):
    {"error": "hata mesajı"}
"""

import runpod

# render_api'dan hem RenderRequest modelini hem render() fonksiyonunu al.
# render() ilk çağrıda modeli yükler (cold start ~60-120s), sonra memory'de tutar.
from render_api import RenderRequest, render as _render_core


def handler(job: dict) -> dict:
    """RunPod tarafından her iş için çağrılır."""
    try:
        inp = job.get("input", {})
        req = RenderRequest(**inp)
    except Exception as e:
        return {"error": f"Geçersiz input: {e}"}

    try:
        resp = _render_core(req)
    except Exception as e:
        return {"error": f"Render hatası: {e}"}

    return {
        "render_b64":  resp.render_b64,
        "depth_b64":   resp.depth_b64,
        "elapsed_sec": resp.elapsed_sec,
    }


if __name__ == "__main__":
    runpod.serverless.start({"handler": handler})
