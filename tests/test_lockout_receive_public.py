"""Dec 2026: login lockout survives a refresh, receiving a sample twice makes one report,
admin warning when the data repo is public."""
import copy
import os
from datetime import datetime

from streamlit.testing.v1 import AppTest

from hub import referrals as O
from hub.auth import FAIL_WINDOW, LoginGuard, hash_password, load_users
from hub.github_store import Repo

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")


def _users():
    return load_users({"hussein": {"role": "admin", "password_hash": hash_password("pw", iterations=1000)},
                       "tech": {"role": "staff", "password_hash": hash_password("pw2", iterations=1000)}})


# ---------------- lockout ----------------
def test_lockout_survives_a_new_session_on_the_same_store():
    t = [1000.0]
    store = {}
    for _ in range(5):          # each attempt from a "refreshed" page = a new guard on the shared store
        assert LoginGuard(store, now=lambda: t[0]).attempt(_users(), "hussein", "bad") is None
    g = LoginGuard(store, now=lambda: t[0])
    assert g.locked_for("Hussein") > 0
    assert g.attempt(_users(), "hussein", "pw") is None
    t[0] += 61
    assert LoginGuard(store, now=lambda: t[0]).attempt(_users(), "hussein", "pw").username == "hussein"


def test_lockout_is_per_username():
    store = {}
    g = LoginGuard(store, now=lambda: 1000.0)
    for _ in range(5):
        g.attempt(_users(), "hussein", "bad")
    assert g.locked_for("hussein") > 0 and g.locked_for("tech") == 0
    assert g.attempt(_users(), "tech", "pw2").username == "tech"


def test_old_failures_expire():
    t = [1000.0]
    store = {}
    g = LoginGuard(store, now=lambda: t[0])
    for _ in range(4):
        g.attempt(_users(), "hussein", "bad")
    t[0] += FAIL_WINDOW + 1
    g.attempt(_users(), "hussein", "bad")
    assert g.locked_for("hussein") == 0


def test_success_clears_failures():
    store = {}
    g = LoginGuard(store, now=lambda: 1000.0)
    for _ in range(4):
        g.attempt(_users(), "hussein", "bad")
    assert g.attempt(_users(), "hussein", "pw")
    g.attempt(_users(), "hussein", "bad")
    assert g.locked_for("hussein") == 0


# ---------------- idempotent receive ----------------
def _order():
    from hub.auth import User
    dr = User("dr", "د. سامي", "doctor", "")
    return O.new_order(dr, patient_name="مريض", phone="010", age="40", tests=["CBC"], diabetic=None,
                       branch="", note="", now=datetime(2026, 12, 1, 10, 0), prices={"CBC": {}})


def test_add_report_once_reuses_report_of_same_order():
    from hub.auth import User
    tech = User("tech", "فني", "staff", "")
    o = _order()
    rep1 = O.receive(copy.deepcopy(o), tech, datetime(2026, 12, 1, 11), lab_no="77", branch="La Cite", prices={})
    data, used = O.add_report_once([], rep1)
    rep2 = O.receive(copy.deepcopy(o), tech, datetime(2026, 12, 1, 11, 5), lab_no="77", branch="La Cite", prices={})
    data2, used2 = O.add_report_once(data, rep2)
    assert len(data2) == 1 and used2["id"] == rep1["id"]


def test_add_report_once_keeps_different_orders():
    from hub.auth import User
    tech = User("tech", "فني", "staff", "")
    a = O.receive(_order(), tech, datetime(2026, 12, 1, 11), lab_no="77", branch="La Cite", prices={})
    b = O.receive(_order(), tech, datetime(2026, 12, 1, 11), lab_no="78", branch="La Cite", prices={})
    data, _ = O.add_report_once([a], b)
    assert len(data) == 2


def test_receive_retry_after_failed_link_in_the_app(monkeypatch):
    import streamlit as st
    import hub.github_store as gs
    from tests.test_prices_and_store import FakeHTTP
    st.cache_data.clear()
    http = FakeHTTP()
    monkeypatch.setattr(gs.requests, "Session", lambda: http)
    h = hash_password("pw", iterations=1000)
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["users"] = {"dr": {"name": "د. سامي", "role": "doctor", "password_hash": h},
                           "tech": {"name": "فني", "role": "staff", "branch": "La Cite", "password_hash": h}}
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

    login("dr", "طلب تحاليل")
    at.text_input[0].input("مريض"); at.text_input[1].input("01099998888"); at.text_input[2].input("40")
    at.multiselect[0].set_value(["CBC"])
    [b for b in at.button if "ابعت الطلب" in b.label][0].click().run()
    order_path = next(k for k in http.files if k.startswith("orders/"))
    saved_order = copy.deepcopy(http.files[order_path])

    login("tech", "طلبات الأطباء")
    at.text_input[0].input("7788")
    [b for b in at.button if "استلمت" in b.label][0].click().run()
    report_path = next(k for k in http.files if k.startswith("reports/"))
    first_id = http.files[report_path][0][0]["id"]

    http.files[order_path] = saved_order          # as if the order-link save had failed
    login("tech", "طلبات الأطباء")
    at.text_input[0].input("7788")
    [b for b in at.button if "استلمت" in b.label][0].click().run()
    assert not at.exception
    reps = http.files[report_path][0]
    assert len(reps) == 1 and reps[0]["id"] == first_id
    order = http.files[order_path][0][0]
    assert order["status"] == "received" and order["report_id"] == first_id


# ---------------- public data repo warning ----------------
class _Resp:
    def __init__(self, code, data=None):
        self.status_code, self._d = code, data

    def json(self):
        return self._d


class _Meta:
    def __init__(self, resp):
        self.resp = resp

    def get(self, url, headers=None, params=None, timeout=None):
        if isinstance(self.resp, Exception):
            raise self.resp
        return self.resp


def test_is_public_reads_private_flag_and_never_raises():
    assert Repo("t", "o/r", session=_Meta(_Resp(200, {"private": False}))).is_public() is True
    assert Repo("t", "o/r", session=_Meta(_Resp(200, {"private": True}))).is_public() is False
    assert Repo("t", "o/r", session=_Meta(_Resp(404, {}))).is_public() is None
    assert Repo("t", "o/r", session=_Meta(OSError("offline"))).is_public() is None


def _app_with_repo_visibility(monkeypatch, private, role):
    import streamlit as st
    import hub.github_store as gs
    from tests.test_prices_and_store import FakeHTTP

    class HTTP(FakeHTTP):
        def get(self, url, headers=None, params=None, timeout=None):
            if url.endswith("/repos/o/orange-hub-data"):
                return _Resp(200, {"private": private})
            return super().get(url, headers, params, timeout)
    monkeypatch.setattr(gs.requests, "Session", lambda: HTTP())
    st.cache_data.clear()
    at = AppTest.from_file(APP, default_timeout=30)
    at.secrets["users"] = {"u": {"name": "x", "role": role, "password_hash": hash_password("pw", iterations=1000)}}
    at.secrets["github_token"] = "t"
    at.secrets["data_repo"] = "o/orange-hub-data"
    at.run()
    at.text_input[0].input("u"); at.text_input[1].input("pw"); at.button[0].click().run()
    assert not at.exception
    return any("Public" in e.value for e in at.error)


def test_admin_warned_when_data_repo_public(monkeypatch):
    assert _app_with_repo_visibility(monkeypatch, False, "admin")


def test_no_warning_when_private_or_not_admin(monkeypatch):
    assert not _app_with_repo_visibility(monkeypatch, True, "admin")
    assert not _app_with_repo_visibility(monkeypatch, False, "staff")
