"""Builds labs_price_list.py (the file the home-visit and price apps import) from data/prices.json.

Usage: python tools/build_labs_price_list.py OLD_labs_price_list.py OUT.py [--keep-profiles]

* Test names that already exist in the old file keep their old spelling exactly (the PDF sometimes cuts
  long names at a different place), so quick panels, offers and saved visits that point at a name keep working.
* --keep-profiles keeps the old file's "⭐ Profiles" block at the top (home-visit app only).
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def norm(s: str) -> str:
    return " ".join(str(s).split()).lower()


def load_old(path: str) -> dict:
    spec = importlib.util.spec_from_file_location("old_labs", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.LABS_DB


def old_name_for(name: str, cat: str, old_by_cat: dict[str, list[str]], used: set[str]) -> str:
    n = norm(name)
    cands = old_by_cat.get(cat, []) + [x for c, xs in old_by_cat.items() if c != cat for x in xs]
    for o in cands:  # same name (ignoring spaces/case)
        if norm(o) == n and o not in used:
            return o
    for o in cands:  # the old name is a cut version of the new one
        if len(norm(o)) >= 8 and n.startswith(norm(o)) and o not in used:
            return o
    return name


def profiles_block(old_src: str) -> list[str]:
    """The old file's "⭐ Profiles" block copied as text (keeps its comments)."""
    lines = old_src.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.strip().startswith("LABS_DB = {")) + 1
    end = next(i for i, ln in enumerate(lines[start:], start) if ln.strip().startswith('"') and "⭐" not in ln)
    return lines[start:end]


def build(old_db: dict, tests: list[dict], keep_profiles: bool, source: str, old_src: str = "") -> str:
    old_by_cat = {c: [t["name"] for t in ts] for c, ts in old_db.items() if not c.startswith("⭐")}
    cats: dict[str, list[dict]] = {}
    used: set[str] = set()
    for t in tests:
        name = old_name_for(t["name"], t["category"], old_by_cat, used)
        used.add(name)
        row = {"name": name, "price": int(t["price"]) if float(t["price"]).is_integer() else t["price"]}
        if t.get("result_days"):  # "0 Days" in the PDF = not given; the old file left the key out
            row["result_days"] = t["result_days"]
        if t.get("collection"):
            row["collection_notes"] = t["collection"]
        cats.setdefault(t["category"], []).append(row)
    L = ["# labs_price_list.py", "# " + "=" * 60, "#  قائمة الأسعار القابلة للتعديل",
         "#  يمكن استبدال هذا الملف عند مشاركة البرنامج مع زملاء آخرين",
         f"#  تم التحديث من {source}",
         "#  اتولّد من orange-hub/data/prices.json بـ tools/build_labs_price_list.py",
         "#  (الأسماء القديمة اتحفظت زي ما هي عشان الباقات والعروض المربوطة بالاسم)", "# " + "=" * 60, "",
         "LABS_DB = {"]
    if keep_profiles:
        L += profiles_block(old_src)
    for c in sorted(cats, key=str.lower):
        L.append(f"    {json.dumps(c, ensure_ascii=False)}: [")
        L += [f"        {json.dumps(t, ensure_ascii=False)}," for t in sorted(cats[c], key=lambda r: r['name'].lower())]
        L.append("    ],")
    L.append("}")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    old_path, out_path = sys.argv[1], sys.argv[2]
    data = json.load(open(os.path.join(HERE, "data", "prices.json"), encoding="utf-8"))
    src = open(old_path, encoding="utf-8").read()
    text = build(load_old(old_path), data["tests"], "--keep-profiles" in sys.argv, data["source"], src)
    open(out_path, "w", encoding="utf-8").write(text)
    print("wrote", out_path)
