"""End to end in the real app: doctor orders FBG + HbA1c -> must answer the diabetes question ->
staff receives with the Real Lab number -> another person approves -> doctor sees the result ready;
the diabetic patient lands in the follow-up list."""
import os

from streamlit.testing.v1 import AppTest

from hub.auth import hash_password

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def test_doctor_order_to_ready_result(monkeypatch):
    import streamlit as st
    import hub.github_store as gs
    from tests.test_prices_and_store import FakeHTTP
    st.cache_data.clear()
    http = FakeHTTP()
    monkeypatch.setattr(gs.requests, "Session", lambda: http)
    h = hash_password("pw", iterations=1000)
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["users"] = {
        "dr": {"name": "د. سامي", "role": "doctor", "clinic": "عيادة سامي", "phone": "01011112222", "password_hash": h},
        "tech": {"name": "فني", "role": "staff", "branch": "La Cite", "password_hash": h},
        "boss": {"name": "مراجع", "role": "reviewer", "password_hash": h}}
    at.secrets["github_token"] = "t"
    at.secrets["hub_data"] = {"repo": "o/orange-hub-data"}

    def login(u, page):
        if "user" in at.session_state:
            del at.session_state["user"]
        st.cache_data.clear()
        at.run()
        at.text_input[0].input(u); at.text_input[1].input("pw"); at.button[0].click().run()
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception

    def file(prefix):
        return next(v[0] for k, v in http.files.items() if k.startswith(prefix))

    login("dr", "طلب تحاليل")
    at.text_input[0].input("مريض سكر"); at.text_input[1].input("01099998888"); at.text_input[2].input("55")
    at.multiselect[0].set_value(["FBG", "HbA1C"])
    send = lambda: [b for b in at.button if "ابعت الطلب" in b.label][0].click().run()
    send()
    assert any("مريض سكر" in e.value for e in at.error)  # question not answered -> refused
    assert not http.files
    at.text_input[0].input("مريض سكر"); at.text_input[1].input("01099998888")
    at.multiselect[0].set_value(["FBG", "HbA1C"])
    [r for r in at.radio if "مريض سكر" in r.label][0].set_value("نعم، مريض سكر")
    send()
    assert not at.exception
    order = file("orders/")[0]
    assert order["status"] == "sent" and order["diabetic"] == "نعم، مريض سكر" and order["doctor"] == "dr"
    assert "01099998888" in file("followup/diabetes.json")["patients"]

    login("tech", "طلبات الأطباء")
    at.text_input[0].input("7788")
    [b for b in at.button if "استلمت" in b.label][0].click().run()
    assert not at.exception
    rep = file("reports/")[0]
    assert rep["order_id"] == order["id"] and rep["status"] == "pending_review" and rep["lab_no"] == "7788"
    assert file("orders/")[0]["status"] == "received"

    login("dr", "طلباتي والنتايج")
    assert any("استلم العينة" in m.value for m in at.markdown)

    login("boss", "مراجعة التقارير")
    [b for b in at.button if "اعتماد" in b.label][0].click().run()
    assert file("reports/")[0]["status"] == "approved"

    login("dr", "طلباتي والنتايج")
    assert any("النتيجة جاهزة" in m.value for m in at.markdown)

    login("boss", "طلبات الأطباء")
    [b for b in at.button if "اتبلّغ" in b.label][0].click().run()
    assert file("orders/")[0]["notified_at"]

    login("boss", "تقرير التحويلات الشهري")
    df = at.dataframe[0].value
    assert int(df["طلبات"][0]) == 1 and int(df["نتايج جاهزة"][0]) == 1 and float(df["القيمة بالأسعار (ج)"][0]) == 520
