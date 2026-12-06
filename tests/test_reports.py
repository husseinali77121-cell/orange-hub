from datetime import date, datetime

import pytest

from hub import reports as R
from hub.auth import User

NOW = datetime(2026, 12, 7, 10, 0)
writer = User("tech", "فني", "staff", "La Cite")
reviewer = User("doc", "دكتور", "reviewer", "")
other_branch = User("dia", "فني دايموند", "staff", "Diamond")
PR = {"CBC": {"result_days": 1}, "Anti CCP": {"result_days": 2}}


def make():
    return R.new_report(writer, branch="", patient_name="مريض", lab_no="123", tests=["CBC", "Anti CCP"], prices=PR, now=NOW)


def test_new_report_uses_writer_branch_and_longest_due():
    r = make()
    assert r["branch"] == "La Cite" and r["status"] == R.PENDING and r["due"] == "2026-12-09"
    assert r["events"][0]["action"] == "written"


def test_writer_cannot_approve_own_report_even_as_admin():
    admin = User("tech", "x", "admin", "")
    with pytest.raises(R.ReportRuleError):
        R.approve(make(), admin, NOW)


def test_staff_cannot_approve():
    with pytest.raises(R.ReportRuleError):
        R.approve(make(), User("x", "x", "staff", ""), NOW)


def test_cannot_deliver_before_approval():
    with pytest.raises(R.ReportRuleError):
        R.deliver(make(), writer, NOW, "واتساب")


def test_full_cycle_with_return_and_amend():
    r = make()
    with pytest.raises(R.ReportRuleError):
        R.send_back(r, reviewer, NOW, "  ")  # reason required
    R.send_back(r, reviewer, NOW, "وحدة الفيريتين غلط")
    assert r["status"] == R.RETURNED
    with pytest.raises(R.ReportRuleError):
        R.resubmit(r, other_branch, NOW)
    R.resubmit(r, writer, NOW, "اتصلحت")
    R.approve(r, reviewer, NOW)
    with pytest.raises(R.ReportRuleError):
        R.deliver(r, other_branch, NOW, "واتساب")  # other branch
    R.deliver(r, writer, NOW, "واتساب", "المريض")
    assert r["status"] == R.DELIVERED and not R.is_late(r, date(2026, 12, 20))
    R.amend(r, reviewer, NOW, "نتيجة اتعدلت")
    assert r["status"] == R.PENDING and r["amended"] == 1 and len(r["previous_deliveries"]) == 1
    assert [e["action"] for e in r["events"]] == ["written", "returned", "resubmitted", "approved", "delivered", "amended"]


def test_late_and_validation():
    r = make()
    assert R.is_late(r, date(2026, 12, 10)) and not R.is_late(r, date(2026, 12, 9))
    with pytest.raises(R.ReportRuleError):
        R.new_report(writer, branch="Diamond", patient_name="a", lab_no="1", tests=["CBC"], prices=PR, now=NOW)
    with pytest.raises(R.ReportRuleError):
        R.new_report(reviewer, branch="", patient_name="a", lab_no="1", tests=["CBC"], prices=PR, now=NOW)
    with pytest.raises(R.ReportRuleError):
        R.new_report(writer, branch="", patient_name="a", lab_no="1", tests=[], prices=PR, now=NOW)


def test_apply_and_month_path():
    r = make()
    lst = R.apply([r], r["id"], R.approve, reviewer, NOW)
    assert lst[0]["status"] == R.APPROVED
    assert R.month_path(r["created_at"]) == "reports/2026-12.json"
    with pytest.raises(R.ReportRuleError):
        R.apply([], "nope", R.approve, reviewer, NOW)
