"""Orange Hub: one login + today's numbers for both branches + report review before delivery."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

import copy

from hub import diabetes as D
from hub import prices as P
from hub import referrals as O
from hub import report_check as C
from hub import reports as R
from hub.auth import LoginGuard, User, load_users
from hub.branches import BRANCHES, LABELS
from hub.github_store import GitHubError, Repo
from hub.metrics import inventory_alerts, month_keys, now_cairo, qc_summary, quotes_summary, visits_summary
from hub import sources as S
from hub import ui as UI

st.set_page_config(page_title="Orange Hub", page_icon="🟠", layout="wide")
UI.inject_theme()


def sec(key, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:  # no secrets file at all
        return default


TOKEN = sec("github_token", "")
SOURCES = dict(sec("sources", {}) or {})


# ── First run: what is still missing ───────────────────────────────────
SETUP_SAMPLE = """github_token = "حط التوكن هنا"
data_repo = "husseinali77121-cell/orange-hub-data"

[users.hussein]
name = "د. حسين علي"
role = "admin"
password = "اكتب كلمة سر هنا"
"""


def setup_missing() -> list[str]:
    miss = []
    if not sec("users"):
        miss.append("مستخدم واحد على الأقل ([users.اسم])")
    if not TOKEN:
        miss.append("التوكن (github_token)")
    if not (sec("data_repo") or dict(sec("hub_data", {}) or {}).get("repo")):
        miss.append("مكان حفظ التقارير (data_repo)")
    return miss


def setup_help():
    st.info("البوابة لسه محتاجة إعداد. افتح Streamlit ← Manage app ← ⋮ ← Settings ← Secrets، "
            "والصق النص ده بعد ما تغيّر التوكن وكلمة السر، وبعدين Save.")
    st.code(SETUP_SAMPLE, language="toml")
    miss = setup_missing()
    if miss:
        st.warning("ناقص: " + "، ".join(miss))
    st.caption("الخطوات كاملة بالصور في ملف SETUP_AR.md في الريبو.")


# ── Login ───────────────────────────────────────────────────────────────
def login() -> User | None:
    if st.session_state.get("user"):
        return st.session_state["user"]
    users = load_users(dict(sec("users", {}) or {}))
    UI.login_header()
    if not users:
        setup_help()
        return None
    guard = LoginGuard(_login_failures())   # shared by all visitors: a refresh doesn't reset it
    _, mid, _ = st.columns([1, 2, 1])
    with mid, st.form("login"):
        u = st.text_input("اسم المستخدم")
        p = st.text_input("كلمة السر", type="password")
        ok = st.form_submit_button("دخول", type="primary", width="stretch")
    if ok:
        if guard.locked_for(u):
            st.error(f"محاولات كتير غلط. استنى {guard.locked_for(u)} ثانية.")
            return None
        user = guard.attempt(users, u, p)
        if user:
            st.session_state["user"] = user
            st.rerun()
        if guard.locked_for(u):
            st.error(f"محاولات كتير غلط. استنى {guard.locked_for(u)} ثانية.")
        else:
            st.error("اسم المستخدم أو كلمة السر غلط.")
    return None


@st.cache_resource
def _login_failures() -> dict:
    """Failed logins per username, kept for the whole app process (not per browser tab)."""
    return {}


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
    if not cfg.get("repo") and sec("data_repo"):  # short form: data_repo = "owner/orange-hub-data"
        cfg = {"repo": str(sec("data_repo")).strip()}
    if not cfg.get("repo") or not (cfg.get("token") or TOKEN):
        return None  # pages then show "مكان حفظ التقارير مش متحدد" instead of crashing
    return Repo(cfg.get("token") or TOKEN, cfg["repo"], cfg.get("branch", "main"),
                refuse_public_writes=True)


@st.cache_data(ttl=60, show_spinner=False)
def _reports(months: tuple[str, ...]):
    repo = reports_repo()
    if not repo:
        return None, "مكان حفظ التقارير مش متحدد (data_repo والتوكن في الـ Secrets)"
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
    hero_sub = f"{AR_DAYS[today.weekday()]} {today:%d-%m-%Y} · أهلاً {user.name}"
    UI.hero("لوحة النهارده", hero_sub)
    visits, ev = _load("visits", today)
    quotes, eq = _load("quotes", today)
    qc, eqc = _load("qc", today)
    inv, ei = _load("inventory", today)
    reps, er = _reports(tuple(month_keys(today, 1)))
    branches = [b for b in BRANCHES if user.sees(b)]
    tabs = st.tabs([f"فرع {LABELS[b]}" for b in branches]) if len(branches) > 1 else [st.container()]
    off = "مش متوصل لسه · اربطه من «حالة الربط»"
    for tab, b in zip(tabs, branches):
        with tab:
            if reps is None:
                UI.card("📋", "مراجعة التقارير", off=er)
            else:
                mine = [r for r in reps if r["branch"] == b]
                pend = sum(r["status"] == R.PENDING for r in mine)
                ready = sum(r["status"] == R.APPROVED for r in mine)
                late = sum(R.is_late(r, today) for r in mine)
                UI.card("📋", "مراجعة التقارير", [UI.kpi("مستني مراجعة", pend, UI.tone(pend, warn_if_any=True)),
                                                  UI.kpi("جاهز للتسليم", ready, "good" if ready else ""),
                                                  UI.kpi("متأخر عن ميعاده", late, UI.tone(late, bad_if_any=True))])
            if visits is None:
                UI.card("🏠", "الزيارات المنزلية", off=off)
            else:
                s = visits_summary(visits, today, b)
                UI.card("🏠", "الزيارات المنزلية",
                        [UI.kpi("النهارده", s["today"], note=f"{s['done']} تمت"), UI.kpi("بكرة", s["tomorrow"]),
                         UI.kpi("فات ميعادها", s["overdue_open"], UI.tone(s["overdue_open"], warn_if_any=True))],
                        note=f"المتوقع {s['expected_total']:,.0f} ج · اتحصّل {s['paid_today']:,.0f} ج · "
                             f"تمت ومش مدفوعة: {s['unpaid_done']}")
            if quotes is None:
                UI.card("💬", "عروض الأسعار", off=off)
            else:
                s = quotes_summary(quotes, today, b)
                UI.card("💬", "عروض الأسعار",
                        [UI.kpi("اتعملت", s["quotes"]), UI.kpi("اتبعتت", s["sent"], note=f"{s['sent_value']:,.0f} ج"),
                         UI.kpi("بيعة ضاعت", s["lost"], UI.tone(s["lost"], warn_if_any=True))])
            if qc is None:
                UI.card("🧪", "QC", off=off)
            else:
                s = qc_summary(qc, today, b)
                UI.card("🧪", "QC", [UI.kpi("Runs النهارده", s["runs"]),
                                     UI.kpi("Reject", s["rejects"], UI.tone(s["rejects"], bad_if_any=True)),
                                     UI.kpi("من غير CAPA", s["open_rejects"], UI.tone(s["open_rejects"], warn_if_any=True))],
                        alert=("Reject: " + "، ".join(s["reject_tests"])) if s["reject_tests"] else "")
            if inv is None:
                UI.card("📦", "المخزن", off=off)
            else:
                s = inventory_alerts(inv, today, b)
                UI.card("📦", "المخزن", [UI.kpi("منتهي الصلاحية", len(s["expired"]), UI.tone(len(s["expired"]), bad_if_any=True)),
                                         UI.kpi("هيخلص قريب", len(s["expiring"]), UI.tone(len(s["expiring"]), warn_if_any=True))],
                        note=f"آخر جرد نهائي: {s['last_count'] or '—'}")
                if s["expired"] or s["expiring"]:
                    with st.expander("تفاصيل الأصناف"):
                        st.dataframe(pd.DataFrame(s["expired"] + s["expiring"]), hide_index=True)
    if st.button("🔄 تحديث الأرقام", width="stretch"):
        _load.clear(); _reports.clear()
        st.rerun()


AR_DAYS = ("الاتنين", "التلات", "الأربع", "الخميس", "الجمعة", "السبت", "الحد")


def _save_new_for_order(rep: dict, order: dict) -> dict:
    """Save the report of a received order only once: if a report for this order is already stored
    (an earlier try whose order-link save failed, or a double click), reuse it. Returns the stored one."""
    repo = reports_repo()
    path = R.month_path(rep["created_at"])
    for p in {R.month_path(order["created_at"])} - {path}:      # an earlier try may sit in the order's month
        data, _ = repo.read(p, [])
        found = O.find_report_for_order(data or [], rep)
        if found is not None:
            return found
    used = {}

    def mutate(data):
        new, used["rep"] = O.add_report_once(data or [], rep)
        return new
    repo.update(path, mutate, f"report {rep['lab_no']}: written", [])
    return used["rep"]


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
    except (R.ReportRuleError, O.OrderRuleError, D.DiabetesRuleError, GitHubError) as e:
        st.error(str(e))
        return
    _reports.clear(); _orders.clear(); _diabetes.clear()
    st.success(ok_msg)
    st.rerun()


CHECK_REQUIRED = bool(dict(sec("report_check", {}) or {}).get("required", False))


def _check_badge(rep: dict) -> str:
    n = R.check_errors(rep)
    if n is None:
        return "لسه متفحصش" if not rep.get("check") else "اتصلّح بعد الفحص، افحصه تاني"
    c = rep["check"]["counts"]
    return f"🔴 {c.get('error', 0)} · 🟡 {c.get('warn', 0)} · 🔵 {c.get('info', 0)}"


def _show_issues(issues: list[dict]):
    if not issues:
        st.success("✅ الفحص ملقاش أخطاء.")
        return
    st.dataframe(pd.DataFrame([{"المستوى": C.LEVEL_AR[i["level"]], "التحليل": i["test"], "النوع": i["kind"],
                                "التفاصيل": i["msg"], "يتصلّح إزاي": i["fix"], "المرجع": i["source"]} for i in issues]),
                 hide_index=True, width="stretch")


def _check_ui(key: str, user: User, rep: dict | None = None):
    """Upload the Real Lab PDF (or paste its text) -> technical + interpretation check."""
    prev = (rep or {}).get("check") or {}
    c1, c2 = st.columns(2)
    sex = c1.radio("النوع", ["M", "F"], index=["M", "F"].index(prev["sex"]) if prev.get("sex") in ("M", "F") else None,
                   format_func={"M": "ذكر", "F": "أنثى"}.get, horizontal=True, key=f"sx{key}")
    age = c2.number_input("السن (سنين)", 0, 120, value=prev.get("age"), key=f"ag{key}")
    pdf = st.file_uploader("PDF التقرير من ريال لاب", type=["pdf"], key=f"pdf{key}")
    txt = st.text_area("أو الصق نص التقرير (سطر لكل تحليل: الاسم النتيجة الوحدة الرينج)", key=f"tx{key}", height=120)
    if st.button("🔬 افحص التقرير", key=f"go{key}"):
        try:
            text = C.pdf_text(pdf.getvalue()) if pdf else txt
        except Exception as e:  # broken or scanned PDF
            st.error(f"مقدرتش أقرا الـ PDF: {e}")
            return
        st.session_state[f"res{key}"] = (C.check(text, age=age, sex=sex), age, sex)
    if f"res{key}" not in st.session_state:
        return
    res, age, sex = st.session_state[f"res{key}"]
    if not res.rows:
        st.warning("مقريتش ولا تحليل من التقرير. لو ده PDF من ريال لاب ابعته (من غير اسم المريض) عشان أظبط القراءة عليه.")
        return
    n = res.counts()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("تحاليل اتقرت", len(res.rows)); c2.metric("🔴 أخطاء", n["error"])
    c3.metric("🟡 راجعه", n["warn"]); c4.metric("🔵 للعلم", n["info"])
    _show_issues([i.as_dict() for i in res.issues])
    if res.interpretation:
        st.markdown("**Interpretation مقترح (يتراجع من الدكتور قبل ما يتكتب):**")
        st.code("\n".join(res.interpretation), language=None)
    with st.expander("التحاليل اللي البرنامج قراها (اتأكد إنها مقرية صح)"):
        st.dataframe(pd.DataFrame([{"التحليل": r.canonical or r.name, "كما كُتب": r.name, "النتيجة": r.value_raw,
                                    "الوحدة": r.unit, "الرينج": r.ref, "Flag": r.flag} for r in res.rows]), hide_index=True)
        if res.comments:
            st.caption("التعليق المكتوب: " + " ".join(res.comments))
        if res.unread_lines:
            st.caption("سطور فيها أرقام ومتفهمتش: " + " | ".join(res.unread_lines))
    if rep is not None and st.button("💾 احفظ نتيجة الفحص على التقرير", key=f"sv{key}", type="primary"):
        _run(lambda: _act(rep, R.attach_check, user, now_cairo(), res.summary(), age=age, sex=sex), "اتحفظ الفحص")


def page_check(user: User, today: date):
    st.header("🔬 فحص تقرير قبل التسليم")
    st.caption("فحص سريع من غير ما يتسجل: الرينج، الوحدات، الـ Flag، القيم الحرجة والمستحيلة، توافق التحاليل مع بعض "
               "(CBC، الدهون، الكبد، الكلى، السكر، الغدة)، والـ interpretation المكتوب.")
    _check_ui("quick", user)


def _card(rep: dict, today: date):
    late = " · ⏰ متأخر" if R.is_late(rep, today) else ""
    st.markdown(f"**{rep['patient_name']}** · رقم {rep['lab_no']} · {LABELS.get(rep['branch'], rep['branch'])}{late}")
    st.caption(f"{', '.join(rep['tests'])} · كتبه {rep['written_by_name']} · الميعاد {rep['due']}"
               + (f" · اتعدّل {rep['amended']} مرة" if rep.get("amended") else "")
               + (f" · 👨‍⚕️ تحويل من {rep['doctor_name']}" if rep.get("doctor_name") else "")
               + (" · 🩸 مريض سكر" if rep.get("diabetic") == D.YES else ""))
    if rep.get("review") and rep["status"] == R.RETURNED:
        st.warning(f"رجّعه {rep['review']['by_name']}: {rep['review']['note']}")
    if rep["status"] in (R.PENDING, R.RETURNED):
        st.caption(f"🔬 الفحص الفني: {_check_badge(rep)}")


def page_reports(user: User, today: date):
    st.header("📋 مراجعة التقارير قبل التسليم")
    if not reports_repo():
        st.error("مكان حفظ التقارير مش متحدد. ضيف data_repo و github_token في الـ Secrets (شوف SETUP_AR.md).")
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
            c1, c2 = st.columns(2)
            phone = c1.text_input("تليفون المريض (لازم لو مريض سكر)")
            diab = c2.radio(DIAB_Q, D.ANSWERS, index=None, horizontal=True)
            note = st.text_input("ملاحظة (اختياري)")
            if st.form_submit_button("سجّل التقرير وابعته للمراجعة", type="primary"):
                def save():
                    rep = R.new_report(user, branch=b, patient_name=name, lab_no=lab_no, tests=tests, prices=by_name,
                                       now=now_cairo(), note=note, phone=phone, diabetic=diab)
                    _save_new(rep)
                    _follow_diabetic(rep, "تقرير في الفرع", rep["id"])
                _run(save, "اتسجل واتبعت للمراجعة")
    with tabs[1]:
        for rep in [r for r in reps if r["status"] == R.PENDING]:
            with st.container(border=True):
                _card(rep, today)
                with st.expander("🔬 الفحص الفني و الـ interpretation"):
                    if rep.get("check") and not rep["check"].get("stale"):
                        st.caption(f"آخر فحص: {rep['check']['by_name']} {rep['check']['at'][11:16]}")
                        _show_issues(rep["check"].get("issues", []))
                        if rep["check"].get("interpretation"):
                            st.code("\n".join(rep["check"]["interpretation"]), language=None)
                        st.divider()
                    _check_ui(rep["id"], user, rep)
                if not user.can_review:
                    st.caption("المراجعة للمراجعين والمدير.")
                elif rep["written_by"] == user.username:
                    st.caption("انت اللي كاتبه، لازم حد تاني يراجعه.")
                else:
                    note = st.text_input("ملاحظة / سبب الرجوع", key=f"n{rep['id']}")
                    c1, c2 = st.columns(2)
                    if c1.button("✅ اعتماد", key=f"a{rep['id']}", type="primary"):
                        _run(lambda: _act(rep, R.approve, user, now_cairo(), note, require_check=CHECK_REQUIRED), "اتعتمد")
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
    miss = setup_missing()
    if miss:
        st.warning("ناقص في الـ Secrets: " + "، ".join(miss))
    for kind, label in [("visits", "الزيارات المنزلية"), ("quotes", "الأسعار والتسويق"), ("qc", "QC"), ("inventory", "المخزن")]:
        data, err = _load(kind, today)
        repo = dict(SOURCES.get(kind, {})).get("repo", "—")
        (st.success if data is not None else st.warning)(f"{label} · {repo} · " + ("متوصل" if data is not None else err))
    reps, err = _reports(tuple(month_keys(today, 0)))
    (st.success if reps is not None else st.warning)("حفظ التقارير · " + ("متوصل" if reps is not None else err))


# ── Doctors portal + diabetes follow-up ─────────────────────────────────
DIAB_Q = "هل المريض مريض سكر؟ (لازم لو فيه FBG / 2hPP / HbA1c)"


@st.cache_data(ttl=60, show_spinner=False)
def _orders(months: tuple[str, ...]):
    repo = reports_repo()
    if not repo:
        return None, "مكان الحفظ مش متحدد (data_repo والتوكن في الـ Secrets)"
    out = []
    try:
        for m in months:
            data, _ = repo.read(f"orders/{m}.json", [])
            out += data or []
    except GitHubError as e:
        return None, str(e)
    return out, ""


@st.cache_data(ttl=60, show_spinner=False)
def _diabetes():
    repo = reports_repo()
    if not repo:
        return None, "مكان الحفظ مش متحدد (data_repo والتوكن في الـ Secrets)"
    try:
        data, _ = repo.read(D.PATH, {"patients": {}})
    except GitHubError as e:
        return None, str(e)
    return data or {"patients": {}}, ""


def _follow_diabetic(rec: dict, source: str, ref: str):
    """A «yes» to the diabetes question puts the patient in the follow-up list."""
    if rec.get("diabetic") != D.YES:
        return
    reports_repo().update(D.PATH, lambda data: D.register(
        data, name=rec["patient_name"], phone=rec.get("phone", ""), doctor=rec.get("doctor_name", ""),
        branch=rec.get("branch", ""), source=source, ref=ref, now=now_cairo(), tests=rec.get("tests")),
        f"diabetes follow-up: {rec['patient_name']}", {"patients": {}})


def _order_update(order: dict, fn, *args):
    reports_repo().update(O.month_path(order["created_at"]),
                          lambda data: O.apply(data or [], order["id"], fn, *args)[0],
                          f"order {order['id']}: {fn.__name__}", [])


def _reports_by_id(today: date) -> dict:
    reps, _ = _reports(tuple(month_keys(today, 2)))
    return {r["id"]: r for r in reps or []}


def _users_by_name() -> dict:
    return {u.username: u for u, _ in load_users(dict(sec("users", {}) or {})).values()}


def _need_store() -> bool:
    if reports_repo():
        return True
    st.error("مكان الحفظ مش متحدد. ضيف data_repo و github_token في الـ Secrets (شوف SETUP_AR.md).")
    return False


def page_doctor_order(user: User, today: date):
    st.header("🧾 طلب تحاليل لمريض")
    st.caption("الطلب بيوصل المعمل فوراً. أول ما النتيجة تتراجع وتتعمد، هتلاقيها في «طلباتي والنتايج».")
    if not _need_store():
        return
    _, by_name = price_data()
    with st.form("order", clear_on_submit=True):
        c1, c2, c3 = st.columns([2, 2, 1])
        name = c1.text_input("اسم المريض")
        phone = c2.text_input("تليفون المريض")
        age = c3.text_input("السن")
        tests = st.multiselect("التحاليل", sorted(by_name))
        diab = st.radio(DIAB_Q, D.ANSWERS, index=None, horizontal=True)
        c1, c2 = st.columns(2)
        branch = c1.selectbox("الفرع اللي المريض هيروحه", ["", *BRANCHES],
                              format_func=lambda b: LABELS.get(b, "أي فرع / زيارة منزلية"))
        note = c2.text_input("ملاحظة للمعمل (اختياري)")
        if st.form_submit_button("ابعت الطلب للمعمل", type="primary"):
            def send():
                o = O.new_order(user, patient_name=name, phone=phone, age=age, tests=tests, diabetic=diab,
                                branch=branch, note=note, prices=by_name, now=now_cairo())
                reports_repo().update(O.month_path(o["created_at"]), lambda d: (d or []) + [o],
                                      f"order from {user.username}", [])
                _follow_diabetic(o, f"طلب من {user.name}", o["id"])
            _run(send, "الطلب اتبعت للمعمل ✅")


def page_doctor_orders(user: User, today: date):
    st.header("📬 طلباتي والنتايج")
    if not _need_store():
        return
    orders, err = _orders(tuple(month_keys(today, 2)))
    if orders is None:
        st.error(err)
        return
    mine = sorted(O.visible_to(user, orders), key=lambda o: o["created_at"], reverse=True)
    if not mine:
        st.info("لسه مفيش طلبات في آخر 3 شهور.")
        return
    reps = _reports_by_id(today)
    ready = [o for o in mine if O.result_ready(reps.get(o.get("report_id") or ""))]
    st.metric("نتايج جاهزة", len(ready))
    for o in mine:
        rep = reps.get(o.get("report_id") or "")
        with st.container(border=True):
            st.markdown(f"**{o['patient_name']}** · {O.doctor_status(o, rep)}")
            st.caption(f"{', '.join(o['tests'])} · اتبعت {o['created_at'][:16].replace('T', ' ')}"
                       + (f" · رقم المعمل {o['lab_no']}" if o.get("lab_no") else ""))
            if O.result_ready(rep) and o.get("pdf"):
                if st.button("📄 جهّز ملف النتيجة", key=f"p{o['id']}"):
                    try:
                        blob = reports_repo().read_bytes(o["pdf"])
                    except GitHubError as e:
                        st.error(str(e))
                        blob = None
                    if blob:
                        st.download_button("⬇️ نزّل النتيجة", blob, file_name=f"{o['patient_name']}.pdf",
                                           mime="application/pdf", key=f"dl{o['id']}")
            elif O.result_ready(rep):
                st.caption("النتيجة معتمدة. الملف هيترفع هنا، أو كلّم المعمل.")
            if o["status"] == O.SENT:
                with st.expander("إلغاء الطلب"):
                    why = st.text_input("السبب", key=f"cw{o['id']}")
                    if st.button("إلغاء", key=f"c{o['id']}"):
                        _run(lambda: _order_update(o, O.cancel, user, now_cairo(), why), "الطلب اتلغى")


def _month_table(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{"الدكتور": r["doctor_name"], "العيادة": r["clinic"], "طلبات": r["orders"],
                          "اتستلمت": r["received"], "نتايج جاهزة": r["ready"], "اتلغت": r["cancelled"],
                          "عدد التحاليل": r["tests"], "القيمة بالأسعار (ج)": r["value"], "مرضى سكر": r["diabetic"],
                          "متوسط ساعات لحد الاعتماد": r["avg_hours_to_result"]} for r in rows])


def _month_pick(today: date) -> str:
    return st.selectbox("الشهر", month_keys(today, 2))


def page_doctor_month(user: User, today: date):
    st.header("📊 تقريري الشهري")
    if not _need_store():
        return
    month = _month_pick(today)
    orders, err = _orders((month,))
    if orders is None:
        st.error(err)
        return
    _, by_name = price_data()
    rows = O.monthly_summary(O.visible_to(user, orders), _reports_by_id(today), by_name, month)
    if not rows:
        st.info("مفيش طلبات في الشهر ده.")
        return
    r = rows[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("مرضى حوّلتهم", r["orders"] - r["cancelled"])
    c2.metric("نتايج جاهزة", r["ready"])
    c3.metric("عدد التحاليل", r["tests"])
    c4.metric("متوسط وقت النتيجة", f"{r['avg_hours_to_result']} ساعة" if r["avg_hours_to_result"] is not None else "—")


def page_incoming(user: User, today: date):
    st.header("👨‍⚕️ طلبات الأطباء")
    if not _need_store():
        return
    orders, err = _orders(tuple(month_keys(today, 2)))
    if orders is None:
        st.error(err)
        return
    orders = sorted(O.visible_to(user, orders), key=lambda o: o["created_at"], reverse=True)
    reps = _reports_by_id(today)
    _, by_name = price_data()
    new = [o for o in orders if o["status"] == O.SENT]
    ready = [o for o in orders if O.result_ready(reps.get(o.get("report_id") or "")) and not o.get("notified_at")]
    tabs = st.tabs([f"📨 طلبات جديدة ({len(new)})", f"✅ نتايج معتمدة، بلّغ الدكتور ({len(ready)})", "🗂️ كل الطلبات"])
    with tabs[0]:
        if not new:
            st.info("مفيش طلبات مستنية.")
        for o in new:
            with st.container(border=True):
                st.markdown(f"**{o['patient_name']}** · {o.get('age') or '—'} سنة · {o.get('phone') or ''}")
                st.caption(f"د. {o['doctor_name']} {o.get('clinic', '')} · {', '.join(o['tests'])}"
                           + (" · 🩸 مريض سكر" if o.get("diabetic") == D.YES else "")
                           + (f" · ملاحظة: {o['note']}" if o.get("note") else ""))
                c1, c2, c3 = st.columns([2, 2, 1])
                lab_no = c1.text_input("رقم المعمل (من ريال لاب)", key=f"ln{o['id']}")
                opts = [b for b in BRANCHES if user.sees(b)]
                pre = o.get("branch") if o.get("branch") in opts else (user.branch or opts[0])
                b = c2.selectbox("الفرع", opts, index=opts.index(pre), format_func=LABELS.get, key=f"br{o['id']}")
                if c3.button("🧪 استلمت العينة", key=f"rc{o['id']}", type="primary"):
                    def go(o=o, lab_no=lab_no, b=b):
                        rep = O.receive(copy.deepcopy(o), user, now_cairo(), lab_no=lab_no, branch=b, prices=by_name)
                        rep = _save_new_for_order(rep, o)   # no 2nd report if a retry follows a failed link
                        _order_update(o, O.link_report, rep, user, now_cairo())
                    _run(go, "اتسجل، والتقرير راح «مستني مراجعة»")
    with tabs[1]:
        docs = _users_by_name()
        if not ready:
            st.info("مفيش نتايج مستنية تبليغ.")
        for o in ready:
            rep = reps[o["report_id"]]
            with st.container(border=True):
                st.markdown(f"**{o['patient_name']}** · رقم {o['lab_no']} · د. {o['doctor_name']}")
                st.caption(f"اعتمده {rep['review']['by_name']} · {rep['review']['at'][:16].replace('T', ' ')}")
                pdf = st.file_uploader("ارفع ملف النتيجة PDF (من ريال لاب)", type=["pdf"], key=f"up{o['id']}")
                if pdf is not None and st.button("⬆️ ارفع للدكتور", key=f"u{o['id']}"):
                    def up(o=o, pdf=pdf):
                        path = f"results/{o['report_month']}/{o['report_id']}.pdf"
                        reports_repo().write_bytes(path, pdf.getvalue(), f"result pdf {o['lab_no']}")
                        _order_update(o, O.attach_pdf, path, user, now_cairo())
                    _run(up, "الملف اترفع، والدكتور يقدر ينزّله")
                if o.get("pdf"):
                    st.caption("📄 الملف مرفوع")
                c1, c2 = st.columns(2)
                doc = docs.get(o["doctor"])
                link = O.wa_link(doc.phone if doc else "", O.ready_message(o))
                if link:
                    c1.link_button("📲 بلّغ الدكتور واتساب", link)
                else:
                    c1.caption("مفيش رقم للدكتور في الـ Secrets (phone)")
                if c2.button("✔️ اتبلّغ", key=f"n{o['id']}"):
                    _run(lambda o=o: _order_update(o, O.mark_notified, user, now_cairo()), "اتسجل إنه اتبلّغ")
    with tabs[2]:
        if orders:
            st.dataframe(pd.DataFrame([{"التاريخ": o["created_at"][:16].replace("T", " "), "الدكتور": o["doctor_name"],
                                        "المريض": o["patient_name"], "التحاليل": ", ".join(o["tests"]),
                                        "الحالة": O.doctor_status(o, reps.get(o.get("report_id") or "")),
                                        "رقم المعمل": o.get("lab_no", ""),
                                        "اتبلّغ": (o.get("notified_at") or "")[:16].replace("T", " ")}
                                       for o in orders]), hide_index=True, width="stretch")
        else:
            st.info("لسه مفيش طلبات.")


def page_referrals_month(user: User, today: date):
    st.header("📊 تقرير التحويلات الشهري")
    if not _need_store():
        return
    month = _month_pick(today)
    orders, err = _orders((month,))
    if orders is None:
        st.error(err)
        return
    _, by_name = price_data()
    rows = O.monthly_summary(orders, _reports_by_id(today), by_name, month)
    if not rows:
        st.info("مفيش تحويلات في الشهر ده.")
        return
    df = _month_table(rows)
    c1, c2, c3 = st.columns(3)
    c1.metric("أطباء حوّلوا", len(rows))
    c2.metric("طلبات", int(df["طلبات"].sum()))
    c3.metric("القيمة بالأسعار", f"{df['القيمة بالأسعار (ج)'].sum():,.0f} ج")
    st.dataframe(df, hide_index=True, width="stretch")
    st.download_button("⬇️ Excel (CSV)", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"referrals_{month}.csv", mime="text/csv")
    st.caption("القيمة من قائمة الأسعار قبل أي خصم. العمولة مش محسوبة هنا.")


def page_diabetes(user: User, today: date):
    st.header("🩸 متابعة مرضى السكر")
    st.caption(f"أي مريض اتسأل «مريض سكر؟» وقال نعم بيدخل هنا. الميعاد الجاي: {D.HBA1C_EVERY_DAYS} يوم بعد HbA1c، "
               f"و{D.SUGAR_ONLY_EVERY_DAYS} يوم بعد FBG / 2hPP بس (نفس قاعدة برنامج الزيارات).")
    if not _need_store():
        return
    data, err = _diabetes()
    if data is None:
        st.error(err)
        return
    pts = {k: p for k, p in data["patients"].items() if not p.get("branch") or user.sees(p["branch"])}
    due = [p for p in D.due_list({"patients": pts}, today)]
    tabs = st.tabs([f"📅 ميعاد المتابعة (خلال أسبوع أو فات) ({len(due)})", "✍️ سجّل قراءة", f"👥 كل المرضى ({len(pts)})"])
    with tabs[0]:
        if not due:
            st.info("مفيش حد ميعاده جه.")
        for p in due:
            with st.container(border=True):
                late = f" · ⏰ متأخر {p['late_days']} يوم" if p["late_days"] else ""
                a1c, a1c_d = D.last(p, "hba1c")
                st.markdown(f"**{p['name']}** · {p['phone']} · الميعاد {p['due']}{late}")
                st.caption(f"آخر HbA1c: {a1c if a1c is not None else '—'} {D.flag('hba1c', a1c)} {a1c_d or ''}"
                           + (f" · د. {p['doctor']}" if p.get("doctor") else ""))
                link = O.wa_link(p["phone"], D.whatsapp_text(p))
                if link:
                    st.link_button("📲 ابعت تذكير واتساب", link)
    with tabs[1]:
        if not pts:
            st.info("لسه مفيش مرضى في المتابعة.")
        else:
            with st.form("reading", clear_on_submit=True):
                key = st.selectbox("المريض", list(pts), format_func=lambda k: f"{pts[k]['name']} · {k}")
                c1, c2, c3, c4 = st.columns(4)
                day = c1.date_input("تاريخ التحليل", today)
                fbg = c2.text_input("FBG (mg/dl)")
                pp = c3.text_input("2hPP (mg/dl)")
                a1c = c4.text_input("HbA1c (%)")
                if st.form_submit_button("سجّل", type="primary"):
                    _run(lambda: reports_repo().update(D.PATH, lambda d: D.add_reading(
                        d, key, day=day, by=user.username, fbg=fbg, pp=pp, hba1c=a1c),
                        f"diabetes reading {key}", {"patients": {}}), "القراءة اتسجلت")
    with tabs[2]:
        if pts:
            rows = []
            for k, p in pts.items():
                f, _ = D.last(p, "fbg"); pp_, _ = D.last(p, "pp"); a, _ = D.last(p, "hba1c")
                rows.append({"المريض": p["name"], "التليفون": k, "الدكتور": p.get("doctor", ""),
                             "من": p["first_seen"], "FBG": f"{f or ''} {D.flag('fbg', f)}",
                             "2hPP": f"{pp_ or ''} {D.flag('pp', pp_)}", "HbA1c": f"{a or ''} {D.flag('hba1c', a)}",
                             "HbA1c الجاي": D.next_due(p).isoformat(), "قراءات": len(p["readings"]),
                             "متابَع": "✅" if p.get("active", True) else "⛔"})
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            with st.expander("وقف متابعة مريض"):
                k = st.selectbox("المريض", [k for k, p in pts.items() if p.get("active", True)] or [""],
                                 format_func=lambda k: f"{pts[k]['name']} · {k}" if k else "—")
                why = st.text_input("السبب (اتوفى، مش عايز، بيتابع بره...)")
                if k and st.button("وقف المتابعة"):
                    _run(lambda: reports_repo().update(D.PATH, lambda d: D.stop(d, k, why, user.username, now_cairo()),
                                                       f"diabetes stop {k}", {"patients": {}}), "اتوقفت")


@st.cache_data(ttl=3600, show_spinner=False)
def _data_repo_public(repo_name: str) -> bool | None:
    repo = reports_repo()
    return repo.is_public() if repo else None


def warn_if_data_repo_public(user: User) -> None:
    """Admins only: patient data must not sit in a public repo. Reads the repo's `private` flag; changes nothing."""
    repo = reports_repo()
    if not user.is_admin or not repo:
        return
    if _data_repo_public(repo.repo):
        st.error(f"⚠️ مستودع البيانات `{repo.repo}` عام (Public) على GitHub — أي حد يقدر يشوف التقارير "
                 "وبيانات المرضى. خليه Private من GitHub ← Settings ← Danger Zone ← Change visibility.")


# ── Main ────────────────────────────────────────────────────────────────
PAGE_ICONS = {"لوحة النهارده": "🏠", "مراجعة التقارير": "📋", "فحص تقرير": "🔬", "طلبات الأطباء": "🩺",
              "متابعة السكر": "🩸", "قائمة الأسعار": "💰", "البرامج": "🧩", "تقرير التحويلات الشهري": "📈",
              "حالة الربط": "🔌", "طلب تحاليل": "📝", "طلباتي والنتايج": "📄", "تقريري الشهري": "📊"}
user = login()
if user:
    today = now_cairo().date()
    if user.is_doctor:
        pages = {"طلب تحاليل": page_doctor_order, "طلباتي والنتايج": page_doctor_orders,
                 "تقريري الشهري": page_doctor_month}
    else:
        pages = {"لوحة النهارده": page_today, "مراجعة التقارير": page_reports, "فحص تقرير": page_check,
                 "طلبات الأطباء": page_incoming,
                 "متابعة السكر": page_diabetes, "قائمة الأسعار": page_prices, "البرامج": page_apps}
        if user.can_review:
            pages["تقرير التحويلات الشهري"] = page_referrals_month
        if user.is_admin:
            pages["حالة الربط"] = page_status
    with st.sidebar:
        UI.brand()
        UI.user_chip(user.name, user.role, user.clinic or (LABELS.get(user.branch, "") if user.branch else "الفرعين"))
        choice = st.radio("الصفحات", list(pages), label_visibility="collapsed",
                          format_func=lambda p: f"{PAGE_ICONS.get(p, '•')}  {p}")
        st.divider()
        if st.button("↩︎ خروج", width="stretch"):
            st.session_state.pop("user", None)
            st.rerun()
    warn_if_data_repo_public(user)
    pages[choice](user, today)
