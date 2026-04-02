"""
core/render_client.py — Render API İstemcisi
=============================================
Streamlit uygulaması bu modülü çağırır.
Ortam değişkenlerine göre iki mod:

  Mod 1 — RunPod Serverless (önerilen, production)
    RENDER_API_URL = https://api.runpod.io/v2/<endpoint_id>
    RUNPOD_API_KEY = <api_key>
    → POST /runsync (senkron, ≤90s)
    → Timeout olursa POST /run + /status/<id> polling'e düşer

  Mod 2 — FastAPI (lokal geliştirme / Hetzner GPU VPS)
    RENDER_API_URL = http://localhost:8000
    → POST /render endpoint'i çağrılır

  Ayarlı değilse → algoritmik preview (GPU gerektirmez)

Ortam değişkenleri:
  RENDER_API_URL   zorunlu (yukarıdaki formatlardan biri)
  RUNPOD_API_KEY   sadece RunPod modu için
  RENDER_TIMEOUT   saniye, varsayılan 120
"""

import base64
import io
import os
import time
from typing import Optional

import numpy as np
from PIL import Image


RENDER_API_URL  = os.environ.get("RENDER_API_URL",  "").rstrip("/")
RUNPOD_API_KEY  = os.environ.get("RUNPOD_API_KEY",  "")
RENDER_TIMEOUT  = int(os.environ.get("RENDER_TIMEOUT", "120"))

# RunPod'dan gelen job durumları
_RUNPOD_TERMINAL = {"COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT"}


# ─── Yardımcılar ──────────────────────────────────────────────────────────────

def _pil_to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode()


def _b64_to_pil(b64_str: str) -> Image.Image:
    raw = base64.b64decode(b64_str)
    return Image.open(io.BytesIO(raw)).convert("RGB")


def _is_runpod() -> bool:
    return "runpod.io" in RENDER_API_URL


def _runpod_headers() -> dict:
    return {"Authorization": f"Bearer {RUNPOD_API_KEY}", "Content-Type": "application/json"}


# ─── Public API ───────────────────────────────────────────────────────────────

def render_available() -> bool:
    """GPU render servisi yapılandırılmış mı?"""
    return bool(RENDER_API_URL)


def render_site(
    site_photo: np.ndarray,
    pattern_style: str,
    seed: int = 42,
    num_steps: int = 28,
    timeout: int = None,
    on_poll: Optional[callable] = None,
    stone_slots: list = None,
) -> tuple[Optional[Image.Image], Optional[Image.Image], str]:
    """
    Site fotoğrafını render API'ye gönderir.

    Args:
        site_photo:    BGR numpy array (cv2) veya RGB PIL Image
        pattern_style: desen stili
        seed:          üretkenlik seed'i
        num_steps:     inference adım sayısı
        timeout:       saniye cinsinden toplam timeout (varsayılan: RENDER_TIMEOUT env)
        on_poll:       opsiyonel callback(msg: str, pct: float)
                       msg  = durum açıklaması
                       pct  = 0.0–1.0 ilerleme (progress bar için)
                       RunPod: her polling döngüsünde çağrılır
                       FastAPI: yalnızca başlangıç ve bitiş
        stone_slots:   session_state["slots"] — prompt_keywords taşınır, opsiyonel

    Döndürür:
        (render_img, depth_img, hata_mesajı)
        Başarıda: (PIL.Image, PIL.Image, "")
        Hatada:   (None, None, hata_str)
    """
    if not RENDER_API_URL:
        return None, None, "RENDER_API_URL ayarlı değil — algoritmik preview kullanılıyor"

    try:
        import httpx
    except ImportError:
        return None, None, "httpx kurulu değil: pip install httpx"

    timeout = timeout or RENDER_TIMEOUT

    # numpy array → PIL
    if isinstance(site_photo, np.ndarray):
        try:
            import cv2
            rgb = cv2.cvtColor(site_photo, cv2.COLOR_BGR2RGB)
        except ImportError:
            rgb = site_photo  # zaten RGB varsay
        pil_img = Image.fromarray(rgb)
    else:
        pil_img = site_photo.convert("RGB")

    # Taş özelliklerinden prompt_extra oluştur
    prompt_extra = ""
    if stone_slots:
        from .prompt_builder import build_prompt_extra
        prompt_extra = build_prompt_extra(stone_slots)

    payload = {
        "site_photo_b64": _pil_to_b64(pil_img),
        "pattern_style":  pattern_style,
        "seed":           seed,
        "num_steps":      num_steps,
        "prompt_extra":   prompt_extra,
    }

    if _is_runpod():
        return _render_runpod(httpx, payload, timeout, on_poll)
    else:
        return _render_fastapi(httpx, payload, timeout, on_poll)


def health_check() -> dict:
    """Render API durumunu sorgular."""
    if not RENDER_API_URL:
        return {}
    try:
        import httpx
        if _is_runpod():
            # RunPod endpoint'inde /health yok; queue durumunu sorgula
            resp = httpx.get(
                f"{RENDER_API_URL}/queue",
                headers=_runpod_headers(),
                timeout=10,
            )
            return resp.json() if resp.status_code == 200 else {"status": "unknown"}
        else:
            resp = httpx.get(f"{RENDER_API_URL}/health", timeout=5)
            return resp.json()
    except Exception as e:
        return {"error": str(e)}


# ─── Mod 1: RunPod Serverless ─────────────────────────────────────────────────
#
# İlerleme tahmini (zaman bazlı):
#   0.00–0.08  fotoğraf encode + upload
#   0.08–0.15  job kuyruğa girdi (IN_QUEUE, warm worker)
#   0.15–0.35  cold start (GPU başlatma, 5-15s)
#   0.35–0.88  SD inference (15-25s)
#   0.88–1.00  sonuç indirme + parse

_COLD_START_EST = 15.0   # saniye — cold start tahmini üst sınır
_INFERENCE_EST  = 22.0   # saniye — SD inference tahmini


def _render_runpod(
    httpx,
    payload: dict,
    timeout: int,
    on_poll: Optional[callable],
) -> tuple:
    """RunPod Serverless: POST /run → polling /status/<id>"""
    headers      = _runpod_headers()
    runpod_input = {"input": payload}

    def _cb(msg: str, pct: float):
        if on_poll:
            on_poll(msg, min(pct, 0.99))

    # ── Job başlat ──────────────────────────────────────────────────────────
    _cb("Fotoğraf yükleniyor…", 0.05)
    try:
        resp = httpx.post(
            f"{RENDER_API_URL}/run",
            json=runpod_input,
            headers=headers,
            timeout=20,
        )
        resp.raise_for_status()
    except Exception as e:
        return None, None, f"RunPod job başlatılamadı: {e}"

    job_id   = resp.json().get("id")
    poll_url = f"{RENDER_API_URL}/status/{job_id}"
    deadline = time.time() + timeout
    _cb("Job kuyruğa alındı…", 0.08)

    # ── Polling ─────────────────────────────────────────────────────────────
    t_queued     = None   # IN_QUEUE'ya girdiği an
    t_progress   = None   # IN_PROGRESS'e girdiği an
    poll_errors  = 0

    while time.time() < deadline:
        time.sleep(2)
        try:
            sr = httpx.get(poll_url, headers=headers, timeout=10)
            sr.raise_for_status()
            poll_errors = 0
        except Exception as e:
            poll_errors += 1
            if poll_errors >= 5:
                return None, None, f"Poll bağlantı hatası (5 deneme): {e}"
            _cb(f"Bağlantı hatası, yeniden deneniyor… ({e})", 0.08)
            continue

        data   = sr.json()
        status = data.get("status", "")
        now    = time.time()

        if status == "IN_QUEUE":
            if t_queued is None:
                t_queued = now
            # Cold start olup olmadığını bilmiyoruz; 0.08→0.35 arası bekle
            wait_sec = now - t_queued
            pct = 0.08 + min(0.27, wait_sec / _COLD_START_EST * 0.27)
            if wait_sec < 3:
                _cb("GPU worker hazırlanıyor…", pct)
            else:
                _cb(f"Cold start: GPU başlatılıyor (~{int(_COLD_START_EST - wait_sec)}s kaldı)…", pct)

        elif status == "IN_PROGRESS":
            if t_progress is None:
                t_progress = now
            elapsed_inf = now - t_progress
            remaining   = max(0, int(_INFERENCE_EST - elapsed_inf))
            pct = 0.35 + min(0.53, elapsed_inf / _INFERENCE_EST * 0.53)
            _cb(f"SD inference çalışıyor… (~{remaining}s kaldı)", pct)

        elif status == "COMPLETED":
            _cb("Sonuç indiriliyor…", 0.92)
            return _parse_runpod_output(data.get("output", {}))

        elif status in _RUNPOD_TERMINAL:
            err = data.get("error") or data.get("output", {}).get("error", "")
            return None, None, f"RunPod job sona erdi ({status}): {err}"

        else:
            _cb(f"Durum: {status}…", 0.10)

    return None, None, f"RunPod polling timeout ({timeout}s) — job_id: {job_id}"


def _parse_runpod_output(output: dict) -> tuple:
    if "error" in output:
        return None, None, f"Render hatası: {output['error']}"
    try:
        render_img = _b64_to_pil(output["render_b64"])
        depth_img  = _b64_to_pil(output["depth_b64"])
        return render_img, depth_img, ""
    except Exception as e:
        return None, None, f"Render çıktısı parse hatası: {e}"


# ─── Mod 2: FastAPI (lokal / Hetzner GPU VPS) ─────────────────────────────────

def _render_fastapi(httpx, payload: dict, timeout: int,
                    on_poll: Optional[callable] = None) -> tuple:
    if on_poll:
        on_poll("GPU'ya gönderiliyor (lokal/VPS)…", 0.10)
    try:
        resp = httpx.post(
            f"{RENDER_API_URL}/render",
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
    except httpx.TimeoutException:
        return None, None, f"FastAPI render timeout ({timeout}s)"
    except httpx.HTTPStatusError as e:
        return None, None, f"API hatası {e.response.status_code}: {e.response.text[:200]}"
    except Exception as e:
        return None, None, f"Bağlantı hatası: {e}"

    if on_poll:
        on_poll("Sonuç alınıyor…", 0.90)
    data       = resp.json()
    render_img = _b64_to_pil(data["render_b64"])
    depth_img  = _b64_to_pil(data["depth_b64"])
    return render_img, depth_img, ""
