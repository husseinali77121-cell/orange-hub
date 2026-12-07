"""Technical + interpretation check of a lab report before it goes to the patient.

Input: the report as text (pasted, or pulled out of the Real Lab PDF by `pdf_text`).
Output: a list of Issue (level error 🔴 / warn 🟡 / info 🔵) and suggested interpretation lines.

What it checks
  1. Per test (from Laboratory-Report-Auditor): unknown / misspelled name, wrong or missing reference range,
     range of the other sex, range written in another unit, wrong unit, value that only fits another unit,
     impossible value (typing error), critical value, flag that does not match the value.
  2. Between tests of the same panel: CBC indices (MCV / MCH / MCHC from RBC, Hb, Hct), differential = 100 %,
     absolute counts = WBC x %, lipid profile (Friedewald, VLDL, non-HDL, ratios, HDL/LDL > TC, TG >= 400),
     LFT (direct > total bilirubin, albumin >= total protein, globulin, A/G), Urea vs BUN, anion gap,
     glucose vs HbA1c, TSH vs FT4, sex-only tests, the same test twice with different values,
     mixed units inside one panel.
  3. Interpretation: the written comment says something the numbers contradict (normal / anemia / diabetes /
     hypo- or hyper-thyroid / microcytic...), and a suggested interpretation is built from the numbers.

Every tolerance and cut-off is a constant below so the lab can change it. Numbers marked GUESS need review.
"""
from __future__ import annotations

import difflib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "reference_ranges.json"

ERROR, WARN, INFO = "error", "warn", "info"
LEVEL_AR = {ERROR: "🔴 غلط لازم يتصلّح", WARN: "🟡 راجعه", INFO: "🔵 للعلم"}

# ── Tolerances (GUESS: review with the lab) ─────────────────────────────
TOL_MCV = 3.0          # fL between reported MCV and Hct*10/RBC
TOL_MCH = 1.5          # pg
TOL_MCHC = 1.5         # g/dL
MCHC_SUSPECT = 37.0    # above this: lipemia / cold agglutinin / spherocytes / Hb or Hct error
TOL_DIFF_SUM = 2.0     # % around 100
TOL_ABS = 0.15         # relative, absolute count vs WBC x %
TOL_LDL = 10.0         # mg/dL (or 10 %) between reported LDL and Friedewald
TOL_CALC = 3.0         # mg/dL for VLDL / non-HDL
TOL_RATIO = 0.2
TOL_PROTEIN = 0.2      # g/dL globulin
TOL_BIL = 0.1          # mg/dL indirect bilirubin
ANION_GAP = (3, 20)    # mmol/L, Na - (Cl + HCO3)
UREA_PER_BUN = 2.14


@dataclass
class Row:
    name: str
    value_raw: str
    unit: str = ""
    ref: str = ""
    flag: str = ""
    canonical: str | None = None
    value: float | None = None   # in the unit as written
    line: str = ""


@dataclass
class Issue:
    level: str
    kind: str
    test: str
    msg: str
    fix: str = ""
    source: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Result:
    rows: list[Row]
    issues: list[Issue]
    interpretation: list[str]
    comments: list[str] = field(default_factory=list)
    unread_lines: list[str] = field(default_factory=list)

    def counts(self) -> dict:
        return {lv: sum(i.level == lv for i in self.issues) for lv in (ERROR, WARN, INFO)}

    def summary(self) -> dict:
        """What is saved on the report in the hub (no PDF, only the findings)."""
        return {"counts": self.counts(), "tests_read": len(self.rows),
                "issues": [i.as_dict() for i in self.issues], "interpretation": self.interpretation}


# ── Reference data ──────────────────────────────────────────────────────
_DB: dict | None = None


def db() -> dict:
    global _DB
    if _DB is None:
        _DB = json.loads(DATA.read_text(encoding="utf-8"))
        _DB["by_name"] = {t["canonical_name"]: t for t in _DB["tests"]}
        look = {}
        for t in _DB["tests"]:
            look[_key(t["canonical_name"])] = t["canonical_name"]
            for a in t.get("aliases", []):
                look[_key(a)] = t["canonical_name"]
        _DB["lookup"] = look
    return _DB


def _key(s: str) -> str:
    s = s.strip().lower().replace("µ", "u").replace("μ", "u")
    s = re.sub(r"[\s:]+", " ", s).strip(" .:-")
    return s


def canonical(raw: str) -> tuple[str | None, str | None]:
    """(canonical name, suggestion when the name looks misspelled)."""
    k = _key(raw)
    look = db()["lookup"]
    if k in look:
        return look[k], None
    k2 = re.sub(r"\s*\(.*?\)\s*", " ", k).strip()  # "Hemoglobin (Hb)" -> "hemoglobin"
    if k2 in look:
        return look[k2], None
    m = difflib.get_close_matches(k, look.keys(), n=1, cutoff=0.82)
    return None, (look[m[0]] if m else None)


def norm_unit(u: str) -> str:
    u = (u or "").strip().lower().replace("μ", "u").replace("µ", "u").replace(" ", "")
    u = u.replace("³", "^3").replace("⁶", "^6").replace("⁹", "^9").replace("¹²", "^12")
    u = re.sub(r"^(cells|cell)?/(cumm|cmm|mm\^?3|ul)$", "/ul", u)
    u = u.replace("million/", "10^6/").replace("thousand/", "10^3/")
    u = u.replace("x10", "10").replace("×10", "10").replace("*", "^").replace("10e", "10^")
    u = re.sub(r"10\^?3/(ul|mm\^?3|cmm|cumm)", "10^3/ul", u)
    u = re.sub(r"10\^?6/(ul|mm\^?3|cmm|cumm)", "10^6/ul", u)
    u = re.sub(r"10\^?9/l", "10^3/ul", u)     # 10^9/L == 10^3/uL
    u = re.sub(r"10\^?12/l", "10^6/ul", u)    # 10^12/L == 10^6/uL
    u = u.replace("gm/dl", "g/dl").replace("mg%", "mg/dl").replace("gm%", "g/dl").replace("g%", "g/dl")
    u = u.replace("iu/l", "u/l").replace("miu/l", "uiu/ml").replace("mu/l", "uiu/ml")
    return u


# ── Parsing ─────────────────────────────────────────────────────────────
NUM = r"[-+]?\d+(?:[.,]\d+)?"
RANGE_RE = re.compile(rf"(?<![\d.])({NUM})\s*(?:-|–|—|to)\s*({NUM})(?![\d.])", re.I)
LT_RE = re.compile(rf"(?:<|≤|<=|up\s*to|less\s*than|till)\s*({NUM})", re.I)
GT_RE = re.compile(rf"(?:>|≥|>=|more\s*than|above)\s*({NUM})", re.I)
VALUE_RE = re.compile(rf"^(?:[<>]=?\s*)?{NUM}$")
FLAG_WORDS = {"h": "H", "high": "H", "hi": "H", "مرتفع": "H", "↑": "H", "*h": "H",
              "l": "L", "low": "L", "lo": "L", "منخفض": "L", "↓": "L", "*l": "L",
              "n": "N", "normal": "N", "طبيعي": "N"}
COMMENT_HEAD = re.compile(r"^\s*(comments?|interpretation|note|notes|remarks?|impression|التعليق|ملاحظ[ةه]|التفسير)\b", re.I)


def _f(s: str) -> float | None:
    s = (s or "").strip().lstrip("<>=").strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_range(text: str) -> tuple[float | None, float | None]:
    if not text:
        return None, None
    m = RANGE_RE.search(text)
    if m:
        return _f(m.group(1)), _f(m.group(2))
    m = LT_RE.search(text)
    if m:
        return None, _f(m.group(1))
    m = GT_RE.search(text)
    if m:
        return _f(m.group(1)), None
    return None, None


def _match_name(line: str) -> tuple[str | None, str, str]:
    """Longest known test name at the start of a line -> (canonical, written name, rest of line)."""
    low = line.lower()
    best = None
    for alias, canon in db()["lookup"].items():
        if low.startswith(alias) and (len(low) == len(alias) or not low[len(alias)].isalnum()):
            if best is None or len(alias) > len(best[0]):
                best = (alias, canon)
    if best and best[1] == "Calcium" and re.match(r"^\s*(125|19[-.]9|15[-.]3|72[-.]4|27[-.]29)\b", line[len(best[0]):]):
        return None, "", line  # CA 125 / CA 19-9 tumour markers, not calcium
    if best:
        n = len(best[0])
        return best[1], line[:n].strip(), line[n:].strip(" :\t")
    return None, "", line


def _split_rest(rest: str) -> tuple[str, str, str, str]:
    """'11.0 L g/dL 13 - 17'  ->  value, unit, ref, flag."""
    toks = rest.split()
    if not toks:
        return "", "", "", ""
    value = toks.pop(0)
    if value in ("<", ">", "<=", ">=") and toks:
        value += toks.pop(0)
    flag = ""
    if toks and toks[0].lower() in FLAG_WORDS:
        flag = toks.pop(0)
    rest2 = " ".join(toks)
    m = RANGE_RE.search(rest2) or LT_RE.search(rest2) or GT_RE.search(rest2)
    if m:
        unit, ref, after = rest2[:m.start()].strip(), rest2[m.start():m.end()].strip(), rest2[m.end():].strip()
        if after:
            a = after.split()
            if a[0].lower() in FLAG_WORDS and not flag:
                flag = a.pop(0)
            if a and not unit:
                unit = " ".join(a)  # "13-17 g/dL"
    else:
        unit, ref = rest2, ""
        u = unit.split()
        if u and u[-1].lower() in FLAG_WORDS and not flag:
            flag = u.pop()
            unit = " ".join(u)
    return value, unit.strip(" ()[]"), ref, flag


def parse_text(text: str) -> tuple[list[Row], list[str], list[str]]:
    """Report text -> (rows, comment lines, lines that look like results but were not understood).

    Each result line: NAME  VALUE  [FLAG]  UNIT  RANGE  [FLAG]  (tabs, 2+ spaces or single spaces).
    Lines after a 'Comment:' / 'Interpretation:' heading are kept as the written interpretation.
    """
    rows, comments, unread = [], [], []
    in_comment = False
    for raw in (text or "").splitlines():
        line = raw.replace("‏", "").replace("‎", "").strip()
        if not line:
            continue
        if COMMENT_HEAD.match(line):
            in_comment = True
            body = COMMENT_HEAD.sub("", line).strip(" :-")
            if body:
                comments.append(body)
            continue
        parts = [p.strip() for p in re.split(r"\t+|\s{2,}", line) if p.strip()]
        canon, written, rest = _match_name(line)
        if canon is None and len(parts) >= 2 and VALUE_RE.match(parts[1].replace(",", ".")):
            written, rest = parts[0], " ".join(parts[1:])
            canon, _ = canonical(written)
            canon = canon or ""
        if canon is not None:
            value, unit, ref, flag = _split_rest(rest)
            if value and (VALUE_RE.match(value.replace(",", ".")) or value.lower() in ("negative", "positive", "nil")):
                in_comment = False
                rows.append(Row(name=written, value_raw=value, unit=unit, ref=ref, flag=flag,
                                canonical=canon or None, value=_f(value) if VALUE_RE.match(value.replace(",", ".")) else None,
                                line=line))
                continue
        if in_comment or len(line.split()) >= 5 and not re.search(NUM, line):
            comments.append(line)
        elif re.search(NUM, line) and RANGE_RE.search(line):
            unread.append(line)
    return rows, comments, unread


# ── Checks ──────────────────────────────────────────────────────────────
def expected_range(t: dict, age: float | None, sex: str | None) -> tuple[float | None, float | None, dict | None]:
    best, score = None, -1
    for r in t.get("ranges", []):
        if age is not None and not (r.get("age_min", 0) <= age <= r.get("age_max", 120)):
            continue
        s = r.get("sex", "any")
        sc = 1 if s == "any" else (2 if sex and s == sex else -1)
        if sc > score:
            best, score = r, sc
    if best is None:
        return None, None, None
    return best.get("low"), best.get("high"), best


def _close(a, b, tol_abs=0.0, tol_rel=0.0) -> bool:
    if a is None or b is None:
        return True
    return abs(a - b) <= max(tol_abs, tol_rel * max(abs(a), abs(b)))


def _fmt(x) -> str:
    if x is None:
        return "—"
    return f"{x:.2f}".rstrip("0").rstrip(".")


class _Ctx:
    def __init__(self, rows: list[Row], age, sex):
        self.rows, self.age, self.sex = rows, age, sex
        self.issues: list[Issue] = []
        self.v: dict[str, float] = {}       # canonical -> value converted to the base unit
        self.flags: dict[str, str] = {}     # canonical -> H / L / N by the approved range
        self.units: dict[str, str] = {}

    def add(self, level, kind, test, msg, fix="", source=""):
        self.issues.append(Issue(level, kind, test, msg, fix, source))


def _row_checks(c: _Ctx, r: Row, any_flags: bool):
    t = db()["by_name"].get(r.canonical or "")
    if t is None:
        cn, sug = canonical(r.name)
        if sug:
            c.add(WARN, "اسم تحليل مكتوب غلط", r.name, f"الاسم «{r.name}» مش معروف، غالباً قصدك «{sug}».",
                  "صحّح الاسم في قالب ريال لاب.", "LOINC naming")
            t = db()["by_name"][sug]
            r.canonical = sug
        else:
            c.add(INFO, "تحليل مش في قاعدة المرجع", r.name, "اتقرا بس مفيش له رينج معتمد في البرنامج، فمش هيتفحص.",
                  "ضيفه في data/reference_ranges.json لو عايزه يتفحص.")
            return
    name, base_unit = t["canonical_name"], t.get("unit", "")
    if t.get("sex_only") and c.sex and c.sex != t["sex_only"]:
        c.add(ERROR, "تحليل مش مناسب لنوع المريض", name,
              f"{name} تحليل {'رجالة' if t['sex_only'] == 'M' else 'ستات'} بس، والمريض مسجّل {'ذكر' if c.sex == 'M' else 'أنثى'}.",
              "اتأكد من نوع المريض في التسجيل أو من التحليل المطلوب (احتمال تبديل عينة أو ملف).")
    val = r.value
    nu, nb = norm_unit(r.unit), norm_unit(base_unit)
    alts = {norm_unit(a["unit"]): a["factor"] for a in t.get("alt_units", [])}
    factor = 1.0
    if r.unit and nu != nb:
        if nu in alts:
            factor = alts[nu]
        else:
            c.add(ERROR, "وحدة غلط", name, f"الوحدة المكتوبة «{r.unit}» مش وحدة {name} المعتمدة «{base_unit}».",
                  f"صحّح الوحدة لـ {base_unit} (ولو النتيجة فعلاً بوحدة تانية حوّل النتيجة والرينج مع بعض).", "IFCC units")
    elif not r.unit and base_unit:
        c.add(WARN, "وحدة ناقصة", name, "النتيجة مكتوبة من غير وحدة.", f"اكتب الوحدة {base_unit}.")
    base_val = val / factor if (val is not None and factor) else None

    # value that fits another unit better than the written one (e.g. glucose 5.6 written as mg/dL)
    lo_abs, hi_abs = t.get("absurd_low"), t.get("absurd_high")
    if base_val is not None and lo_abs is not None and not (lo_abs <= base_val <= hi_abs):
        fit = [u for u, f in alts.items() if lo_abs <= val / f <= hi_abs] if factor == 1.0 else []
        if fit:
            c.add(ERROR, "النتيجة بوحدة غير المكتوبة", name,
                  f"{_fmt(val)} {r.unit or base_unit} رقم مستحيل، لكنه منطقي لو الوحدة {fit[0]} "
                  f"(= {_fmt(val / alts[fit[0]])} {base_unit}).", "راجع وحدة الجهاز والقالب.", "IFCC units")
        else:
            c.add(ERROR, "نتيجة مستحيلة (غلط كتابة؟)", name,
                  f"{_fmt(val)} {r.unit or base_unit} برا الحدود اللي ممكن تحصل ({_fmt(lo_abs)}–{_fmt(hi_abs)} {base_unit}).",
                  "راجع الرقم على الجهاز: علامة عشرية، صفر زيادة، أو نتيجة مريض تاني.")
        base_val = None
        val = None  # no flag / critical check on a number we know is wrong
    if base_val is not None:
        c.v.setdefault(name, base_val)
        c.units[name] = nu or nb

    # reference range
    elo, ehi, rule = expected_range(t, c.age, c.sex)
    rlo, rhi = parse_range(r.ref)
    if not r.ref:
        if elo is not None or ehi is not None:
            c.add(WARN, "رينج ناقص", name, "النتيجة مكتوبة من غير Reference range.",
                  f"الرينج المعتمد: {_fmt(elo)}–{_fmt(ehi)} {base_unit}.", "CLSI EP28-A3c")
    elif rlo is None and rhi is None:
        c.add(WARN, "رينج مش مفهوم", name, f"الرينج «{r.ref}» مش مقروء كأرقام.")
    else:
        rlo_b = rlo / factor if rlo is not None else None
        rhi_b = rhi / factor if rhi is not None else None
        same = _close(rlo_b, elo, 0.01, 0.02) and _close(rhi_b, ehi, 0.01, 0.02)
        if not same:
            other = None
            for rr in t.get("ranges", []):  # the range of the other sex / age group?
                if rr is not rule and _close(rlo_b, rr.get("low"), 0.01, 0.02) and _close(rhi_b, rr.get("high"), 0.01, 0.02):
                    other = rr
            in_alt = next((u for u, f in alts.items() if u != nu and _close(rlo, (elo or 0) * f, 0.01, 0.03)
                           and _close(rhi, (ehi or 0) * f, 0.01, 0.03)), None) if factor == 1.0 else None
            if other and other.get("sex", "any") != "any" and c.sex and other["sex"] != c.sex:
                c.add(ERROR, "رينج النوع التاني", name,
                      f"الرينج المكتوب {r.ref} ده رينج {'الرجالة' if other['sex'] == 'M' else 'الستات'}، والمريض "
                      f"{'ذكر' if c.sex == 'M' else 'أنثى'}.", f"الصح: {_fmt(elo)}–{_fmt(ehi)} {base_unit}.", "CLSI EP28-A3c")
            elif other:
                c.add(ERROR, "رينج سن تاني", name,
                      f"الرينج المكتوب {r.ref} لسن {other.get('age_min')}–{other.get('age_max')}، والمريض سنه {_fmt(c.age)}.",
                      f"الصح: {_fmt(elo)}–{_fmt(ehi)} {base_unit}.", "CLSI EP28-A3c")
            elif in_alt:
                c.add(ERROR, "الرينج بوحدة تانية غير النتيجة", name,
                      f"النتيجة بـ {r.unit or base_unit} والرينج {r.ref} مكتوب بـ {in_alt}.",
                      "خلي النتيجة والرينج بنفس الوحدة.", "IFCC units")
            elif elo is not None or ehi is not None:
                c.add(WARN, "رينج مختلف عن المعتمد", name,
                      f"المكتوب {r.ref}، والمعتمد في البرنامج {_fmt(elo)}–{_fmt(ehi)} {base_unit}.",
                      "لو ده رينج الكيت بتاعكم حدّثه في قاعدة المرجع، لو لأ صحّح القالب.", "CLSI EP28-A3c")
    # flag vs value, using the range written on the report when there is one
    lo, hi = (rlo, rhi) if (rlo is not None or rhi is not None) else ((elo * factor if elo is not None else None),
                                                                    (ehi * factor if ehi is not None else None))
    if val is not None and (lo is not None or hi is not None):
        calc = "L" if lo is not None and val < lo else ("H" if hi is not None and val > hi else "N")
        c.flags[name] = calc
        given = FLAG_WORDS.get(r.flag.lower(), "N") if r.flag else "N"
        if any_flags and given != calc:
            c.add(ERROR if calc != "N" or given != "N" else WARN, "Flag مش مطابق للنتيجة", name,
                  f"النتيجة {_fmt(val)} والرينج {r.ref or f'{_fmt(lo)}–{_fmt(hi)}'}: المفروض "
                  f"{ {'H': 'مرتفع H', 'L': 'منخفض L', 'N': 'من غير علامة'}[calc] }، والمكتوب «{r.flag or 'من غير علامة'}».",
                  "خلّي ريال لاب يحسب الـ Flag لوحده من الرينج، ومتكتبوش بإيدك.")
    # critical
    cl, ch = t.get("critical_low"), t.get("critical_high")
    if base_val is not None and ((cl is not None and base_val <= cl) or (ch is not None and base_val >= ch)):
        c.add(WARN, "قيمة حرجة", name, f"{_fmt(base_val)} {base_unit} في النطاق الحرج (≤{_fmt(cl)} أو ≥{_fmt(ch)}).",
              "لازم تبليغ تليفوني للطبيب وتسجيل مين بلّغ مين وإمتى قبل التسليم.", "CLSI GP47")


def _cross_checks(c: _Ctx):
    v = c.v.get
    # duplicates
    seen: dict[str, float] = {}
    for r in c.rows:
        if r.canonical and r.value is not None:
            if r.canonical in seen and not _close(seen[r.canonical], r.value, 0.01, 0.01):
                c.add(ERROR, "نفس التحليل مكتوب مرتين بنتيجتين", r.canonical,
                      f"{_fmt(seen[r.canonical])} و {_fmt(r.value)}.", "سيب نتيجة واحدة بس (الصح).")
            seen.setdefault(r.canonical, r.value)
    # mixed units inside the lipid profile
    lip = {n: c.units[n] for n in ("Total Cholesterol", "Triglycerides", "HDL", "LDL") if n in c.units}
    if len(set(lip.values())) > 1:
        c.add(ERROR, "وحدات مختلفة جوه نفس البروفايل", "Lipid Profile",
              "تحاليل الدهون مش كلها بنفس الوحدة: " + "، ".join(f"{k} {u}" for k, u in lip.items()),
              "وحّد الوحدة (mg/dL) لكل البروفايل.")

    # CBC indices
    rbc, hb, hct = v("RBC"), v("Hemoglobin"), v("Hematocrit")
    if rbc and hct and v("MCV") is not None:
        calc = hct * 10 / rbc
        if not _close(calc, v("MCV"), TOL_MCV):
            c.add(ERROR, "CBC: المؤشرات مش متطابقة", "MCV",
                  f"MCV المكتوب {_fmt(v('MCV'))} لكن Hct×10÷RBC = {_fmt(calc)} fL.",
                  "واحد من RBC / Hct / MCV اتكتب غلط أو اتنقل من مريض تاني.", "ICSH")
    if rbc and hb and v("MCH") is not None:
        calc = hb * 10 / rbc
        if not _close(calc, v("MCH"), TOL_MCH):
            c.add(ERROR, "CBC: المؤشرات مش متطابقة", "MCH",
                  f"MCH المكتوب {_fmt(v('MCH'))} لكن Hb×10÷RBC = {_fmt(calc)} pg.", "راجع Hb و RBC و MCH.", "ICSH")
    if hb and hct and v("MCHC") is not None:
        calc = hb * 100 / hct
        if not _close(calc, v("MCHC"), TOL_MCHC):
            c.add(ERROR, "CBC: المؤشرات مش متطابقة", "MCHC",
                  f"MCHC المكتوب {_fmt(v('MCHC'))} لكن Hb×100÷Hct = {_fmt(calc)} g/dL.", "راجع Hb و Hct و MCHC.", "ICSH")
    mchc = v("MCHC") or (hb * 100 / hct if hb and hct else None)
    if mchc and mchc > MCHC_SUSPECT:
        c.add(WARN, "CBC: MCHC عالي بشكل مش طبيعي", "MCHC",
              f"MCHC = {_fmt(mchc)} g/dL (أعلى من {MCHC_SUSPECT}). ده غالباً مش حقيقي.",
              "اتأكد من: عينة دهنية (lipemia)، cold agglutinin (سخّن العينة 37° وأعد)، spherocytes على الشريحة.", "ICSH")
    diff = [n for n in ("Neutrophils%", "Lymphocytes%", "Monocytes%", "Eosinophils%", "Basophils%", "Bands%") if v(n) is not None]
    if len(diff) >= 4:
        s = sum(v(n) for n in diff)
        if abs(s - 100) > TOL_DIFF_SUM:
            c.add(ERROR, "CBC: الـ Differential مش مجموعه 100", "Differential",
                  f"مجموع {' + '.join(diff)} = {_fmt(s)}%.", "راجع العدّ أو النقل من الجهاز.")
    wbc = v("WBC")
    if wbc:
        for n in ("Neutrophils", "Lymphocytes", "Monocytes", "Eosinophils", "Basophils"):
            p, a = v(n + "%"), v(n + "#")
            if p is not None and a is not None:
                calc = wbc * p / 100
                if not _close(calc, a, 0.1, TOL_ABS):
                    c.add(ERROR, "CBC: العدد المطلق مش مطابق", n + "#",
                          f"{n}# المكتوب {_fmt(a)} لكن WBC×% = {_fmt(calc)}.", "راجع WBC أو النسبة.")
    # Lipid profile
    tc, tg, hdl, ldl = v("Total Cholesterol"), v("Triglycerides"), v("HDL"), v("LDL")
    if tc is not None:
        for n, x in (("HDL", hdl), ("LDL", ldl)):
            if x is not None and x >= tc:
                c.add(ERROR, "Lipid: رقم مستحيل", n, f"{n} ({_fmt(x)}) أكبر من أو يساوي الكوليسترول الكلي ({_fmt(tc)}).",
                      "واحد من الرقمين غلط أو اتبدّلوا.")
        if hdl is not None and ldl is not None and hdl + ldl > tc + 5:
            c.add(ERROR, "Lipid: رقم مستحيل", "Lipid Profile",
                  f"HDL + LDL = {_fmt(hdl + ldl)} أكبر من الكوليسترول الكلي {_fmt(tc)}.", "راجع الأرقام الأربعة.")
    if None not in (tc, tg, hdl):
        if tg >= 400:
            if ldl is not None and _close(ldl, tc - hdl - tg / 5, 3):
                c.add(ERROR, "Lipid: LDL محسوب والدهون الثلاثية ≥ 400", "LDL",
                      f"TG = {_fmt(tg)}: معادلة Friedewald مش صالحة فوق 400، والـ LDL المكتوب شكله محسوب بيها.",
                      "اقيس LDL مباشر (Direct LDL) أو استخدم معادلة Martin/Sampson واكتب ده في التقرير.", "NCEP ATP III")
        else:
            calc = tc - hdl - tg / 5
            if calc < 0:
                c.add(ERROR, "Lipid: LDL المحسوب بالسالب", "LDL", f"TC − HDL − TG/5 = {_fmt(calc)}.", "في رقم غلط في البروفايل.")
            elif ldl is not None and not _close(ldl, calc, TOL_LDL, 0.10):
                c.add(WARN, "Lipid: الـ LDL مش ماشي مع الباقي", "LDL",
                      f"LDL المكتوب {_fmt(ldl)}، و Friedewald (TC − HDL − TG/5) = {_fmt(calc)}.",
                      "لو الـ LDL مقاس مباشر (direct) الفرق ده عادي، اكتب «Direct» جنبه. لو محسوب: في رقم غلط.", "Friedewald 1972")
        if v("VLDL") is not None and tg < 400 and not _close(v("VLDL"), tg / 5, TOL_CALC):
            c.add(ERROR, "Lipid: VLDL غلط", "VLDL", f"VLDL المكتوب {_fmt(v('VLDL'))} و TG/5 = {_fmt(tg / 5)}.", "صحّح الحساب.")
    if tc is not None and hdl:
        if v("Non-HDL") is not None and not _close(v("Non-HDL"), tc - hdl, TOL_CALC):
            c.add(ERROR, "Lipid: Non-HDL غلط", "Non-HDL", f"المكتوب {_fmt(v('Non-HDL'))} و TC − HDL = {_fmt(tc - hdl)}.", "صحّح الحساب.")
        if v("TC/HDL Ratio") is not None and not _close(v("TC/HDL Ratio"), tc / hdl, TOL_RATIO):
            c.add(ERROR, "Lipid: النسبة غلط", "TC/HDL Ratio", f"المكتوب {_fmt(v('TC/HDL Ratio'))} و TC÷HDL = {_fmt(tc / hdl)}.", "صحّح الحساب.")
    if ldl is not None and hdl and v("LDL/HDL Ratio") is not None and not _close(v("LDL/HDL Ratio"), ldl / hdl, TOL_RATIO):
        c.add(ERROR, "Lipid: النسبة غلط", "LDL/HDL Ratio", f"المكتوب {_fmt(v('LDL/HDL Ratio'))} و LDL÷HDL = {_fmt(ldl / hdl)}.", "صحّح الحساب.")
    # LFT
    tb, db_, ib = v("Total Bilirubin"), v("Direct Bilirubin"), v("Indirect Bilirubin")
    if tb is not None and db_ is not None:
        if db_ > tb:
            c.add(ERROR, "LFT: رقم مستحيل", "Direct Bilirubin", f"Direct ({_fmt(db_)}) أكبر من Total ({_fmt(tb)}).", "الرقمين متبدّلين أو واحد غلط.")
        elif ib is not None and not _close(ib, tb - db_, TOL_BIL):
            c.add(ERROR, "LFT: Indirect bilirubin غلط", "Indirect Bilirubin", f"المكتوب {_fmt(ib)} و Total − Direct = {_fmt(tb - db_)}.", "صحّح الحساب.")
    tp, alb, glob = v("Total Protein"), v("Albumin"), v("Globulin")
    if tp is not None and alb is not None:
        if alb >= tp:
            c.add(ERROR, "LFT: رقم مستحيل", "Albumin", f"Albumin ({_fmt(alb)}) أكبر من أو يساوي Total protein ({_fmt(tp)}).", "راجع الرقمين.")
        else:
            if glob is not None and not _close(glob, tp - alb, TOL_PROTEIN):
                c.add(ERROR, "LFT: Globulin غلط", "Globulin", f"المكتوب {_fmt(glob)} و TP − Alb = {_fmt(tp - alb)}.", "صحّح الحساب.")
            if v("A/G Ratio") is not None and not _close(v("A/G Ratio"), alb / (tp - alb), 0.15):
                c.add(ERROR, "LFT: A/G غلط", "A/G Ratio", f"المكتوب {_fmt(v('A/G Ratio'))} و Alb÷Glob = {_fmt(alb / (tp - alb))}.", "صحّح الحساب.")
    # Urea vs BUN, and a BUN written with a urea range (or the opposite)
    urea, bun = v("Urea"), v("BUN")
    if urea is not None and bun is not None and not _close(urea, bun * UREA_PER_BUN, 2, 0.10):
        c.add(ERROR, "Urea و BUN مش متطابقين", "Urea", f"Urea {_fmt(urea)} و BUN×2.14 = {_fmt(bun * UREA_PER_BUN)}.",
              "Urea = BUN × 2.14. واحد منهم غلط.")
    for r in c.rows:
        lo, hi = parse_range(r.ref)
        if r.canonical == "BUN" and hi and hi >= 35:
            c.add(ERROR, "BUN متكتب برينج Urea", "BUN", f"الرينج {r.ref} ده رينج Urea مش BUN (BUN حوالي 7–20).",
                  "يا إما الاسم يبقى Urea، يا إما النتيجة تتقسم على 2.14 والرينج يبقى 7–20.")
        if r.canonical == "Urea" and hi and hi <= 25:
            c.add(ERROR, "Urea متكتب برينج BUN", "Urea", f"الرينج {r.ref} ده رينج BUN مش Urea (Urea حوالي 15–45).",
                  "يا إما الاسم يبقى BUN، يا إما الرينج يتصلّح.")
    # anion gap
    na, cl, hco3 = v("Sodium"), v("Chloride"), v("Bicarbonate")
    if None not in (na, cl, hco3):
        ag = na - cl - hco3
        if not ANION_GAP[0] <= ag <= ANION_GAP[1]:
            c.add(WARN, "Anion gap مش منطقي", "Electrolytes", f"Na − (Cl + HCO3) = {_fmt(ag)} (المعتاد {ANION_GAP[0]}–{ANION_GAP[1]}).",
                  "لو مفيش سبب إكلينيكي، راجع Na أو Cl أو HCO3 (أو عينة اتأخرت).")
    # glucose vs HbA1c (GUESS thresholds)
    a1c, fbg = v("HbA1c"), v("Fasting Glucose")
    if a1c is not None and fbg is not None:
        eag = 28.7 * a1c - 46.7
        if (a1c >= 8 and fbg < 100) or (a1c < 5.7 and fbg >= 200):
            c.add(WARN, "السكر والتراكمي مش ماشيين مع بعض", "HbA1c",
                  f"HbA1c {_fmt(a1c)}% (متوسط سكر ≈ {_fmt(eag)} mg/dL) والصايم {_fmt(fbg)}.",
                  "ممكن يكون حقيقي (علاج جديد، أنيميا، هيموجلوبين غير طبيعي)، لكن اتأكد إن العينتين لنفس المريض.", "ADA eAG")
    # TSH vs FT4
    tsh, ft4 = c.flags.get("TSH"), c.flags.get("FT4")
    if tsh and ft4 and ((tsh == "H" and ft4 == "H") or (tsh == "L" and ft4 == "L")):
        c.add(WARN, "TSH و FT4 في نفس الاتجاه", "Thyroid",
              f"TSH {'مرتفع' if tsh == 'H' else 'منخفض'} و FT4 {'مرتفع' if ft4 == 'H' else 'منخفض'} مع بعض: نادر.",
              "اتأكد من العينة، تداخل Biotin، أو قصور الغدة النخامية، قبل التسليم.")


# ── Interpretation ──────────────────────────────────────────────────────
NEG = re.compile(r"(\bno\b|\bnot\b|\bnon\b|without|negative for|rule[sd]? out|لا\s|مفيش|غير|بدون|لا يوجد)\s*\S*\s*\S*\s*$", re.I)


def _says(text: str, words: list[str]) -> bool:
    low = text.lower()
    for w in words:
        for m in re.finditer(re.escape(w), low):
            if not NEG.search(low[max(0, m.start() - 25):m.start()]):
                return True
    return False


def _glucose_category(v) -> str | None:
    a1c, fbg, pp = v("HbA1c"), v("Fasting Glucose"), v("2hPP Glucose")
    if a1c is None and fbg is None and pp is None:
        return None
    if (a1c or 0) >= 6.5 or (fbg or 0) >= 126 or (pp or 0) >= 200:
        return "diabetes"
    if (a1c or 0) >= 5.7 or (fbg or 0) >= 100 or (pp or 0) >= 140:
        return "prediabetes"
    return "normal"


def suggest(c: _Ctx) -> list[str]:
    v, out = c.v.get, []
    g = _glucose_category(v)
    if g == "diabetes":
        out.append("Glycemic status: values within the diabetic range (ADA: HbA1c ≥ 6.5 %, FPG ≥ 126, 2h ≥ 200 mg/dL); "
                   "diagnosis needs confirmation by a repeat test unless clinically obvious.")
    elif g == "prediabetes":
        out.append("Glycemic status: prediabetes range (ADA: HbA1c 5.7–6.4 %, FPG 100–125, 2h 140–199 mg/dL).")
    elif g == "normal":
        out.append("Glycemic status: within normal limits (ADA).")
    ldl, tg, hdl, tc = v("LDL"), v("Triglycerides"), v("HDL"), v("Total Cholesterol")
    if ldl is not None:
        cat = ("optimal" if ldl < 100 else "near optimal" if ldl < 130 else "borderline high" if ldl < 160
               else "high" if ldl < 190 else "very high")
        out.append(f"LDL-C {_fmt(ldl)} mg/dL: {cat} (NCEP ATP III).")
    if tg is not None and tg >= 150:
        out.append(f"Triglycerides {_fmt(tg)} mg/dL: " + ("very high (≥ 500), pancreatitis risk." if tg >= 500
                   else "high." if tg >= 200 else "borderline high.") + (" Friedewald LDL not valid (TG ≥ 400)." if tg >= 400 else ""))
    if hdl is not None and hdl < 40:
        out.append(f"HDL-C {_fmt(hdl)} mg/dL: low (< 40).")
    hb, mcv, mch = v("Hemoglobin"), v("MCV"), v("MCH")
    if c.flags.get("Hemoglobin") == "L":
        kind = ("microcytic hypochromic" if mcv and mcv < 80 and (mch is None or mch < 27)
                else "macrocytic" if mcv and mcv > 100 else "normocytic")
        line = f"Anemia (Hb {_fmt(hb)} g/dL), {kind}."
        if kind.startswith("micro") and v("RBC"):
            mentzer = mcv / v("RBC")
            line += (f" Mentzer index {_fmt(mentzer)}: " + ("< 13 suggests thalassemia trait; consider Hb electrophoresis."
                     if mentzer < 13 else "> 13 suggests iron deficiency; consider ferritin."))
        out.append(line)
    for n, hi_txt, lo_txt in (("WBC", "Leukocytosis.", "Leukopenia."), ("Platelets", "Thrombocytosis.",
                              "Thrombocytopenia: exclude platelet clumping (check smear / citrate sample).")):
        if c.flags.get(n) == "H":
            out.append(hi_txt)
        elif c.flags.get(n) == "L":
            out.append(lo_txt)
    tsh, ft4 = c.flags.get("TSH"), c.flags.get("FT4")
    if tsh == "H":
        out.append("TSH high with low FT4: primary hypothyroidism pattern." if ft4 == "L"
                   else "TSH high with normal FT4: subclinical hypothyroidism pattern." if ft4 == "N" else "TSH high.")
    elif tsh == "L":
        out.append("TSH low with high FT4: hyperthyroidism pattern." if ft4 == "H"
                   else "TSH low with normal FT4: subclinical hyperthyroidism pattern (check FT3)." if ft4 == "N" else "TSH low.")
    cr = v("Creatinine")
    if cr and c.age and c.age >= 18 and c.sex in ("M", "F"):
        k, a = (0.7, -0.241) if c.sex == "F" else (0.9, -0.302)
        egfr = 142 * min(cr / k, 1) ** a * max(cr / k, 1) ** -1.2 * 0.9938 ** c.age * (1.012 if c.sex == "F" else 1)
        stage = ("G1" if egfr >= 90 else "G2" if egfr >= 60 else "G3a" if egfr >= 45 else "G3b" if egfr >= 30
                 else "G4" if egfr >= 15 else "G5")
        out.append(f"eGFR (CKD-EPI 2021) ≈ {egfr:.0f} mL/min/1.73m² ({stage}).")
    for n in ("ALT", "AST"):
        t = db()["by_name"][n]
        _, hi, _ = expected_range(t, c.age, c.sex)
        if v(n) and hi and v(n) > 3 * hi:
            out.append(f"{n} more than 3× upper limit: significant hepatocellular injury pattern.")
    return out


def _interp_checks(c: _Ctx, comments: list[str]):
    text = " ".join(comments)
    if not text.strip():
        return
    v = c.v.get
    abnormal = [n for n, f in c.flags.items() if f != "N"]
    if abnormal and _says(text, ["within normal", "all results are normal", "normal study", "unremarkable",
                                 "النتائج طبيعية", "كله طبيعي", "طبيعي"]):
        c.add(ERROR, "التعليق بيقول طبيعي", "Interpretation",
              f"التعليق مكتوب فيه إن النتايج طبيعية، وفيه {len(abnormal)} نتيجة برا الرينج: {', '.join(abnormal)}.",
              "صحّح التعليق أو امسحه.")
    g = _glucose_category(v)
    if g:
        says_pre = _says(text, ["prediabet", "pre-diabet", "impaired fasting", "impaired glucose", "مقدمات السكر", "ما قبل السكر"])
        says_dm = _says(re.sub(r"pre-?diabet\w*", "", text.lower()), ["diabetes", "diabetic", "مريض سكر", "مرض السكر", "السكري"])
        if says_dm and g != "diabetes":
            c.add(ERROR, "التعليق بيقول سكر والأرقام مش سكر", "Interpretation",
                  f"التعليق فيه diabetes والأرقام في نطاق «{g}» حسب ADA.", "صحّح التعليق.", "ADA")
        if says_pre and g != "prediabetes":
            c.add(ERROR, "التعليق بيقول مقدمات سكر والأرقام لأ", "Interpretation",
                  f"التعليق فيه prediabetes والأرقام في نطاق «{g}» حسب ADA.", "صحّح التعليق.", "ADA")
    rules = [
        (["hypothyroid", "قصور الغدة", "خمول الغدة"], lambda: c.flags.get("TSH") == "L", "TSH منخفض (مش قصور)"),
        (["hyperthyroid", "thyrotoxicosis", "نشاط الغدة", "فرط نشاط"], lambda: c.flags.get("TSH") == "H", "TSH مرتفع (مش فرط نشاط)"),
        (["anemia", "anaemia", "أنيميا", "انيميا", "فقر دم"], lambda: c.flags.get("Hemoglobin") == "N", "الهيموجلوبين طبيعي"),
        (["microcytic", "iron deficiency", "نقص حديد"], lambda: v("MCV") is not None and v("MCV") >= 80, "MCV مش أقل من 80"),
        (["macrocytic", "b12 deficiency", "megaloblastic"], lambda: v("MCV") is not None and v("MCV") <= 100, "MCV مش أعلى من 100"),
        (["leukocytosis", "leucocytosis"], lambda: c.flags.get("WBC") in ("N", "L"), "WBC مش عالي"),
        (["leukopenia", "leucopenia"], lambda: c.flags.get("WBC") in ("N", "H"), "WBC مش واطي"),
        (["thrombocytopenia"], lambda: c.flags.get("Platelets") in ("N", "H"), "الصفايح مش واطية"),
        (["hyperlipid", "dyslipid", "hypercholesterol", "ارتفاع الدهون", "ارتفاع الكوليسترول"],
         lambda: all(c.flags.get(n) in (None, "N") for n in ("Total Cholesterol", "Triglycerides", "LDL"))
         and any(n in c.flags for n in ("Total Cholesterol", "Triglycerides", "LDL")), "الدهون كلها في الرينج"),
        (["renal impairment", "kidney failure", "renal failure", "فشل كلوي", "قصور الكلى"],
         lambda: c.flags.get("Creatinine") == "N", "الكرياتينين طبيعي"),
    ]
    for words, contradicts, why in rules:
        if _says(text, words) and contradicts():
            c.add(ERROR, "الـ interpretation عكس النتيجة", "Interpretation", f"التعليق فيه «{words[0]}» لكن {why}.",
                  "صحّح التعليق.")


def check(text_or_rows, age: float | None = None, sex: str | None = None, comments: list[str] | None = None) -> Result:
    """Main entry. `sex`: 'M' / 'F' / None. `age` in years."""
    unread: list[str] = []
    if isinstance(text_or_rows, str):
        rows, comments_found, unread = parse_text(text_or_rows)
        comments = (comments or []) + comments_found
    else:
        rows = list(text_or_rows)
    c = _Ctx(rows, age, sex)
    any_flags = any(r.flag for r in rows)
    for r in rows:
        _row_checks(c, r, any_flags)
    _cross_checks(c)
    _interp_checks(c, comments or [])
    if sex not in ("M", "F") or age is None:
        c.add(INFO, "بيانات المريض ناقصة", "المريض", "السن أو النوع مش متحدد، فالرينجات اتفحصت على العموم.",
              "حدّد السن والنوع عشان يتفحص رينج النوع والسن.")
    ranged = {i.test for i in c.issues if i.level == ERROR and "رينج" in i.kind}
    c.issues = [i for i in c.issues if not (i.kind == "رينج مختلف عن المعتمد" and i.test in ranged)]
    order = {ERROR: 0, WARN: 1, INFO: 2}
    c.issues.sort(key=lambda i: order[i.level])
    return Result(rows, c.issues, suggest(c), comments or [], unread)


def pdf_text(data: bytes) -> str:
    """Text of a Real Lab PDF (needs pdfplumber; works only if the PDF has a text layer, not a scanned image)."""
    import io

    import pdfplumber
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join((p.extract_text(x_tolerance=1.5) or "") for p in pdf.pages)
