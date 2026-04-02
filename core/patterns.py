"""
core/patterns.py — Desen üretici fonksiyonlar
===============================================
Tüm 5 stil burada. Hiçbir başka dosya kendi pattern fonksiyonunu tanımlamaz.

Her fonksiyon: (rows, cols, seed=42) → np.ndarray[uint8]
Grid değerleri: 0=koyu, 1=orta, 2=açık
"""

import numpy as np


def disintegration(rows: int, cols: int, seed: int = 42) -> np.ndarray:
    """
    Merkez → dış dağılım. Ortada yoğun koyu, kenarlara gidildikçe açılır.
    Radyal olasılık alanı + exponential scatter.
    """
    rng = np.random.default_rng(seed)
    cy, cx = rows / 2, cols / 2
    max_r  = np.sqrt(cy**2 + cx**2)

    ri, ci  = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    dist    = np.sqrt((ri - cy)**2 + (ci - cx)**2) / max_r
    scatter = rng.exponential(0.08, size=(rows, cols))
    val     = np.clip(dist + scatter - 0.15, 0, 1)
    return np.where(val < 0.33, 0, np.where(val < 0.66, 1, 2)).astype(np.uint8)


def disintegration_dense(rows: int, cols: int, seed: int = 42) -> np.ndarray:
    """
    Disintegration'ın yoğun versiyonu. Daha keskin geçiş, koyu merkez daha büyük.
    Küçük taş boyutlarında (10×10 cm) daha etkili görünür.
    """
    rng = np.random.default_rng(seed)
    cy, cx = rows / 2, cols / 2
    max_r  = np.sqrt(cy**2 + cx**2)

    ri, ci  = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    dist    = np.sqrt((ri - cy)**2 + (ci - cx)**2) / max_r
    scatter = rng.exponential(0.05, size=(rows, cols))
    val     = np.clip(dist + scatter - 0.20, 0, 1)
    return np.where(val < 0.40, 0, np.where(val < 0.70, 1, 2)).astype(np.uint8)


def gradient(rows: int, cols: int, seed: int = 42) -> np.ndarray:
    """
    Diagonal gradient: sol-üst köşeden sağ-alt köşeye koyu → açık geçiş.
    Hafif organik gürültü ile mekanik görünümden kaçınır.
    """
    rng = np.random.default_rng(seed)

    ri, ci = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    noise  = rng.normal(0, 0.08, size=(rows, cols))
    val    = np.clip((ri + ci) / (rows + cols - 2) + noise, 0, 1)
    return np.where(val < 0.33, 0, np.where(val < 0.66, 1, 2)).astype(np.uint8)


def halftone(rows: int, cols: int, seed: int = 42) -> np.ndarray:
    """
    Dairesel halftone: merkez koyu, dışa doğru genişleyen halkalar.
    Disintegration'dan farkı: daha düzenli, az scatter.
    """
    rng = np.random.default_rng(seed)
    cy, cx = rows / 2, cols / 2
    max_r  = np.sqrt(cy**2 + cx**2)

    ri, ci  = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    dist    = np.sqrt((ri - cy)**2 + (ci - cx)**2) / max_r
    noise   = rng.normal(0, 0.05, size=(rows, cols))
    val     = np.clip(dist + noise, 0, 1)
    return np.where(val < 0.33, 0, np.where(val < 0.66, 1, 2)).astype(np.uint8)


def pixel_art(rows: int, cols: int, seed: int = 42) -> np.ndarray:
    """
    Kaba piksel blokları. Her blok tek renk, blok boyutu grid boyutuna göre ölçeklenir.
    Radyal dağılım kullanır — merkez yoğun, kenarlar açık.
    """
    rng      = np.random.default_rng(seed)
    block    = max(2, min(rows, cols) // 8)
    br_count = rows  // block + 1
    bc_count = cols  // block + 1

    # Her blok için merkeze uzaklık tabanlı renk (vectorized)
    bcy, bcx = br_count / 2, bc_count / 2
    bmax_r   = np.sqrt(bcy**2 + bcx**2)
    bri, bci = np.meshgrid(np.arange(br_count), np.arange(bc_count), indexing="ij")
    bdist    = np.sqrt((bri - bcy)**2 + (bci - bcx)**2) / bmax_r
    bnoise   = rng.normal(0, 0.1, size=(br_count, bc_count))
    bval     = np.clip(bdist + bnoise, 0, 1)
    block_grid = np.where(bval < 0.33, 0, np.where(bval < 0.66, 1, 2)).astype(np.uint8)

    # Blokları tam grid'e genişlet — np.repeat ile loop yok
    ri = np.arange(rows)
    ci = np.arange(cols)
    return block_grid[ri[:, None] // block, ci[None, :] // block]


# ─── Kayıt ve fabrika ────────────────────────────────────────────────────────

PATTERN_FUNCS: dict[str, callable] = {
    "disintegration":       disintegration,
    "disintegration_dense": disintegration_dense,
    "gradient":             gradient,
    "halftone":             halftone,
    "pixel_art":            pixel_art,
}

PATTERN_LABELS: dict[str, str] = {
    "disintegration":       "Disintegration (Merkez → Dış Dağılım)",
    "disintegration_dense": "Disintegration Yoğun (Güçlü Kontrast)",
    "gradient":             "Gradient (Diagonal Geçiş)",
    "halftone":             "Halftone (Dairesel)",
    "pixel_art":            "Pixel Art (Blok)",
}


def generate(style: str, rows: int, cols: int, seed: int = 42) -> np.ndarray:
    """
    Desen üretici fabrika fonksiyonu.
    style: PATTERN_FUNCS anahtarlarından biri.
    """
    if style not in PATTERN_FUNCS:
        raise ValueError(f"Bilinmeyen desen: '{style}'. Geçerli: {list(PATTERN_FUNCS)}")
    return PATTERN_FUNCS[style](rows, cols, seed)
