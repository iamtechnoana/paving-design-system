"""
core/dxf_export.py — AutoCAD DXF / DWG çıktısı
================================================
Kurulum haritasını CAD yazılımlarında açılabilir .dxf olarak üretir.

Özellikler:
- Her taş tipi ayrı katman (layer) → AutoCAD'de görünürlük kontrolü
- True color (RGB) katman renkleri
- Her taş = kapalı polyline sınırı + solid hatch dolgusu
- Boyutlar mm cinsinden (inşaat standardı)
- Hariç tutulan hücreler ayrı katmanda (EXCLUDED)
- Başlık bloğu: proje adı, taş boyutu, grid boyutu

Gereksinim: pip install ezdxf>=1.1.0

Kullanım:
    from core.dxf_export import export_grid_dxf
    dxf_bytes = export_grid_dxf(grid, paver_w_cm=20, paver_h_cm=20,
                                 color_map=tas_sinif, mask=mask,
                                 proje_ad="Ahmet Bey Villası")
    with open("kurulum.dxf", "wb") as f:
        f.write(dxf_bytes)
"""

from __future__ import annotations

import io
from typing import Optional

import numpy as np


def export_grid_dxf(
    grid: np.ndarray,
    paver_w_cm: float,
    paver_h_cm: float,
    color_map: dict,
    mask: Optional[np.ndarray] = None,
    proje_ad: str = "",
    labels: dict = None,
) -> bytes:
    """
    Grid'i DXF dosyasına dönüştürür.

    Args:
        grid:       np.ndarray (rows × cols, değerler 0/1/2)
        paver_w_cm: taş eni cm
        paver_h_cm: taş boyu cm
        color_map:  {0: {"name": str, "hex": str, ...}, ...}
        mask:       bool ndarray — False hücreler EXCLUDED katmanında gösterilir
        proje_ad:   DXF başlık bloğuna yazılır
        labels:     {0: "K", 1: "O", 2: "A"} — hücre içi metin etiketi

    Döndürür: bytes (DXF dosya içeriği)
    """
    try:
        import ezdxf
        from ezdxf.enums import TextEntityAlignment
    except ImportError:
        raise ImportError("ezdxf gerekli: pip install ezdxf>=1.1.0")

    from .colors import hex_to_rgb

    if labels is None:
        labels = {0: "K", 1: "O", 2: "A"}

    # mm cinsine çevir (CAD standardı)
    pw = paver_w_cm * 10   # mm
    ph = paver_h_cm * 10   # mm

    rows, cols = grid.shape

    doc = ezdxf.new(dxfversion="R2010")
    msp = doc.modelspace()

    # ── Katmanlar ─────────────────────────────────────────────────────────────
    _setup_layers(doc, color_map, hex_to_rgb)

    # EXCLUDED katmanı
    doc.layers.new("EXCLUDED", dxfattribs={
        "color": 8,   # ACI gri
        "linetype": "DASHED",
    })

    # BOYUT katmanı (başlık/boyut çizgileri)
    doc.layers.new("BOYUT", dxfattribs={"color": 7})

    # ── Taşlar ────────────────────────────────────────────────────────────────
    for r in range(rows):
        for c in range(cols):
            # CAD Y ekseni yukarı; grid satırları aşağı → ters çevir
            x1 = c * pw
            y1 = (rows - 1 - r) * ph
            x2 = x1 + pw
            y2 = y1 + ph

            if mask is not None and not mask[r, c]:
                _draw_excluded_cell(msp, x1, y1, x2, y2)
                continue

            k = int(grid[r, c])
            info = color_map.get(k, {"name": f"TAS_{k}", "hex": "#888888"})
            layer_name = _layer_name(k, info)
            lbl = labels.get(k, str(k))

            _draw_paver(msp, x1, y1, x2, y2, layer_name, lbl)

    # ── Dış çerçeve ve boyutlar ───────────────────────────────────────────────
    total_w = cols * pw
    total_h = rows * ph

    msp.add_lwpolyline(
        [(0, 0), (total_w, 0), (total_w, total_h), (0, total_h)],
        close=True,
        dxfattribs={"layer": "BOYUT", "lineweight": 50},
    )

    # Genişlik boyut çizgisi (altta)
    _add_dimension_linear(msp, (0, -pw), (total_w, -pw), total_w,
                          f"  {cols} × {paver_w_cm} cm = {cols*paver_w_cm} cm")

    # Yükseklik boyut çizgisi (solda)
    _add_dimension_linear(msp, (-ph, 0), (-ph, total_h), total_h,
                          f"  {rows} × {paver_h_cm} cm = {rows*paver_h_cm} cm",
                          vertical=True)

    # ── Başlık metni ──────────────────────────────────────────────────────────
    title = proje_ad or "KAPLAMA KURULUM PLANI"
    msp.add_text(
        title,
        dxfattribs={
            "layer": "BOYUT",
            "height": ph * 1.2,
            "insert": (0, total_h + ph * 2),
        }
    )
    msp.add_text(
        f"Grid: {cols} x {rows}  |  Tas: {paver_w_cm}x{paver_h_cm} cm  |  Alan: {cols*paver_w_cm/100:.1f}m x {rows*paver_h_cm/100:.1f}m",
        dxfattribs={
            "layer": "BOYUT",
            "height": ph * 0.7,
            "insert": (0, total_h + ph * 0.8),
        }
    )

    # ── Taş açıklamaları (legend) ─────────────────────────────────────────────
    lx = 0.0
    ly = -(ph * 3.5)
    for k in sorted(color_map.keys()):
        info = color_map[k]
        layer_name = _layer_name(k, info)
        name = info.get("ad", info.get("name", f"TAS_{k}"))
        lbl  = labels.get(k, str(k))

        # Renk karesi
        msp.add_lwpolyline(
            [(lx, ly), (lx + pw, ly), (lx + pw, ly + ph), (lx, ly + ph)],
            close=True,
            dxfattribs={"layer": layer_name},
        )
        # Etiket
        msp.add_text(
            f"{lbl} = {name}  ({info.get('boyut', '')})",
            dxfattribs={
                "layer": "BOYUT",
                "height": ph * 0.7,
                "insert": (lx + pw * 1.2, ly + ph * 0.2),
            }
        )
        lx += max(pw * 12, len(name) * pw * 0.8 + pw * 3)

    # ── Kaydet ────────────────────────────────────────────────────────────────
    buf = io.BytesIO()
    doc.write(buf)
    buf.seek(0)
    return buf.read()


# ─── Yardımcılar ──────────────────────────────────────────────────────────────

def _layer_name(k: int, info: dict) -> str:
    """Katman adı: 'TAS_0_SIYAH' gibi — CAD için ASCII."""
    name = info.get("name", f"TAS_{k}")
    safe = "".join(c if c.isalnum() or c == "_" else "_" for c in name.upper())
    return f"TAS_{k}_{safe}"[:31]   # DXF katman adı max 31 karakter


def _rgb_to_true_color(r: int, g: int, b: int) -> int:
    """DXF true color integer: R*65536 + G*256 + B"""
    return r * 65536 + g * 256 + b


def _setup_layers(doc, color_map: dict, hex_to_rgb_fn) -> None:
    for k, info in color_map.items():
        layer_name = _layer_name(k, info)
        r, g, b = hex_to_rgb_fn(info.get("hex", "#888888"))
        true_color = _rgb_to_true_color(r, g, b)

        if layer_name not in doc.layers:
            doc.layers.new(layer_name, dxfattribs={
                "true_color": true_color,
                "lineweight": 13,   # 0.13mm — ince çizgi
            })


def _draw_paver(msp, x1, y1, x2, y2, layer_name: str, label: str) -> None:
    """Tek taş: outline polyline + hatch dolgu + metin etiketi."""
    pts = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]

    # Outline
    msp.add_lwpolyline(pts, close=True,
                       dxfattribs={"layer": layer_name})

    # Solid hatch (dolgu)
    hatch = msp.add_hatch(dxfattribs={"layer": layer_name})
    hatch.set_solid_fill()
    hatch.paths.add_polyline_path(pts + [pts[0]])

    # Merkez etiket (hücre yeterince büyükse — min 100mm)
    w, h = x2 - x1, y2 - y1
    if w >= 100 and h >= 100:
        cx = (x1 + x2) / 2
        cy = (y1 + y2) / 2
        msp.add_text(
            label,
            dxfattribs={
                "layer": layer_name,
                "height": min(w, h) * 0.35,
                "insert": (cx, cy),
                "halign": 1,   # center
                "valign": 2,   # middle
            }
        )


def _draw_excluded_cell(msp, x1, y1, x2, y2) -> None:
    """Hariç tutulan hücre: kesik çizgi outline + çapraz X."""
    msp.add_lwpolyline(
        [(x1, y1), (x2, y1), (x2, y2), (x1, y2)],
        close=True,
        dxfattribs={"layer": "EXCLUDED", "linetype": "DASHED"},
    )
    msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": "EXCLUDED"})
    msp.add_line((x2, y1), (x1, y2), dxfattribs={"layer": "EXCLUDED"})


def _add_dimension_linear(msp, p1, p2, length_mm: float,
                           text: str, vertical: bool = False) -> None:
    """Basit boyut çizgisi (gerçek DIM yerine metin + çizgi)."""
    msp.add_line(p1, p2, dxfattribs={"layer": "BOYUT"})
    cx = (p1[0] + p2[0]) / 2
    cy = (p1[1] + p2[1]) / 2
    msp.add_text(
        text,
        dxfattribs={
            "layer": "BOYUT",
            "height": abs(p2[1] - p1[1] + p2[0] - p1[0]) * 0.08 or 50,
            "insert": (cx, cy),
            "rotation": 90 if vertical else 0,
        }
    )
