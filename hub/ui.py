"""Look and feel: Orange Lab colours, Arabic font, RTL, mobile-first cards.

Everything visual lives here so app.py stays about logic. Cards are plain HTML (escaped),
so they look the same on phones and desktops and need no extra packages.
"""
from __future__ import annotations

from html import escape

import streamlit as st

ORANGE = "#F26B1D"
ORANGE_SOFT = "#FFF3EA"
INK = "#1F2430"
MUTED = "#6B7280"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;800&display=swap');

/* RTL only inside the content areas. Setting it on html/body/[class*="css"] flips Streamlit's own
   layout: on phones the sidebar became a thin strip with one letter per line. */
[data-testid="stMainBlockContainer"], .block-container,
[data-testid="stSidebarUserContent"] {direction: rtl; text-align: right;}
:is([data-testid="stMainBlockContainer"], [data-testid="stSidebarUserContent"])
  :is(h1, h2, h3, h4, p, li, label, [data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"]) {text-align: right;}
/* font on the containers and text tags only: a rule on every span would also hit Streamlit's icon
   spans and print their names as text ("visibility" in the password box). */
[data-testid="stMainBlockContainer"], [data-testid="stSidebarUserContent"], .oh-card, .oh-hero,
:is([data-testid="stMainBlockContainer"], [data-testid="stSidebarUserContent"]) :is(h1, h2, h3, h4, p, li, label, input, textarea)
  {font-family: 'Cairo', system-ui, sans-serif;}
[data-testid="stMetricValue"] {direction: ltr;}

[data-testid="stMainBlockContainer"] {padding-top: 3.6rem; padding-bottom: 3rem; max-width: 1100px;}
h1, h2, h3 {color: %(ink)s; font-weight: 800 !important;}

/* bordered containers = cards */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {
  border-radius: 16px !important; border-color: #F1E4DA !important; background: #fff;
  box-shadow: 0 1px 2px rgba(31,36,48,.04), 0 4px 14px rgba(242,107,29,.06);
}
.stButton > button, .stFormSubmitButton > button, .stLinkButton > a {border-radius: 12px; font-weight: 700;}
[data-testid="stTabs"] button p {font-size: 1rem; font-weight: 700;}

/* sidebar */
[data-testid="stSidebar"] {background: linear-gradient(180deg, %(soft)s 0%%, #FFFFFF 55%%);}
[data-testid="stSidebar"] [role="radiogroup"] {gap: 4px;}
[data-testid="stSidebar"] [role="radiogroup"] label {
  width: 100%%; padding: 8px 12px; border-radius: 12px; margin: 0; transition: background .15s;
}
[data-testid="stSidebar"] [role="radiogroup"] label:hover {background: #FFE6D5;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {background: %(orange)s;}
[data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p {color: #fff !important; font-weight: 700;}

/* brand + hero */
.oh-brand {display: flex; align-items: center; gap: 10px; margin: 4px 0 14px;}
.oh-logo {width: 40px; height: 40px; border-radius: 12px; background: %(orange)s; color: #fff;
  display: grid; place-items: center; font-weight: 800; font-size: 20px; box-shadow: 0 4px 12px rgba(242,107,29,.35);}
.oh-brand b {font-size: 18px; color: %(ink)s; display: block; line-height: 1.2;}
.oh-brand small {color: %(muted)s;}
.oh-user {background: #fff; border: 1px solid #F1E4DA; border-radius: 12px; padding: 8px 12px; margin-bottom: 12px;}
.oh-user b {display: block; color: %(ink)s;}
.oh-user span {color: %(orange)s; font-size: 13px; font-weight: 700;}

.oh-hero {background: linear-gradient(135deg, %(orange)s 0%%, #FF9A4D 100%%); color: #fff; border-radius: 20px;
  padding: 18px 20px; margin-bottom: 14px; box-shadow: 0 8px 24px rgba(242,107,29,.25); direction: rtl; text-align: right;}
.oh-hero h2 {color: #fff !important; margin: 0; font-size: 1.45rem; padding: 0;}
.oh-hero p {margin: 4px 0 0; opacity: .92; font-size: .95rem;}

/* dashboard cards */
.oh-card {background: #fff; border: 1px solid #F1E4DA; border-radius: 16px; padding: 14px 16px; margin-bottom: 12px;
  box-shadow: 0 1px 2px rgba(31,36,48,.04), 0 4px 14px rgba(242,107,29,.06); direction: rtl; text-align: right;}
.oh-card-h {display: flex; align-items: center; gap: 8px; margin-bottom: 10px;}
.oh-ico {width: 34px; height: 34px; border-radius: 10px; background: %(soft)s; display: grid; place-items: center; font-size: 18px;}
.oh-card-h b {font-size: 1.05rem; color: %(ink)s;}
.oh-kpis {display: grid; grid-template-columns: repeat(auto-fit, minmax(96px, 1fr)); gap: 8px;}
.oh-kpi {background: #FAFAFB; border-radius: 12px; padding: 10px 12px;}
.oh-kpi .v {font-size: 1.6rem; font-weight: 800; color: %(ink)s; direction: ltr; text-align: right; line-height: 1.2;}
.oh-kpi .l {font-size: .82rem; color: %(muted)s;}
.oh-kpi .n {font-size: .78rem; color: %(muted)s;}
.oh-kpi.good {background: #ECFDF3;} .oh-kpi.good .v {color: #067647;}
.oh-kpi.warn {background: #FFF7E6;} .oh-kpi.warn .v {color: #B54708;}
.oh-kpi.bad {background: #FEF0EF;} .oh-kpi.bad .v {color: #C01048;}
.oh-note {margin-top: 10px; font-size: .85rem; color: %(muted)s;}
.oh-alert {margin-top: 10px; font-size: .88rem; background: #FEF0EF; color: #9F1239; border-radius: 10px; padding: 8px 10px;}
.oh-off {display: flex; align-items: center; gap: 8px; color: %(muted)s; font-size: .9rem;}
.oh-dot {width: 8px; height: 8px; border-radius: 50%%; background: #D0D5DD; flex: none;}

/* login */
.oh-login {text-align: center; margin: 8px 0 18px; direction: rtl;}
.oh-login .oh-logo {width: 64px; height: 64px; font-size: 30px; margin: 0 auto 10px; border-radius: 18px;}
.oh-login h1 {font-size: 1.7rem; margin: 0; padding: 0; text-align: center !important;}
.oh-login p {color: %(muted)s; margin: 4px 0 0; text-align: center !important;}

@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] {padding-left: .8rem; padding-right: .8rem;}
  .oh-hero h2 {font-size: 1.25rem;}
  [data-testid="stMainBlockContainer"] h2 {font-size: 1.35rem;}
  .oh-kpi .v {font-size: 1.4rem;}
}
</style>
""" % {"orange": ORANGE, "soft": ORANGE_SOFT, "ink": INK, "muted": MUTED}

ROLE_AR = {"admin": "مدير", "reviewer": "مراجع", "staff": "موظف", "doctor": "طبيب"}


def inject_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def brand(sub: str = "بوابة معمل أورانج") -> None:
    st.markdown(f'<div class="oh-brand"><div class="oh-logo">O</div><div><b>Orange Hub</b>'
                f'<small>{escape(sub)}</small></div></div>', unsafe_allow_html=True)


def user_chip(name: str, role: str, branch_label: str = "") -> None:
    extra = f" · {escape(branch_label)}" if branch_label else ""
    st.markdown(f'<div class="oh-user"><b>{escape(name)}</b><span>{escape(ROLE_AR.get(role, role))}{extra}</span></div>',
                unsafe_allow_html=True)


def hero(title: str, subtitle: str = "") -> None:
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.markdown(f'<div class="oh-hero"><h2>{escape(title)}</h2>{sub}</div>', unsafe_allow_html=True)


def login_header() -> None:
    st.markdown('<div class="oh-login"><div class="oh-logo">O</div><h1>Orange Hub</h1>'
                '<p>بوابة معمل أورانج · الفرعين في مكان واحد</p></div>', unsafe_allow_html=True)


def kpi(label: str, value, tone: str = "", note: str = "") -> str:
    n = f'<div class="n">{escape(note)}</div>' if note else ""
    v = f"{value:,}" if isinstance(value, int) else escape(str(value))
    return f'<div class="oh-kpi {escape(tone)}"><div class="v">{v}</div><div class="l">{escape(label)}</div>{n}</div>'


def tone(n: int, bad_if_any: bool = False, warn_if_any: bool = False) -> str:
    if n and bad_if_any:
        return "bad"
    if n and warn_if_any:
        return "warn"
    return ""


def card(icon: str, title: str, kpis: list[str] | None = None, note: str = "", alert: str = "",
         off: str = "") -> None:
    """One dashboard section. `off` = the source is not connected (shows a quiet line instead of numbers)."""
    head = f'<div class="oh-card-h"><div class="oh-ico">{escape(icon)}</div><b>{escape(title)}</b></div>'
    if off:
        body = f'<div class="oh-off"><span class="oh-dot"></span>{escape(off)}</div>'
    else:
        body = '<div class="oh-kpis">' + "".join(kpis or []) + "</div>"
        if alert:
            body += f'<div class="oh-alert">{escape(alert)}</div>'
        if note:
            body += f'<div class="oh-note">{escape(note)}</div>'
    st.markdown(f'<div class="oh-card">{head}{body}</div>', unsafe_allow_html=True)
