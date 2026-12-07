"""Report review before delivery.

Every patient report goes through:  written -> reviewed (approved or returned) -> delivered.
Rules:
  * the reviewer must be a different person from the writer, and must have the reviewer or admin role;
  * a report cannot be marked delivered before it is approved;
  * a returned report needs a reason, goes back to the writer, and comes back to review after the fix;
  * a delivered report can be amended (with a reason): it goes back to review, and the old delivery stays in the history.
  * the technical check (hub/report_check.py) can be saved on a pending report. If it found red errors, approving
    needs a written note (the reviewer says they looked at them). With require_check=True, no approval without a
    check made after the last fix.
Every step is appended to `events` and nothing is ever deleted.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from .auth import User
from .branches import normalize

PENDING, RETURNED, APPROVED, DELIVERED = "pending_review", "returned", "approved", "delivered"
STATUS_AR = {PENDING: "مستني مراجعة", RETURNED: "راجع للتصحيح", APPROVED: "معتمد، جاهز للتسليم", DELIVERED: "اتسلّم"}
DELIVERY_METHODS = ("ورقي في الفرع", "واتساب", "إيميل", "للدكتور", "زيارة منزلية")


class ReportRuleError(ValueError):
    pass


def _ts(now: datetime) -> str:
    return now.replace(microsecond=0).isoformat()


def _event(rep: dict, user: User, action: str, now: datetime, note: str = "") -> None:
    rep.setdefault("events", []).append({"at": _ts(now), "by": user.username, "by_name": user.name,
                                         "action": action, "note": note.strip()})


def due_date(tests: list[str], prices: dict[str, dict], created: date) -> str:
    """Promise date = creation date + the longest 'result_days' of the tests (from the price list)."""
    days = max((int(prices.get(t, {}).get("result_days") or 1) for t in tests), default=1)
    return (created + timedelta(days=days)).isoformat()


def new_report(user: User, *, branch: str, patient_name: str, lab_no: str, tests: list[str],
               prices: dict[str, dict], now: datetime, note: str = "", phone: str = "",
               diabetic: str | None = None, order: dict | None = None) -> dict:
    """`order`: the doctor's portal order this report answers (its id and doctor are kept on the report)."""
    from .diabetes import DiabetesRuleError, check_answer
    branch = normalize(branch) or user.branch
    if not branch:
        raise ReportRuleError("اختار الفرع")
    if not user.sees(branch):
        raise ReportRuleError("مش مسموحلك تسجّل تقارير للفرع ده")
    if not patient_name.strip() or not lab_no.strip():
        raise ReportRuleError("اسم المريض ورقم المعمل لازم يتكتبوا")
    if not tests:
        raise ReportRuleError("اختار تحليل واحد على الأقل")
    try:
        diabetic = check_answer(tests, diabetic, phone)
    except DiabetesRuleError as e:
        raise ReportRuleError(str(e)) from e
    rep = {"id": uuid.uuid4().hex[:12], "created_at": _ts(now), "branch": branch,
           "patient_name": patient_name.strip(), "lab_no": lab_no.strip(), "tests": list(tests),
           "due": due_date(tests, prices, now.date()), "written_by": user.username,
           "written_by_name": user.name, "status": PENDING, "review": None, "delivery": None, "events": []}
    if phone.strip():
        rep["phone"] = phone.strip()
    if diabetic:
        rep["diabetic"] = diabetic
    if order:
        rep["order_id"] = order["id"]
        rep["doctor"] = order["doctor"]
        rep["doctor_name"] = order["doctor_name"]
    _event(rep, user, "written", now, note)
    return rep


def _need(rep: dict, *states: str) -> None:
    if rep["status"] not in states:
        raise ReportRuleError(f"التقرير حالته «{STATUS_AR.get(rep['status'], rep['status'])}»، الخطوة دي مش مسموحة دلوقتي")


def attach_check(rep: dict, user: User, now: datetime, summary: dict, age=None, sex: str | None = None) -> dict:
    """Saves the result of the technical check on the report (findings only, not the PDF)."""
    _need(rep, PENDING, RETURNED)
    counts = summary.get("counts", {})
    rep["check"] = {"at": _ts(now), "by": user.username, "by_name": user.name, "age": age, "sex": sex, **summary}
    _event(rep, user, "checked", now, f"🔴 {counts.get('error', 0)} · 🟡 {counts.get('warn', 0)}")
    return rep


def check_errors(rep: dict) -> int | None:
    """Red errors of the last check, or None when there is no valid check (never checked, or fixed since)."""
    chk = rep.get("check")
    if not chk or chk.get("stale"):
        return None
    return int(chk.get("counts", {}).get("error", 0))


def approve(rep: dict, user: User, now: datetime, note: str = "", require_check: bool = False) -> dict:
    _need(rep, PENDING)
    if not user.can_review:
        raise ReportRuleError("الاعتماد للمراجعين والمدير بس")
    if user.username == rep["written_by"]:
        raise ReportRuleError("مينفعش تعتمد تقرير انت اللي كاتبه، لازم حد تاني يراجعه")
    if not user.sees(rep["branch"]):
        raise ReportRuleError("التقرير ده من فرع تاني")
    errors = check_errors(rep)
    if errors is None and require_check:
        raise ReportRuleError("لازم الفحص الفني يتعمل ويتحفظ الأول (أو يتعاد بعد آخر تصحيح)")
    if errors and not note.strip():
        raise ReportRuleError(f"الفحص الفني لقى {errors} غلط 🔴. رجّعه للتصحيح، أو اكتب في الملاحظة إنك راجعتهم ومش غلط")
    rep["status"] = APPROVED
    rep["review"] = {"by": user.username, "by_name": user.name, "at": _ts(now), "result": "approved", "note": note.strip(),
                     "check_errors": errors}
    _event(rep, user, "approved", now, note)
    return rep


def send_back(rep: dict, user: User, now: datetime, reason: str) -> dict:
    _need(rep, PENDING)
    if not user.can_review:
        raise ReportRuleError("الرجوع للتصحيح للمراجعين والمدير بس")
    if user.username == rep["written_by"]:
        raise ReportRuleError("مينفعش تراجع تقرير انت اللي كاتبه")
    if not reason.strip():
        raise ReportRuleError("اكتب سبب الرجوع عشان اللي كتب التقرير يعرف يصلّح إيه")
    rep["status"] = RETURNED
    rep["review"] = {"by": user.username, "by_name": user.name, "at": _ts(now), "result": "returned", "note": reason.strip()}
    _event(rep, user, "returned", now, reason)
    return rep


def resubmit(rep: dict, user: User, now: datetime, note: str = "") -> dict:
    _need(rep, RETURNED)
    if user.username != rep["written_by"] and not user.is_admin:
        raise ReportRuleError("اللي كتب التقرير هو اللي يبعته تاني بعد التصحيح")
    rep["status"] = PENDING
    if rep.get("check"):
        rep["check"]["stale"] = True  # the report changed: the old check no longer counts
    _event(rep, user, "resubmitted", now, note)
    return rep


def deliver(rep: dict, user: User, now: datetime, method: str, to: str = "") -> dict:
    if rep["status"] in (PENDING, RETURNED):
        raise ReportRuleError("مينفعش يتسلّم قبل ما يتراجع ويتعتمد")
    _need(rep, APPROVED)
    if not user.sees(rep["branch"]):
        raise ReportRuleError("التقرير ده من فرع تاني")
    if method not in DELIVERY_METHODS:
        raise ReportRuleError("اختار طريقة التسليم")
    rep["status"] = DELIVERED
    rep["delivery"] = {"by": user.username, "by_name": user.name, "at": _ts(now), "method": method, "to": to.strip()}
    _event(rep, user, "delivered", now, f"{method} {to}".strip())
    return rep


def amend(rep: dict, user: User, now: datetime, reason: str) -> dict:
    _need(rep, DELIVERED, APPROVED)
    if not reason.strip():
        raise ReportRuleError("اكتب سبب تعديل التقرير")
    rep.setdefault("previous_deliveries", [])
    if rep.get("delivery"):
        rep["previous_deliveries"].append(rep["delivery"])
    rep["status"], rep["delivery"], rep["review"] = PENDING, None, None
    rep["amended"] = int(rep.get("amended", 0)) + 1
    if rep.get("check"):
        rep["check"]["stale"] = True
    _event(rep, user, "amended", now, reason)
    return rep


def is_late(rep: dict, today: date) -> bool:
    return rep["status"] != DELIVERED and rep.get("due", "9999") < today.isoformat()


def apply(reports: list[dict], rep_id: str, fn, *args, **kw) -> list[dict]:
    """Applies a rule function to one report inside a month list (used inside a GitHub read-modify-write)."""
    for r in reports:
        if r["id"] == rep_id:
            fn(r, *args, **kw)
            return reports
    raise ReportRuleError("التقرير مش موجود (ممكن يكون اتحذف من الملف يدوي)")


def month_path(created_at: str) -> str:
    return f"reports/{created_at[:7]}.json"
