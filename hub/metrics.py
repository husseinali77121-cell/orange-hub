"""Pure functions that turn each app's JSON into today's numbers. No Streamlit, no network: easy to test."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta

from .branches import normalize

OPEN_VISIT = {"مجدولة", "في الطريق"}
DONE_VISIT = "تمت"
CANCELLED_VISIT = "ملغية"


def _d(s) -> date | None:
    """Parses '2026-12-07', '2026-12-07T10:00', '07/12/2026', '12/2026', '2026-12'."""
    s = str(s or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3] or 1)
        if not m[3]:  # month only -> last day of month
            nxt = date(y + (mo == 12), mo % 12 + 1, 1)
            return nxt - timedelta(days=1)
        return date(y, mo, d)
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", s)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1]))
    m = re.match(r"^(\d{1,2})[/.-](\d{4})$", s)
    if m:
        y, mo = int(m[2]), int(m[1])
        return date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
    return None


def _num(x) -> float:
    try:
        return float(x or 0)
    except (TypeError, ValueError):
        return 0.0


def _in_branch(raw, branch: str | None) -> bool:
    return not branch or normalize(raw) == branch


# ── Home visits (HVMS) ──────────────────────────────────────────────────
def visits_summary(visits: list[dict], day: date, branch: str | None = None) -> dict:
    live = [v for v in visits if not v.get("deleted_at") and _in_branch(v.get("branch"), branch)]
    today = [v for v in live if _d(v.get("visit_date")) == day]
    tomorrow = [v for v in live if _d(v.get("visit_date")) == day + timedelta(days=1)
                and v.get("status") != CANCELLED_VISIT]
    overdue = [v for v in live if (_d(v.get("visit_date")) or day) < day and v.get("status") in OPEN_VISIT]
    not_cancelled = [v for v in today if v.get("status") != CANCELLED_VISIT]
    return {
        "today": len(not_cancelled),
        "done": sum(v.get("status") == DONE_VISIT for v in today),
        "cancelled": sum(v.get("status") == CANCELLED_VISIT for v in today),
        "tomorrow": len(tomorrow),
        "overdue_open": len(overdue),
        "expected_total": sum(_num(v.get("total_price")) for v in not_cancelled),
        "paid_today": sum(_num(v.get("paid_amount")) for v in live if _d(v.get("payment_date")) == day),
        "unpaid_done": sum(1 for v in live if v.get("status") == DONE_VISIT
                           and v.get("payment_status") not in ("مدفوع", "paid")
                           and _num(v.get("paid_amount")) < _num(v.get("total_price"))),
    }


# ── Price app events (quotes sent on WhatsApp, lost sales, ...) ──────────
def quotes_summary(events: list[dict], day: date, branch: str | None = None) -> dict:
    todays = [e for e in events if _d(e.get("ts")) == day and _in_branch(e.get("branch"), branch)]
    kinds = Counter(str(e.get("type") or "") for e in todays)
    sent = [e for e in todays if e.get("type") == "sent"]
    return {"quotes": kinds.get("quote", 0), "sent": len(sent), "lost": kinds.get("lost_sale", 0),
            "sent_value": sum(_num(e.get("total")) for e in sent), "by_type": dict(kinds)}


# ── QC (Westgard) ─────────────────────────────────────────────────────────
def qc_summary(records: list[dict], day: date, branch: str | None = None) -> dict:
    mine = [r for r in records if _in_branch(r.get("branch"), branch)]
    todays = [r for r in mine if _d(r.get("date")) == day]
    rejects = [r for r in todays if r.get("overall_status") == "reject"]
    open_rejects = [r for r in mine if r.get("overall_status") == "reject" and not (r.get("capa") or r.get("capa_note"))]
    return {
        "runs": len(todays),
        "rejects": len(rejects),
        "warnings": sum(r.get("overall_status") == "warning" for r in todays),
        "reject_tests": sorted({f"{r.get('test_name', '?')} ({r.get('control_name', r.get('level_id', ''))})" for r in rejects}),
        "open_rejects": len(open_rejects),
    }


# ── Inventory ─────────────────────────────────────────────────────────────
_BR = {"D": "Diamond", "L": "La Cite"}


def inventory_alerts(db: dict, day: date, branch: str | None = None, warn_days: int | None = None) -> dict:
    db = db or {}
    warn = int(warn_days or (db.get("settings") or {}).get("expiry_warn_days") or 60)
    items = {i.get("id"): i.get("name", i.get("id")) for i in db.get("items", []) if isinstance(i, dict)}
    latest: dict[str, dict] = {}
    for c in db.get("counts", []):
        if c.get("state") != "Final":
            continue
        key = c.get("group", "")
        if key not in latest or str(c.get("date")) > str(latest[key].get("date")):
            latest[key] = c
    expiring, expired = [], []
    for c in latest.values():
        for ln in c.get("lines", []):
            lb = _BR.get(str(ln.get("branch", "")).upper(), ln.get("branch", ""))
            if branch and normalize(lb) and normalize(lb) != branch:
                continue
            for qk, ek in (("active_qty", "active_exp"), ("stock_qty", "stock_exp")):
                exp = _d(ln.get(ek))
                if exp is None or not _num(ln.get(qk)):
                    continue
                row = {"item": items.get(ln.get("item_id"), ln.get("item_id")), "branch": lb, "exp": exp.isoformat(),
                       "days": (exp - day).days}
                if exp < day:
                    expired.append(row)
                elif exp <= day + timedelta(days=warn):
                    expiring.append(row)
    pos = db.get("purchase_orders", []) or []
    return {"expired": sorted(expired, key=lambda r: r["exp"]), "expiring": sorted(expiring, key=lambda r: r["exp"]),
            "draft_pos": sum(1 for p in pos if str(p.get("status", p.get("state", ""))).lower() == "draft"),
            "last_count": max((str(c.get("date")) for c in latest.values()), default="")}


def month_keys(day: date, back: int = 1) -> list[str]:
    """['2026-12', '2026-11'] for back=1."""
    out, y, m = [], day.year, day.month
    for _ in range(back + 1):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def now_cairo() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Cairo"))
    except Exception:  # pragma: no cover
        return datetime.utcnow() + timedelta(hours=2)
