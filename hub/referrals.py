"""Referring doctors and clinics portal.

Flow:
  1. The doctor (role "doctor") sends an order from the clinic: patient, phone, tests, the diabetes question.
  2. Lab staff receive it when the patient comes (or at a home visit) and type the Real Lab number:
     that creates a normal report in the review workflow, linked to the order.
  3. Once a second person approves the report, the doctor sees «النتيجة جاهزة» (and the PDF if the lab attached it).
  4. A monthly report counts each doctor's referrals.

Orders live in the hub data repo: orders/YYYY-MM.json (month of creation). Nothing is ever deleted.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime

from . import reports as R
from .auth import User
from .branches import normalize
from .diabetes import DiabetesRuleError, check_answer

SENT, RECEIVED, CANCELLED = "sent", "received", "cancelled"


class OrderRuleError(ValueError):
    pass


def _ts(now: datetime) -> str:
    return now.replace(microsecond=0).isoformat()


def month_path(created_at: str) -> str:
    return f"orders/{created_at[:7]}.json"


def new_order(doctor: User, *, patient_name: str, phone: str, age: str, tests: list[str], diabetic: str | None,
              branch: str = "", note: str = "", prices: dict[str, dict], now: datetime) -> dict:
    if not doctor.is_doctor and not doctor.is_admin:
        raise OrderRuleError("طلب التحاليل من البوابة للأطباء")
    if not patient_name.strip():
        raise OrderRuleError("اكتب اسم المريض")
    if not tests:
        raise OrderRuleError("اختار تحليل واحد على الأقل")
    unknown = [t for t in tests if t not in prices]
    if unknown:
        raise OrderRuleError("تحاليل مش في قائمة الأسعار: " + "، ".join(unknown))
    try:
        diabetic = check_answer(tests, diabetic, phone)
    except DiabetesRuleError as e:
        raise OrderRuleError(str(e)) from e
    return {"id": uuid.uuid4().hex[:12], "created_at": _ts(now), "doctor": doctor.username,
            "doctor_name": doctor.name, "clinic": doctor.clinic, "patient_name": patient_name.strip(),
            "phone": phone.strip(), "age": str(age or "").strip(), "tests": list(tests), "diabetic": diabetic,
            "branch": normalize(branch), "note": note.strip(), "status": SENT, "report_id": None,
            "report_month": None, "events": [{"at": _ts(now), "by": doctor.username, "action": "sent"}]}


def receive(order: dict, user: User, now: datetime, *, lab_no: str, branch: str, prices: dict[str, dict]) -> dict:
    """Lab staff got the sample. Returns the new report (status: pending review) and links it to the order.
    The app calls this on a copy, saves the report, then saves `link_report` on the stored order."""
    if user.is_doctor:
        raise OrderRuleError("الاستلام لفريق المعمل")
    if order["status"] != SENT:
        raise OrderRuleError("الطلب ده اتستلم أو اتلغى قبل كده")
    rep = R.new_report(user, branch=branch or order.get("branch", ""), patient_name=order["patient_name"],
                       lab_no=lab_no, tests=order["tests"], prices=prices, now=now,
                       note=f"تحويل من {order['doctor_name']}", phone=order.get("phone", ""),
                       diabetic=order.get("diabetic") or None, order=order)
    link_report(order, rep, user, now)
    return rep


def find_report_for_order(reports: list[dict], rep: dict) -> dict | None:
    """A report already saved for the same order (a retry after the order-link save failed, or a
    double click), or for the same lab number + branch + patient with no other order attached."""
    for r in reports or []:
        if rep.get("order_id") and r.get("order_id") == rep["order_id"]:
            return r
    for r in reports or []:
        if (r.get("lab_no") == rep.get("lab_no") and r.get("branch") == rep.get("branch")
                and r.get("patient_name") == rep.get("patient_name")
                and r.get("order_id") in (None, rep.get("order_id"))):
            return r
    return None


def add_report_once(reports: list[dict], rep: dict) -> tuple[list[dict], dict]:
    """Append `rep` unless the same order already has a report. Returns (reports, the report to link)."""
    found = find_report_for_order(reports, rep)
    if found is not None:
        return list(reports or []), found
    return list(reports or []) + [rep], rep


def link_report(order: dict, rep: dict, user: User, now: datetime) -> dict:
    if order["status"] != SENT:
        raise OrderRuleError("الطلب ده اتستلم أو اتلغى قبل كده")
    order["status"] = RECEIVED
    order["report_id"], order["report_month"] = rep["id"], rep["created_at"][:7]
    order["lab_no"], order["branch"] = rep["lab_no"], rep["branch"]
    order["events"].append({"at": _ts(now), "by": user.username, "action": "received", "lab_no": rep["lab_no"]})
    return order


def attach_pdf(order: dict, path: str, user: User, now: datetime) -> dict:
    order["pdf"] = path
    order["events"].append({"at": _ts(now), "by": user.username, "action": "pdf_attached"})
    return order


def mark_notified(order: dict, user: User, now: datetime) -> dict:
    order["notified_at"] = _ts(now)
    order["events"].append({"at": _ts(now), "by": user.username, "action": "doctor_notified"})
    return order


def cancel(order: dict, user: User, now: datetime, reason: str) -> dict:
    if order["status"] != SENT:
        raise OrderRuleError("الطلب اتستلم خلاص، مينفعش يتلغى")
    if user.is_doctor and user.username != order["doctor"]:
        raise OrderRuleError("ده مش طلبك")
    if not reason.strip():
        raise OrderRuleError("اكتب سبب الإلغاء")
    order["status"] = CANCELLED
    order["events"].append({"at": _ts(now), "by": user.username, "action": "cancelled", "note": reason.strip()})
    return order


def apply(orders: list[dict], order_id: str, fn, *args, **kw):
    for o in orders:
        if o["id"] == order_id:
            return orders, fn(o, *args, **kw)
    raise OrderRuleError("الطلب مش موجود")


def result_ready(rep: dict | None) -> bool:
    return bool(rep) and rep["status"] in (R.APPROVED, R.DELIVERED)


def doctor_status(order: dict, rep: dict | None) -> str:
    """What the doctor sees. The doctor never sees the internal review steps, only whether it is ready."""
    if order["status"] == CANCELLED:
        return "❌ اتلغى"
    if order["status"] == SENT:
        return "📨 اتبعت للمعمل، مستني المريض"
    if result_ready(rep):
        return "✅ النتيجة جاهزة"
    return "🧪 المعمل استلم العينة"


def visible_to(user: User, orders: list[dict]) -> list[dict]:
    if user.is_doctor:
        return [o for o in orders if o["doctor"] == user.username]
    return [o for o in orders if not o.get("branch") or user.sees(o["branch"])]


def monthly_summary(orders: list[dict], reports_by_id: dict[str, dict], prices: dict[str, dict],
                    month: str) -> list[dict]:
    """One row per doctor for orders created in `month` (YYYY-MM). Value = price-list prices (before discounts)."""
    rows: dict[str, dict] = defaultdict(lambda: {"orders": 0, "received": 0, "ready": 0, "cancelled": 0,
                                                 "tests": 0, "value": 0.0, "diabetic": 0, "hours": []})
    names = {}
    for o in orders:
        if not o["created_at"].startswith(month):
            continue
        r = rows[o["doctor"]]
        names[o["doctor"]] = (o["doctor_name"], o.get("clinic", ""))
        r["orders"] += 1
        if o["status"] == CANCELLED:
            r["cancelled"] += 1
            continue
        r["tests"] += len(o["tests"])
        r["value"] += sum(float(prices.get(t, {}).get("price") or 0) for t in o["tests"])
        r["diabetic"] += o.get("diabetic") == "نعم، مريض سكر"
        if o["status"] == RECEIVED:
            r["received"] += 1
            rep = reports_by_id.get(o.get("report_id") or "")
            if result_ready(rep):
                r["ready"] += 1
                start = datetime.fromisoformat(rep["created_at"])
                end = datetime.fromisoformat(rep["review"]["at"]) if rep.get("review") else start
                r["hours"].append((end - start).total_seconds() / 3600)
    out = []
    for doc, r in rows.items():
        hrs = r.pop("hours")
        out.append({"doctor": doc, "doctor_name": names[doc][0], "clinic": names[doc][1], **r,
                    "avg_hours_to_result": round(sum(hrs) / len(hrs), 1) if hrs else None})
    return sorted(out, key=lambda x: -x["orders"])


def ready_message(order: dict) -> str:
    """WhatsApp text the lab sends the doctor (no results inside: the doctor opens the portal)."""
    return (f"د. {order['doctor_name']}، نتيجة {order['patient_name']} ({', '.join(order['tests'])}) "
            "جاهزة ومعتمدة على بوابة أورانج. — Orange Lab")


def wa_link(phone: str, text: str) -> str:
    """wa.me link. Egyptian 01xxxxxxxxx -> 201xxxxxxxxx."""
    from urllib.parse import quote
    from .diabetes import phone_key
    d = phone_key(phone)
    if len(d) == 11 and d.startswith("01"):
        d = "2" + d
    return f"https://wa.me/{d}?text={quote(text)}" if d else ""
