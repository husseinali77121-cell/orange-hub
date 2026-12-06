"""The single price list (data/prices.json, built from the PDF of 6-12-2026 by tools/parse_price_pdf.py)."""
from __future__ import annotations

import json
import os

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "prices.json")


def load(path: str = PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def by_name(data: dict) -> dict[str, dict]:
    """name -> test row. When a name repeats (the PDF cuts long names), the first one wins."""
    out: dict[str, dict] = {}
    for t in data.get("tests", []):
        out.setdefault(t["name"], t)
    return out


def search(data: dict, q: str, category: str = "") -> list[dict]:
    words = [w for w in q.lower().split() if w]
    rows = data.get("tests", [])
    if category:
        rows = [t for t in rows if t.get("category") == category]
    return [t for t in rows if all(w in (t["name"] + " " + t.get("category", "")).lower() for w in words)]
