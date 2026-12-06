"""Orange Hub: one login + today's numbers for both branches + report review before delivery."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from hub import prices as P
from hub import reports as R
from hub.auth import LoginGuard, User, load_users
from hub.branches import BRANCHES, LABELS
from hub.github_store import GitHubError, Repo
from hub.metrics import inventory_alerts, month_keys, now_cairo, qc_summary, quotes_summary, visits_summary
from hub import sources as S

st.set_page_config(page_title="Orange Hub", page_icon="🟠", layout="wide")
st.markdown("""<style>
html, body, [class*="css"], .stMarkdown, .stTextInput, .stSelectbox {direction: rtl; text-align: right;}
[data-testid="stMetricValue"] {direction: ltr;}
</style>""", unsafe_allow_html=True)


def sec(key, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:  # no secrets file at all
        return default


TOKEN = sec("github_token", "")
SOURCES = dict(sec("sources", {}) or {})


# ── Login ───────────────────────────────────────────────────────────────
def login() -> User | None:
    if st.session_state.get("user"):
        return st.session_state["user"]
    users = load_users(dict(sec("users", {}) or {}))
    st.title("🟠 Orange Hub")
    if not users:
        st.error("مفيش مستخدمين في الـ Secrets. شوف README، جزء «المستخدمين».")
        return None
    guard = LoginGuard(st.session_state.setdefault("_login", {}))
    with st.form("login"):
        u = st.text_input("اسم المستخدم")
        p = st.text_input("كلمة السر", type="password")
        ok = st.form_submit_button("دخول", type="primary")
    if guard.locked_for():
        st.error(f"محاولات كتير غلط. استنى {guard.locked_for()} ثانية.")
    elif ok:
        user = guard.attempt(users, u, p)
        if user:
            st.session_state["user"] = user
            st.rerun()
        st.error("اسم المستخدم أو كلمة السر غلط.")
    return None


# ── Data (cached 5 minutes) ─────────────────────────────────────────────
@st.cache_data(ttl=300, show_spinner=False)
def _load(kind: str, day: date):
    cfg = dict(SOURCES.get(kind, {}))
    if not cfg.get("repo"):
        return None, "مش متوصل (مفيش repo في الـ Secrets)"
    try:
        if kind == "visits":
            return S.load_visits(cfg, day, TOKEN), ""
        if kind == "quotes":
            return S.load_quote_events(cfg, day, TOKEN), ""
        if kind == "qc":
            return S.load_qc_records(cfg, day, TOKEN), ""
        if kind == "inventory":
            return S.load_inventory(cfg, TOKEN), ""
    except GitHubError as e:
        return None, str(e)
    return None, "نوع غير معروف"


@st.cache_data(show_spinner=False)
def price_data():
    data = P.load()
    return data, P.by_name(data)


def reports_repo() -> Repo | None:
    cfg = dict(sec("hub_data", {}) or {})
    if not cfg.get("repo"):
        return None
    return Repo(cfg.get("token") or TOKEN, cfg["repo"], cfg.get("branch", "main"))


@st.cache_data(ttl=60, show_spinner=False)
def _reports(months: tuple[str, ...]):
    repo = reports_repo()
    if not repo:
        return None, "مكان حفظ التقارير مش متحدد (hub_data في الـ Secrets)"
    out = []
    try:
        for m in months:
            data, _ = repo.read(f"reports/{m}.json", [])
            out += data or []
    except GitHubError as e:
        return None, str(e)
    return out, ""


# ── Pages ───────────────────────────────────────────────────────────────
def page_today(user: User, today: date):
    st.header(f"لوحة النهارده · {today:%d-%m-%Y}")
    if st.button("🔄 تحديث الأرقام"):
        _load.clear(); _reports.clear()
    visits, ev = _load("visits", today)
    quotes, eq = _load("quotes", today)
    qc, eqc = _load("qc", today)
    inv, ei = _load("inventory", today)
    reps, er = _reports(tuple(month_keys(today, 1)))
    branches = [b for b in BRANCHES if user.sees(b)]
    cols = st.columns(len(branches))
    for col, b in zip(cols, branches):
        with col:
            st.subheader(f"فرع {LABELS[b]}")
            st.markdown("**📋 مراجعة التقارير**")
            if reps is None:
                st.caption(er)
            else:
                mine = [r for r in reps if r["branch"] == b]
                c1, c2, c3 = st.columns(3)
                c1.metric("مستني مراجعة", sum(r["status"] == R.PENDING for r in mine))
                c2.metric("جاهز للتسليم", sum(r["status"] == R.APPROVED for r in mine))
                c3.metric("متأخر عن ميعاده", sum(R.is_late(r, today) for r in mine))
            st.markdown("**🏠 الزيارات المنزلية**")
            if visits is None:
                st.caption(ev)
            else:
                s = visits_summary(visits, today, b)
                c1, c2, c3 = st.columns(3)
                c1.metric("زيارات النهارده", s["today"], f"{s['done']} تمت")
                c2.metric("بكرة", s["tomorrow"])
                c3.metric("فات ميعادها ومفتوحة", s["overdue_open"])
                st.caption(f"المتوقع النهارده {s['expected_total']:,.0f} ج · اتحصّل {s['paid_today']:,.0f} ج · "
                           f"زيارات تمت ومش مدفوعة: {s['unpaid_done']}")
            st.markdown("**💬 عروض الأسعار**")
            if quotes is None:
                st.caption(eq)
            else:
                s = quotes_summary(quotes, today, b)
                c1, c2, c3 = st.columns(3)
                c1.metric("عروض اتعملت", s["quotes"])
                c2.metric("اتبعتت", s["sent"], f"{s['sent_value']:,.0f} ج")
                c3.metric("بيعة ضاعت", s["lost"])
            st.markdown("**🧪 QC**")
            if qc is None:
                st.caption(eqc)
            else:
                s = qc_summary(qc, today, b)
                c1, c2, c3 = st.columns(3)
                c1.metric("Runs النهارده", s["runs"])
                c2.metric("Reject", s["rejects"])
                c3.metric("Reject من غير CAPA", s["open_rejects"])
                if s["reject_tests"]:
                    st.error("Reject: " + "، ".join(s["reject_tests"]))
            st.markdown("**📦 المخزن**")
            if inv is None:
                st.caption(ei)
            else:
                s = inventory_alerts(inv, today, b)
                c1, c2 = st.columns(2)
                c1.metric("منتهي الصلاحية", len(s["expired"]))
                c2.metric("هيخلص قريب", len(s["expiring"]))
                if s["expired"] or s["expiring"]:
                    with st.expander("التفاصيل"):
                        st.dataframe(pd.DataFrame(s["expired"] + s["expiring"]), hide_index=True)
                st.caption(f"آخر جرد نهائي: {s['last_count'] or '—'}")


def _save_new(rep: dict):
    repo = reports_repo()
    repo.update(R.month_path(rep["created_at"]), lambda data: (data or []) + [rep],
                f"report {rep['lab_no']}: written", [])


def _act(rep: dict, fn, *args, **kw):
    repo = reports_repo()
    repo.update(R.month_path(rep["created_at"]), lambda data: R.apply(data or [], rep["id"], fn, *args, **kw),
                f"report {rep['lab_no']}: {fn.__name__}", [])


def _run(action, ok_msg):
    try:
        action()
    except (R.ReportRuleError, GitHubError) as e:
        st.error(str(e))
        return
    _reports.clear()
    st.success(ok_msg)
    st.rerun()


def _card(rep: dict, today: date):
    late = " · ⏰ متأخر" if R.is_late(rep, today) else ""
    st.markdown(f"**{rep['patient_name']}** · رقم {rep['lab_no']} · {LABELS.get(rep['branch'], rep['branch'])}{late}")
    st.caption(f"{', '.join(rep['tests'])} · كتبه {rep['written_by_name']} · الميعاد {rep['due']}"
               + (f" · اتعدّل {rep['amended']} مرة" if rep.get("amended") else ""))
    if rep.get("review") and rep["status"] == R.RETURNED:
        st.warning(f"رجّعه {rep['review']['by_name']}: {rep['review']['note']}")


def page_reports(user: User, today: date):
    st.header("📋 مراجعة التقارير قبل التسليم")
    if not reports_repo():
        st.error("مكان حفظ التقارير مش متحدد. ضيف [hub_data] في الـ Secrets (شوف README).")
        return
    reps, err = _reports(tuple(month_keys(today, 1)))
    if reps is None:
        st.error(err)
        return
    reps = [r for r in reps if user.sees(r["branch"])]
    _, by_name = price_data()
    tabs = st.tabs(["➕ تقرير جديد", f"🔎 مستني مراجعة ({sum(r['status'] == R.PENDING for r in reps)})",
                    f"📤 جاهز للتسليم ({sum(r['status'] == R.APPROVED for r in reps)})",
                    f"↩️ راجع للتصحيح ({sum(r['status'] == R.RETURNED for r in reps)})", "🗂️ السجل"])
    with tabs[0]:
        with st.form("new_report", clear_on_submit=True):
            b = st.selectbox("الفرع", [x for x in BRANCHES if user.sees(x)], format_func=LABELS.get)
            c1, c2 = st.columns(2)
            name = c1.text_input("اسم المريض")
            lab_no = c2.text_input("رقم المعمل (من ريال لاب)")
            tests = st.multiselect("التحاليل", sorted(by_name))
            note = st.text_input("ملاحظة (اختياري)")
            if st.form_submit_button("سجّل التقرير وابعته للمراجعة", type="primary"):
                _run(lambda: _save_new(R.new_report(user, branch=b, patient_name=name, lab_no=lab_no, tests=tests,
                                                    prices=by_name, now=now_cairo(), note=note)),
                     "اتسجل واتبعت للمراجعة")
    with tabs[1]:
        for rep in [r for r in reps if r["status"] == R.PENDING]:
            with st.container(border=True):
                _card(rep, today)
                if not user.can_review:
                    st.caption("المراجعة للمراجعين والمدير.")
                elif rep["written_by"] == user.username:
                    st.caption("انت اللي كاتبه، لازم حد تاني يراجعه.")
                else:
                    note = st.text_input("ملاحظة / سبب الرجوع", key=f"n{rep['id']}")
                    c1, c2 = st.columns(2)
                    if c1.button("✅ اعتماد", key=f"a{rep['id']}", type="primary"):
                        _run(lambda: _act(rep, R.approve, user, now_cairo(), note), "اتعتمد")
                    if c2.button("↩️ رجّعه للتصحيح", key=f"s{rep['id']}"):
                        _run(lambda: _act(rep, R.send_back, user, now_cairo(), note), "اترجع للتصحيح")
    with tabs[2]:
        for rep in [r for r in reps if r["status"] == R.APPROVED]:
            with st.container(border=True):
                _card(rep, today)
                st.caption(f"اعتمده {rep['review']['by_name']} {rep['review']['at'][11:16]}")
                c1, c2 = st.columns(2)
                m = c1.selectbox("طريقة التسليم", R.DELIVERY_METHODS, key=f"m{rep['id']}")
                to = c2.text_input("استلمه مين (اختياري)", key=f"t{rep['id']}")
                if st.button("📤 اتسلّم", key=f"d{rep['id']}", type="primary"):
                    _run(lambda: _act(rep, R.deliver, user, now_cairo(), m, to), "اتسجل التسليم")
    with tabs[3]:
        for rep in [r for r in reps if r["status"] == R.RETURNED]:
            with st.container(border=True):
                _card(rep, today)
                if rep["written_by"] == user.username or user.is_admin:
                    note = st.text_input("صلّحت إيه؟", key=f"f{rep['id']}")
                    if st.button("صلّحته، ابعته للمراجعة تاني", key=f"r{rep['id']}"):
                        _run(lambda: _act(rep, R.resubmit, user, now_cairo(), note), "رجع للمراجعة")
    with tabs[4]:
        if reps:
            df = pd.DataFrame([{"التاريخ": r["created_at"][:16].replace("T", " "), "المريض": r["patient_name"],
                                "رقم المعمل": r["lab_no"], "الفرع": LABELS.get(r["branch"]),
                                "الحالة": R.STATUS_AR[r["status"]], "كتبه": r["written_by_name"],
                                "راجعه": (r.get("review") or {}).get("by_name", ""),
                                "اتسلّم": (r.get("delivery") or {}).get("at", "")[:16].replace("T", " "),
                                "متأخر": "⏰" if R.is_late(r, today) else ""} for r in reversed(reps)])
            st.dataframe(df, hide_index=True, width="stretch")
            pick = st.selectbox("تفاصيل تقرير", [""] + [f"{r['lab_no']} · {r['patient_name']}|{r['id']}" for r in reps],
                                format_func=lambda s: s.split("|")[0])
            if pick:
                rep = next(r for r in reps if r["id"] == pick.split("|")[1])
                st.dataframe(pd.DataFrame(rep["events"]), hide_index=True)
                if rep["status"] in (R.DELIVERED, R.APPROVED) and user.can_review:
                    why = st.text_input("سبب التعديل", key=f"w{rep['id']}")
                    if st.button("✏️ التقرير محتاج تعديل (يرجع للمراجعة)", key=f"e{rep['id']}"):
                        _run(lambda: _act(rep, R.amend, user, now_cairo(), why), "رجع للمراجعة")
        else:
            st.info("لسه مفيش تقارير الشهر ده والشهر اللي فات.")


def page_prices(user: User, today: date):
    data, _ = price_data()
    st.header("💰 قائمة الأسعار")
    st.caption(f"المصدر: {data['source']} · {len(data['tests'])} تحليل")
    c1, c2 = st.columns([2, 1])
    q = c1.text_input("دوّر على تحليل")
    cats = sorted({t["category"] for t in data["tests"]})
    cat = c2.selectbox("القسم", [""] + cats)
    rows = P.search(data, q, cat)
    st.dataframe(pd.DataFrame([{"التحليل": t["name"], "القسم": t["category"], "السعر (ج)": t["price"],
                                "النتيجة بعد (يوم)": t["result_days"], "العينة": t["collection"]} for t in rows]),
                 hide_index=True, width="stretch")


def page_apps(user: User, today: date):
    st.header("🧩 برامج المعمل")
    apps = [dict(a) for a in (sec("apps", []) or []) if user.role in (a.get("roles") or ["admin", "reviewer", "staff"])]
    if not apps:
        st.info("ضيف روابط البرامج في الـ Secrets تحت [[apps]] (شوف README).")
    cols = st.columns(3)
    for i, a in enumerate(apps):
        with cols[i % 3], st.container(border=True):
            st.markdown(f"### {a.get('icon', '🟠')} {a.get('name', '')}")
            st.caption(a.get("about", ""))
            st.link_button("افتح", a.get("url", "#"), width="stretch")


def page_status(user: User, today: date):
    st.header("🔌 حالة الربط")
    for kind, label in [("visits", "الزيارات المنزلية"), ("quotes", "الأسعار والتسويق"), ("qc", "QC"), ("inventory", "المخزن")]:
        data, err = _load(kind, today)
        repo = dict(SOURCES.get(kind, {})).get("repo", "—")
        (st.success if data is not None else st.warning)(f"{label} · {repo} · " + ("متوصل" if data is not None else err))
    reps, err = _reports(tuple(month_keys(today, 0)))
    (st.success if reps is not None else st.warning)("حفظ التقارير · " + ("متوصل" if reps is not None else err))


# ── Main ────────────────────────────────────────────────────────────────
user = login()
if user:
    today = now_cairo().date()
    pages = {"لوحة النهارده": page_today, "مراجعة التقارير": page_reports, "قائمة الأسعار": page_prices,
             "البرامج": page_apps}
    if user.is_admin:
        pages["حالة الربط"] = page_status
    with st.sidebar:
        st.markdown(f"### 🟠 Orange Hub\n{user.name}")
        choice = st.radio("الصفحات", list(pages), label_visibility="collapsed")
        if st.button("خروج"):
            st.session_state.pop("user", None)
            st.rerun()
    pages[choice](user, today)
