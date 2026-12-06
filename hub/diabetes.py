"""Diabetes follow-up.

Rule (from Hussein): any patient who has FBG, 2hPP (PPBG in the price list) or HbA1c must be asked
«هل المريض مريض سكر؟». A «yes» puts the patient in the follow-up list, so the lab can call them
for their next HbA1c.

The list lives in one file in the hub data repo: followup/diabetes.json
    {"patients": {"<phone digits>": {name, phone, doctor, branch, first_seen, sources: [...], readings: [...]}}}
Nothing is ever deleted; a patient can be marked "stopped" with a reason.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

# Names exactly as they are in data/prices.json (PPBG = 2 hours post-prandial).
GLYCEMIC_TESTS = ("FBG", "PPBG", "HbA1C")
YES, NO, UNKNOWN = "نعم، مريض سكر", "لا", "مش عارف"
ANSWERS = (YES, NO, UNKNOWN)
PATH = "followup/diabetes.json"
# Same rule as the home-visit program: back in 90 days after an HbA1c, 30 days after FBG / 2hPP only.
HBA1C_EVERY_DAYS = 90
SUGAR_ONLY_EVERY_DAYS = 30
# Diagnostic cut-offs (ADA): FBG >= 126 mg/dl, 2hPP >= 200 mg/dl, HbA1c >= 6.5 %.
HIGH = {"fbg": 126.0, "pp": 200.0, "hba1c": 6.5}
HBA1C_TARGET = 7.0  # usual target for a known diabetic


class DiabetesRuleError(ValueError):
    pass


def needs_question(tests) -> bool:
    return any(t in GLYCEMIC_TESTS for t in tests or [])


def check_answer(tests, answer, phone: str = "") -> str:
    """Returns the answer to store ('' when the question does not apply). Raises when it is missing."""
    if not needs_question(tests):
        return answer if answer in ANSWERS else ""
    if answer not in ANSWERS:
        raise DiabetesRuleError("فيه تحليل سكر (FBG / 2hPP / HbA1c): لازم تجاوب «هل المريض مريض سكر؟»")
    if answer == YES and len(phone_key(phone)) < 8:
        raise DiabetesRuleError("مريض السكر هيدخل المتابعة: اكتب رقم تليفونه")
    return answer


def phone_key(phone: str) -> str:
    """'+20 101-234 5678' and '01012345678' -> '01012345678' (Egyptian numbers); other countries keep their digits."""
    d = re.sub(r"\D", "", str(phone or ""))
    if d.startswith("0020"):
        d = d[4:]
    if d.startswith("20") and len(d) == 12:
        d = d[2:]
    if len(d) == 10 and d.startswith("1"):
        d = "0" + d
    return d


def interval_days(tests) -> int:
    return HBA1C_EVERY_DAYS if "HbA1C" in (tests or []) else SUGAR_ONLY_EVERY_DAYS


def register(data: dict | None, *, name: str, phone: str, doctor: str = "", branch: str = "",
             source: str, ref: str, now: datetime, tests=None) -> dict:
    """Adds the patient (or just one more source line if they are already there). Safe to call twice."""
    data = data or {}
    pts = data.setdefault("patients", {})
    key = phone_key(phone)
    if not key:
        raise DiabetesRuleError("مفيش رقم تليفون للمريض")
    p = pts.setdefault(key, {"name": name.strip(), "phone": key, "doctor": doctor, "branch": branch,
                             "first_seen": now.date().isoformat(), "sources": [], "readings": [], "active": True,
                             "first_due": (now.date() + timedelta(days=interval_days(tests or ["HbA1C"]))).isoformat()})
    if doctor and not p.get("doctor"):
        p["doctor"] = doctor
    if not any(s.get("ref") == ref for s in p["sources"]):
        p["sources"].append({"at": now.replace(microsecond=0).isoformat(), "source": source, "ref": ref})
    return data


def _num(x):
    if x in (None, ""):
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        raise DiabetesRuleError(f"«{x}» مش رقم")
    if v <= 0:
        raise DiabetesRuleError("القيمة لازم تبقى أكبر من صفر")
    return v


def add_reading(data: dict, phone: str, *, day: date, by: str, fbg=None, pp=None, hba1c=None) -> dict:
    p = (data or {}).get("patients", {}).get(phone_key(phone))
    if not p:
        raise DiabetesRuleError("المريض ده مش في المتابعة")
    vals = {"fbg": _num(fbg), "pp": _num(pp), "hba1c": _num(hba1c)}
    if all(v is None for v in vals.values()):
        raise DiabetesRuleError("اكتب قيمة واحدة على الأقل")
    if vals["hba1c"] is not None and vals["hba1c"] > 20:
        raise DiabetesRuleError("HbA1c بالـ % (مثلاً 7.2)")
    p["readings"].append({"date": day.isoformat(), "by": by, **vals})
    p["readings"].sort(key=lambda r: r["date"])
    return data


def stop(data: dict, phone: str, reason: str, by: str, now: datetime) -> dict:
    p = (data or {}).get("patients", {}).get(phone_key(phone))
    if not p:
        raise DiabetesRuleError("المريض ده مش في المتابعة")
    if not reason.strip():
        raise DiabetesRuleError("اكتب سبب إيقاف المتابعة")
    p["active"] = False
    p["stopped"] = {"at": now.replace(microsecond=0).isoformat(), "by": by, "reason": reason.strip()}
    return data


def last(p: dict, field: str):
    for r in reversed(p.get("readings", [])):
        if r.get(field) is not None:
            return r[field], r["date"]
    return None, None


def next_due(p: dict) -> date:
    """Next check: 90 days after a reading with HbA1c, 30 after a FBG / 2hPP-only reading,
    else the due date set when the patient joined (by the tests of that visit)."""
    if p.get("readings"):
        r = p["readings"][-1]
        days = HBA1C_EVERY_DAYS if r.get("hba1c") is not None else SUGAR_ONLY_EVERY_DAYS
        return date.fromisoformat(r["date"]) + timedelta(days=days)
    if p.get("first_due"):
        return date.fromisoformat(p["first_due"])
    return date.fromisoformat(p["first_seen"]) + timedelta(days=HBA1C_EVERY_DAYS)


def flag(field: str, v) -> str:
    if v is None:
        return ""
    if field == "hba1c":
        return "🔴" if v >= 9 else ("🟠" if v >= HBA1C_TARGET else "🟢")
    return "🟠" if v >= HIGH[field] else "🟢"


def due_list(data: dict | None, today: date, within_days: int = 7) -> list[dict]:
    """Active patients whose next HbA1c is due within `within_days` or already late, latest-first."""
    out = []
    for p in (data or {}).get("patients", {}).values():
        if not p.get("active", True):
            continue
        due = next_due(p)
        if due <= today + timedelta(days=within_days):
            out.append({**p, "due": due.isoformat(), "late_days": max(0, (today - due).days)})
    return sorted(out, key=lambda r: r["due"])


def whatsapp_text(p: dict) -> str:
    return (f"أهلاً {p['name']} 🌸\nمعمل أورانج بيطمن عليك. معاد تحليل السكر التراكمي (HbA1c) بتاعك جه، "
            "ولو تحب نحجزلك زيارة منزلية أو تعدّي على الفرع، ابعتلنا هنا.")
