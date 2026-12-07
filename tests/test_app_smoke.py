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


def _names(options):
    """Sidebar labels carry an icon in front ("🏠  لوحة النهارده"); the page name is after the two spaces."""
    return [o.split("  ", 1)[-1] for o in options]


def test_wrong_password_then_login_and_all_pages():
    at = _app().run()
    at.text_input[0].input("hussein"); at.text_input[1].input("bad"); at.button[0].click().run()
    assert any("غلط" in e.value for e in at.error)
    at.text_input[0].input("hussein"); at.text_input[1].input("pw"); at.button[0].click().run()
    assert not at.exception
    pages = _names(at.sidebar.radio[0].options)
    assert pages == ["لوحة النهارده", "مراجعة التقارير", "فحص تقرير", "طلبات الأطباء", "متابعة السكر", "قائمة الأسعار", "البرامج",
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
    assert _names(at.sidebar.radio[0].options) == ["طلب تحاليل", "طلباتي والنتايج", "تقريري الشهري"]
    for p in _names(at.sidebar.radio[0].options):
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


def test_quick_check_page():
    at = _app().run()
    at.text_input[0].input("hussein"); at.text_input[1].input("pw"); at.button[0].click().run()
    at.sidebar.radio[0].set_value("فحص تقرير").run()
    at.radio[0].set_value("M"); at.number_input[0].set_value(40)
    at.text_area[0].input("Hemoglobin 13.0 g/dL 12.0 - 15.5\nComment: all results are within normal limits").run()
    [b for b in at.button if "افحص" in b.label][0].click().run()
    assert not at.exception
    assert "رينج النوع التاني" in at.dataframe[0].value["النوع"].tolist()


def test_check_saved_on_report_blocks_silent_approval(monkeypatch):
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
    at.text_input[0].input("مريض"); at.text_input[1].input("9")
    at.multiselect[0].select("CBC")
    at.button[0].click().run()
    login("doc")
    [r for r in at.radio if r.label == "النوع"][0].set_value("M")
    at.text_area[0].input("Hemoglobin 13.0 g/dL 12.0 - 15.5").run()
    [b for b in at.button if "افحص" in b.label][0].click().run()
    [b for b in at.button if "احفظ نتيجة الفحص" in b.label][0].click().run()
    assert not at.exception
    saved = list(http.files.values())[0][0][0]
    assert saved["check"]["counts"]["error"] == 1
    [b for b in at.button if "اعتماد" in b.label][0].click().run()
    assert any("الفحص الفني لقى" in e.value for e in at.error)
    assert list(http.files.values())[0][0][0]["status"] == "pending_review"


def test_first_run_shows_setup_help_and_plain_password_login():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception
    assert any("data_repo" in c.value for c in at.code) and any("ناقص" in w.value for w in at.warning)
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["users"] = {"hussein": {"name": "حسين", "role": "admin", "password": "سر 123"}}
    at.secrets["data_repo"] = "o/orange-hub-data"
    at.run()
    at.text_input[0].input("Hussein"); at.text_input[1].input("سر 123"); at.button[0].click().run()
    assert not at.exception and at.sidebar.radio
    at.sidebar.radio[0].set_value("حالة الربط").run()
    assert not at.exception and any("github_token" in w.value for w in at.warning)
