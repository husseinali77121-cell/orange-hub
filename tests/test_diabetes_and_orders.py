from datetime import date, datetime

import pytest

from hub import diabetes as D
from hub import referrals as O
from hub import reports as R
from hub.auth import User, load_users

NOW = datetime(2026, 12, 7, 10, 0)
dr = User("dr", "د. سامي", "doctor", "", "01011112222", "عيادة سامي")
dr2 = User("dr2", "د. منى", "doctor", "")
tech = User("tech", "فني", "staff", "La Cite")
PR = {"FBG": {"price": 120, "result_days": 1}, "HbA1C": {"price": 400, "result_days": 1}, "CBC": {"price": 400}}


def test_question_required_only_with_sugar_tests():
    assert D.check_answer(["CBC"], None) == ""
    for t in ("FBG", "PPBG", "HbA1C"):
        with pytest.raises(D.DiabetesRuleError):
            D.check_answer(["CBC", t], None)
    assert D.check_answer(["FBG"], D.NO) == D.NO
    with pytest.raises(D.DiabetesRuleError):  # a «yes» needs a phone for the follow-up
        D.check_answer(["FBG"], D.YES, "")
    assert D.check_answer(["FBG"], D.YES, "01099998888") == D.YES


def test_report_form_enforces_question():
    with pytest.raises(R.ReportRuleError):
        R.new_report(tech, branch="", patient_name="x", lab_no="1", tests=["HbA1C"], prices=PR, now=NOW)
    rep = R.new_report(tech, branch="", patient_name="x", lab_no="1", tests=["HbA1C"], prices=PR, now=NOW,
                       diabetic=D.UNKNOWN)
    assert rep["diabetic"] == D.UNKNOWN


def test_phone_key():
    assert D.phone_key("+20 101-234 5678") == D.phone_key("01012345678") == D.phone_key("1012345678") == "01012345678"
    assert D.phone_key("+31657579147") == "31657579147"


def test_register_readings_and_due():
    data = D.register(None, name="أ", phone="+201099998888", doctor="د. سامي", source="s", ref="o1", now=NOW)
    data = D.register(data, name="أ", phone="01099998888", source="s", ref="o1", now=NOW)  # same ref twice
    p = data["patients"]["01099998888"]
    assert len(p["sources"]) == 1 and D.next_due(p) == date(2027, 3, 7)
    with pytest.raises(D.DiabetesRuleError):
        D.add_reading(data, "01099998888", day=date(2026, 12, 7), by="t")
    with pytest.raises(D.DiabetesRuleError):
        D.add_reading(data, "01099998888", day=date(2026, 12, 7), by="t", hba1c="72")
    D.add_reading(data, "01099998888", day=date(2026, 12, 1), by="t", fbg="150", hba1c="7.5")
    assert D.last(p, "hba1c") == (7.5, "2026-12-01") and D.flag("hba1c", 7.5) == "🟠" and D.flag("fbg", 150) == "🟠"
    assert D.due_list(data, date(2027, 2, 20)) == []
    due = D.due_list(data, date(2027, 3, 5))
    assert due[0]["due"] == "2027-03-01" and due[0]["late_days"] == 4
    D.add_reading(data, "01099998888", day=date(2027, 3, 1), by="t", fbg="130")  # sugar only -> 30 days
    assert D.next_due(p) == date(2027, 3, 31)
    only_fbg = D.register(None, name="ب", phone="01055556666", source="s", ref="o2", now=NOW, tests=["FBG"])
    assert D.next_due(only_fbg["patients"]["01055556666"]) == date(2027, 1, 6)
    D.stop(data, "01099998888", "بيتابع بره", "t", NOW)
    assert D.due_list(data, date(2027, 4, 5)) == []


def test_order_rules_and_monthly_summary():
    with pytest.raises(O.OrderRuleError):
        O.new_order(tech, patient_name="x", phone="", age="", tests=["CBC"], diabetic=None, prices=PR, now=NOW)
    with pytest.raises(O.OrderRuleError):
        O.new_order(dr, patient_name="x", phone="", age="", tests=["FBG"], diabetic=None, prices=PR, now=NOW)
    o = O.new_order(dr, patient_name="x", phone="01099998888", age="50", tests=["FBG", "HbA1C"], diabetic=D.YES,
                    prices=PR, now=NOW)
    o2 = O.new_order(dr2, patient_name="y", phone="", age="", tests=["CBC"], diabetic=None, prices=PR, now=NOW)
    assert O.visible_to(dr, [o, o2]) == [o]
    with pytest.raises(O.OrderRuleError):
        O.receive(o, dr, NOW, lab_no="1", branch="", prices=PR)  # doctors don't receive
    with pytest.raises(O.OrderRuleError):
        O.cancel(o2, dr, NOW, "x")  # not his order
    O.cancel(o2, dr2, NOW, "المريض مجاش")
    rep = O.receive(o, tech, NOW, lab_no="77", branch="", prices=PR)
    assert rep["order_id"] == o["id"] and rep["diabetic"] == D.YES and o["status"] == O.RECEIVED
    assert O.doctor_status(o, rep).startswith("🧪")
    R.approve(rep, User("boss", "م", "reviewer", ""), datetime(2026, 12, 7, 13, 0))
    assert O.doctor_status(o, rep).startswith("✅")
    rows = O.monthly_summary([o, o2], {rep["id"]: rep}, PR, "2026-12")
    a = next(r for r in rows if r["doctor"] == "dr")
    assert (a["orders"], a["ready"], a["value"], a["diabetic"], a["avg_hours_to_result"]) == (1, 1, 520, 1, 3.0)
    assert next(r for r in rows if r["doctor"] == "dr2")["cancelled"] == 1
    assert O.wa_link("01011112222", "hi").startswith("https://wa.me/201011112222?text=")


def test_doctor_role_loads_phone_and_clinic():
    u = load_users({"dr": {"role": "doctor", "phone": "010", "clinic": "عيادة"}})["dr"][0]
    assert u.is_doctor and not u.can_review and u.clinic == "عيادة"
