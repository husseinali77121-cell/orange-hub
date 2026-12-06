"""Every app spells the two branches differently. One function maps them all."""
from __future__ import annotations

LA_CITE = "La Cite"
DIAMOND = "Diamond"
BRANCHES = (LA_CITE, DIAMOND)
LABELS = {LA_CITE: "لاسيتيه", DIAMOND: "دايموند"}


def normalize(raw: object) -> str:
    """'Orange (La Cité)', 'La Cite', 'L', 'لاسيتي' -> 'La Cite'; 'D', 'دايموند' -> 'Diamond'; else ''."""
    s = str(raw or "").strip().lower()
    if not s:
        return ""
    if "diamond" in s or "دايموند" in s or s in {"d", "dia"}:
        return DIAMOND
    if "cit" in s or "سيتي" in s or "سيتيه" in s or s in {"l", "lc"}:
        return LA_CITE
    return ""
