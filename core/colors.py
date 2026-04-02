"""
core/colors.py — Renk tanımları ve slot modeli
================================================
Tek kaynak. Tüm diğer modüller buradan import eder.

Slot modeli (M1 ve sonrası):
    slots = [
        {"slot": 0, "role": "koyu", "stone_id": "TAS-007", "ad": "...", "hex": "#2d2d2d", ...},
        {"slot": 1, "role": "orta", "stone_id": "TAS-012", "ad": "...", "hex": "#8a7d6f", ...},
        {"slot": 2, "role": "açık", "stone_id": "TAS-003", "ad": "...", "hex": "#d4c8b8", ...},
    ]

İleride 4. slot eklemek için SLOT_ROLES'a "4. rol" eklemek yeterli.
"""

# ─── Varsayılan demo haritası (generate_examples + SD render için) ────────────
# Katalog seçimi olmadan çalışması gereken kod buradan yararlanır.
COLOR_MAP: dict[int, dict] = {
    0: {"name": "SİYAH", "hex": "#1a1a1a", "rgb": (26,  26,  26)},
    1: {"name": "GRİ",   "hex": "#808080", "rgb": (128, 128, 128)},
    2: {"name": "BEYAZ", "hex": "#e0e0e0", "rgb": (224, 224, 224)},
}

# ─── Slot tanımları ───────────────────────────────────────────────────────────
SLOT_ROLES:  dict[int, str] = {0: "koyu",  1: "orta",  2: "açık"}
SLOT_LABELS: dict[int, str] = {0: "Koyu",  1: "Orta",  2: "Açık"}
SLOT_EMOJIS: dict[int, str] = {0: "⬛",    1: "🔲",    2: "⬜"}
SLOT_KEYS:   dict[int, str] = {0: "K",     1: "O",     2: "A"}  # kurulum haritası harfleri


# ─── Temel yardımcılar ────────────────────────────────────────────────────────

def hex_to_rgb(hex_kod: str) -> tuple[int, int, int]:
    """'#1a1a1a' → (26, 26, 26)"""
    h = hex_kod.lstrip("#")
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))


def luminans(hex_kod: str) -> float:
    """Bir rengin algısal parlaklığı, 0.0 (siyah) – 1.0 (beyaz)."""
    r, g, b = hex_to_rgb(hex_kod)
    return 0.299 * r / 255 + 0.587 * g / 255 + 0.114 * b / 255


# ─── Slot modeli ─────────────────────────────────────────────────────────────

def make_slot(slot_index: int, stone: dict, boyut: str = None) -> dict:
    """
    Bir katalog taşından slot dict'i üretir.

    Args:
        slot_index: 0=koyu, 1=orta, 2=açık
        stone:      katalog.json'dan bir taş dict'i
        boyut:      kullanıcının seçtiği boyut (None ise varsayılan)
    """
    return {
        "slot":     slot_index,
        "role":     SLOT_ROLES[slot_index],
        "stone_id": stone["id"],
        "ad":       stone["ad"],
        "hex":      stone["renk_hex"],
        "fiyat_m2": stone.get("fiyat_m2", 0.0),
        "boyut":    boyut or stone.get("varsayilan_boyut", ""),
    }


def stones_to_slots(stones: list[dict]) -> list[dict]:
    """
    Katalog taşlarını luminans sırasına göre otomatik slot'a atar.
    Kullanıcı kataloğu filtreden geçirip 1-3 taş seçtiğinde çağrılır.
    Döndürür: slots listesi (uzunluk = len(stones), max 3)
    """
    sorted_stones = sorted(stones, key=lambda s: luminans(s["renk_hex"]))
    return [make_slot(i, stone) for i, stone in enumerate(sorted_stones[:3])]


def slots_to_color_map(slots: list[dict]) -> dict[int, dict]:
    """
    Slots listesini pipeline'ın beklediği internal color_map formatına çevirir.
    Boş slotlar COLOR_MAP varsayılanlarıyla doldurulur.

    Döndürür: {0: {"name", "hex", "rgb", "role", "fiyat_m2", "boyut", "stone_id"}, ...}
    """
    result = {}
    for slot in slots:
        i   = slot["slot"]
        rgb = hex_to_rgb(slot["hex"])
        result[i] = {
            "name":     slot["ad"],
            "hex":      slot["hex"],
            "rgb":      rgb,
            "role":     slot["role"],
            "stone_id": slot.get("stone_id", ""),
            "fiyat_m2": slot.get("fiyat_m2", 0.0),
            "boyut":    slot.get("boyut", ""),
        }
    # Boş slotları doldur (örn: kullanıcı 2 slot atadıysa 3. slot demo rengi alır)
    for i in range(3):
        if i not in result:
            result[i] = {**COLOR_MAP[i], "role": SLOT_ROLES[i],
                         "stone_id": "", "fiyat_m2": 0.0, "boyut": ""}
    return result


# ─── Geriye dönük uyumluluk (generate_examples.py kullanıyor) ────────────────

def color_map_from_catalog(secili_taslar: list[dict]) -> dict[int, dict]:
    """
    Eski API — stones_to_slots + slots_to_color_map birleşimi.
    generate_examples.py ve paving_pipeline.py tarafından kullanılır.
    """
    if not secili_taslar:
        return COLOR_MAP
    slots = stones_to_slots(secili_taslar)
    return slots_to_color_map(slots)
