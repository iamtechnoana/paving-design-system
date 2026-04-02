# ─── Taş Kaplama Render Servisi — RunPod Serverless Image ─────────────────────
#
# Base: RunPod'un resmi PyTorch CUDA image'ı
# Model ağırlıkları image'a gömülür → cold start sıfır, warm start ~0s
#
# Build:
#   docker build -t paving-render:latest .
#
# Push:
#   docker tag paving-render:latest <dockerhub-user>/paving-render:latest
#   docker push <dockerhub-user>/paving-render:latest
#
# Tahmini image boyutu: ~10-12 GB (model ağırlıkları dahil)
# ─────────────────────────────────────────────────────────────────────────────

FROM runpod/pytorch:2.1.0-py3.10-cuda12.1.1-devel-ubuntu22.04

WORKDIR /app

# ── Python bağımlılıkları ────────────────────────────────────────────────────
RUN pip install --no-cache-dir \
    diffusers==0.21.4 \
    transformers==4.35.2 \
    controlnet-aux==0.0.7 \
    accelerate==0.24.1 \
    fastapi==0.104.1 \
    uvicorn==0.24.0 \
    runpod==1.6.2 \
    httpx==0.25.2 \
    pillow \
    numpy \
    opencv-python-headless

# ── Uygulama kodu ────────────────────────────────────────────────────────────
COPY core/       ./core/
COPY render_api.py .
COPY handler.py  .

# ── Model ağırlıklarını image'a gömme (cold start'ı sıfırlar) ────────────────
# HuggingFace cache: /root/.cache/huggingface/hub/
RUN python -c "\
import torch; \
from diffusers import ControlNetModel, StableDiffusionControlNetPipeline; \
from controlnet_aux import MidasDetector; \
print('ControlNet indiriliyor...'); \
ControlNetModel.from_pretrained('lllyasviel/sd-controlnet-depth', torch_dtype=torch.float16); \
print('SD v1.5 indiriliyor...'); \
StableDiffusionControlNetPipeline.from_pretrained( \
    'runwayml/stable-diffusion-v1-5', \
    torch_dtype=torch.float16, safety_checker=None \
); \
print('MiDaS indiriliyor...'); \
MidasDetector.from_pretrained('lllyasviel/Annotators'); \
print('Tüm modeller hazır.') \
"

# ── Başlatma komutu ──────────────────────────────────────────────────────────
CMD ["python", "handler.py"]
