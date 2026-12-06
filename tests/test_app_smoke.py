"""Runs the real Streamlit app headless: login, then every page, with no data sources connected."""
import os

from streamlit.testing.v1 import AppTest

from hub.auth import hash_password

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def _app():
    import streamlit as st
    st.cache_data.clear()  # cached results from an earlier test would leak in
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["users"] = {"hussein": {"name": "حسين", "role": "admin", "password_hash": hash_password("pw", iterations=1000)}}
    at.secrets["apps"] = [{"name": "الزيارات المنزلية", "url": "https://example.com", "icon": "🏠"}]
    return at


def test_wrong_password_then_login_and_all_pages():
    at = _app().run()
    at.text_input[0].input("hussein"); at.text_input[1].input("bad"); at.button[0].click().run()
    assert any("غلط" in e.value for e in at.error)
    at.text_input[0].input("hussein"); at.text_input[1].input("pw"); at.button[0].click().run()
    assert not at.exception
    pages = at.sidebar.radio[0].options
    assert pages == ["لوحة النهارده", "مراجعة التقارير", "طلبات الأطباء", "متابعة السكر", "قائمة الأسعار", "البرامج",
                     "تقرير التحويلات الشهري", "حالة الربط"]
    for p in pages:
        at.sidebar.radio[0].set_value(p).run()
        assert not at.exception, p
    at.sidebar.radio[0].set_value("قائمة الأسعار").run()
    at.text_input[0].input("cbc").run()
    assert not at.exception and len(at.dataframe[0].value) >= 1


def test_doctor_sees_only_portal_pages():
    at = _app()
    at.secrets["users"] = {"dr": {"name": "د. سامي", "role": "doctor", "clinic": "عيادة سامي",
                                  "password_hash": hash_password("pw", iterations=1000)}}
    at.run()
    at.text_input[0].input("dr"); at.text_input[1].input("pw"); at.button[0].click().run()
    assert at.sidebar.radio[0].options == ["طلب تحاليل", "طلباتي والنتايج", "تقريري الشهري"]
    for p in at.sidebar.radio[0].options:
        at.sidebar.radio[0].set_value(p).run()
        assert not at.exception, p


def test_report_review_flow_in_the_app(monkeypatch):
    import hub.github_store as gs
    from tests.test_prices_and_store import FakeHTTP
    http = FakeHTTP()
    monkeypatch.setattr(gs.requests, "Session", lambda: http)
    at = _app()
    h = hash_password("pw", iterations=1000)
    at.secrets["users"] = {"tech": {"name": "فني", "role": "staff", "branch": "La Cite", "password_hash": h},
                           "doc": {"name": "دكتور", "role": "reviewer", "password_hash": h}}
    at.secrets["github_token"] = "t"
    at.secrets["hub_data"] = {"repo": "o/orange-hub-data"}

    def login(u):
        if "user" in at.session_state:
            del at.session_state["user"]
        at.run()
        at.text_input[0].input(u); at.text_input[1].input("pw"); at.button[0].click().run()
        at.sidebar.radio[0].set_value("مراجعة التقارير").run()

    login("tech")
    form_inputs = [t for t in at.text_input]
    form_inputs[0].input("مريض تجربة"); form_inputs[1].input("555")
    at.multiselect[0].select("CBC")
    at.button[0].click().run()
    assert not at.exception
    saved = list(http.files.values())[0][0]
    assert saved[0]["status"] == "pending_review" and saved[0]["written_by"] == "tech"

    login("doc")
    approve = [b for b in at.button if "اعتماد" in b.label][0]
    approve.click().run()
    assert not at.exception
    saved = list(http.files.values())[0][0]
    assert saved[0]["status"] == "approved" and saved[0]["review"]["by"] == "doc"
