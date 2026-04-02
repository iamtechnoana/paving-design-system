"""
core/pattern_renderer.py — Desen önizleme görseli üretimi
===========================================================
Grid'i renkli hücreler halinde PNG/ndarray olarak render eder.
"""

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .colors import COLOR_MAP as _DEFAULT_COLOR_MAP, hex_to_rgb


def render_pattern_preview(
    grid: np.ndarray,
    color_map: dict = None,
    cell_px: int = 18,
    output_path: str = None,
    mask: np.ndarray = None,
) -> np.ndarray:
    """
    Grid'i renkli hücre mozaiği olarak render eder.

    Args:
        grid:        Pattern grid (rows × cols, değerler 0/1/2)
        color_map:   {0: {"rgb": ...}, ...}  — varsayılan COLOR_MAP
        cell_px:     Piksel cinsinden hücre boyutu
        output_path: Belirtilirse PNG olarak kaydeder
        mask:        bool ndarray (rows × cols). False hücreler gri + çapraz çizgi ile gösterilir.
                     None → tüm hücreler dahil.

    Döndürür: RGB ndarray (H × W × 3)
    """
    if color_map is None:
        color_map = _DEFAULT_COLOR_MAP

    rows, cols = grid.shape
    canvas = np.ones((rows * cell_px, cols * cell_px, 3), dtype=np.uint8) * 255

    _EXCLUDED_BG    = np.array([215, 215, 215], dtype=np.uint8)  # açık gri
    _EXCLUDED_CROSS = (160, 160, 160)

    for r in range(rows):
        for c in range(cols):
            y1, y2 = r * cell_px, (r + 1) * cell_px
            x1, x2 = c * cell_px, (c + 1) * cell_px
            if mask is not None and not mask[r, c]:
                canvas[y1:y2, x1:x2] = _EXCLUDED_BG
                # Çapraz X çizgisi — hariç tutuldu işareti
                cv2.line(canvas, (x1, y1), (x2 - 1, y2 - 1), _EXCLUDED_CROSS, 1)
                cv2.line(canvas, (x2 - 1, y1), (x1, y2 - 1), _EXCLUDED_CROSS, 1)
            else:
                k   = int(grid[r, c])
                rgb = color_map[k]["rgb"] if "rgb" in color_map[k] else hex_to_rgb(color_map[k]["hex"])
                canvas[y1:y2, x1:x2] = rgb

    # İnce grid çizgileri
    line_color = (190, 190, 190)
    for r in range(0, rows * cell_px, cell_px):
        cv2.line(canvas, (0, r), (cols * cell_px - 1, r), line_color, 1)
    for c in range(0, cols * cell_px, cell_px):
        cv2.line(canvas, (c, 0), (c, rows * cell_px - 1), line_color, 1)

    if output_path:
        cv2.imwrite(output_path, cv2.cvtColor(canvas, cv2.COLOR_RGB2BGR))

    return canvas


def render_pattern_preview_pil(
    grid: np.ndarray,
    color_map: dict = None,
    cell_px: int = 12,
    mask: np.ndarray = None,
) -> Image.Image:
    """
    Streamlit'e uyumlu PIL Image döndüren versiyon.
    """
    arr = render_pattern_preview(grid, color_map=color_map, cell_px=cell_px, mask=mask)
    return Image.fromarray(arr)
