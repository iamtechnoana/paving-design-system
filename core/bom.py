"""
core/bom.py — Bill of Materials hesaplama
==========================================
color_map formatı (slots_to_color_map çıktısı):
  {0: {"name": str, "hex": str, "stone_id": str, "boyut": str, "fiyat_m2": float, ...}, ...}

Row dict anahtarları (app.py ile uyumlu):
  "id", "ad", "renk_hex", "boyut",
  "adet"        — net (tasarım gerektiren)
  "m2"          — net alan
  "adet_siparis" — fire dahil sipariş adeti (math.ceil)
  "m2_siparis"  — fire dahil sipariş alanı
  "birim_fiyat",
  "toplam"      — m2_siparis × birim_fiyat (gerçek maliyet)
"""

import math

import numpy as np
from .colors import COLOR_MAP as _DEFAULT_COLOR_MAP


def calculate_bom(
    grid: np.ndarray,
    paver_w_cm: float,
    paver_h_cm: float,
    color_map: dict = None,
    waste_percent: float = 10.0,
    mask: np.ndarray = None,
) -> dict:
    """
    Grid'deki her renk sınıfı için adet, m² ve fiyat hesaplar.

    Args:
        waste_percent: Fire payı yüzdesi (varsayılan %10).
                       Sipariş miktarı = net × (1 + waste/100), yukarı yuvarlanır.
                       Toplam fiyat sipariş miktarı üzerinden hesaplanır.
        mask:          bool ndarray (rows × cols). False hücreler sayım dışı bırakılır.
                       None → tüm hücreler dahil.

    Döndürür:
        {
          "rows":               [...],   # row dict listesi
          "waste_percent":      float,
          "total_adet":         int,     # net toplam
          "total_adet_siparis": int,     # fire dahil toplam
          "total_m2":           float,   # net toplam alan
          "total_m2_siparis":   float,   # fire dahil toplam alan
          "total_tutar":        float,   # sipariş bazlı toplam fiyat
          "paver_w_cm":         float,
          "paver_h_cm":         float,
        }
    """
    if color_map is None:
        color_map = _DEFAULT_COLOR_MAP

    paver_m2     = (paver_w_cm / 100) * (paver_h_cm / 100)
    waste_factor = 1 + waste_percent / 100

    # Sayım maskesi: mask yoksa tüm hücreler dahil
    count_grid = grid if mask is None else np.where(mask, grid, -1)

    # Aynı taş birden fazla sınıfa atanmış olabilir (1 taş seçildiğinde) → birleştir
    birlesik: dict[str, dict] = {}
    for sinif_id, info in color_map.items():
        ad   = info["name"]
        adet = int(np.sum(count_grid == sinif_id))
        if ad in birlesik:
            birlesik[ad]["adet"] += adet
        else:
            birlesik[ad] = {
                "id":          info.get("stone_id", ""),
                "ad":          ad,
                "renk_hex":    info.get("hex", "#888888"),
                "boyut":       info.get("boyut", ""),
                "adet":        adet,
                "birim_fiyat": info.get("fiyat_m2", 0.0),
            }

    rows = []
    for entry in birlesik.values():
        m2_net       = round(entry["adet"] * paver_m2, 2)
        adet_siparis = math.ceil(entry["adet"] * waste_factor)
        m2_siparis   = round(adet_siparis * paver_m2, 2)
        toplam       = round(m2_siparis * entry["birim_fiyat"], 2)
        rows.append({
            **entry,
            "m2":           m2_net,
            "adet_siparis": adet_siparis,
            "m2_siparis":   m2_siparis,
            "toplam":       toplam,
        })

    total_adet         = sum(r["adet"]          for r in rows)
    total_adet_siparis = sum(r["adet_siparis"]  for r in rows)
    total_m2           = round(sum(r["m2"]          for r in rows), 2)
    total_m2_siparis   = round(sum(r["m2_siparis"]  for r in rows), 2)
    total_tutar        = round(sum(r["toplam"]      for r in rows), 2)

    return {
        "rows":               rows,
        "waste_percent":      waste_percent,
        "total_adet":         total_adet,
        "total_adet_siparis": total_adet_siparis,
        "total_m2":           total_m2,
        "total_m2_siparis":   total_m2_siparis,
        "total_tutar":        total_tutar,
        "paver_w_cm":         paver_w_cm,
        "paver_h_cm":         paver_h_cm,
    }
