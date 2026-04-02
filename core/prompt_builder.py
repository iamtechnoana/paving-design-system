"""
core/prompt_builder.py — SD Prompt Oluşturucu
==============================================
Seçili taşların prompt_keywords alanlarından
Stable Diffusion prompt_extra string'i üretir.
"""


def build_prompt_extra(slots: list) -> str:
    """
    Slot listesindeki taşların prompt_keywords değerlerini birleştirerek
    SD prompt'una eklenmek üzere bir string döndürür.

    Args:
        slots: app.py session_state["slots"] listesi.
               Her eleman: {"prompt_keywords": str, ...}

    Döndürür:
        Virgülle ayrılmış anahtar kelimeler (tekrarlar kaldırılır).
        Hiç keyword yoksa boş string.
    """
    seen  = set()
    parts = []
    for slot in slots:
        kw = slot.get("prompt_keywords", "").strip()
        if kw and kw not in seen:
            seen.add(kw)
            parts.append(kw)
    return ", ".join(parts)


def build_full_prompt(pattern_style: str, slots: list) -> str:
    """
    Desen stili + taş özellikleri birleşik tam SD promptu.

    Render API'nin kendi base prompt'una gerek kalmadan
    doğrudan prompt olarak kullanılabilir (opsiyonel).
    """
    style_label = pattern_style.replace("_", " ")
    extra       = build_prompt_extra(slots)

    prompt = (
        f"architectural outdoor paving, {style_label} stone pattern, "
        "photorealistic, high resolution, top perspective, "
        "professional architectural photography"
    )
    if extra:
        prompt += f", {extra}"
    return prompt
