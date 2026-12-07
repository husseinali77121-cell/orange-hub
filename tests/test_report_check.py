"""Technical + interpretation check of a report (hub/report_check.py) and the approval gate in hub/reports.py."""
import io
from datetime import datetime

import pytest

from hub import report_check as C
from hub import reports as R
from hub.auth import User

GOOD_CBC = """Hemoglobin 14.0 g/dL 13.5 - 17.5
RBC 5.0 x10^6/uL 4.5 - 5.9
Hematocrit 42.0 % 41 - 53
MCV 84 fL 80 - 100
MCH 28.0 pg 27 - 33
MCHC 33.3 g/dL 32 - 36
WBC 7.5 10^3/uL 4 - 11
Neutrophils % 60 % 40 - 75
Lymphocytes % 30 % 20 - 45
Monocytes % 6 % 2 - 10
Eosinophils % 3 % 1 - 6
Basophils % 1 % 0 - 2
Platelets 250 10^3/uL 150 - 450"""

GOOD_LIPID = """Total Cholesterol 190 mg/dL < 200
Triglycerides 100 mg/dL < 150
HDL 50 mg/dL 40 - 90
LDL 120 mg/dL < 100"""


def kinds(res, level=None):
    return {i.kind for i in res.issues if level is None or i.level == level}


def errors(text, **kw):
    kw.setdefault("age", 40); kw.setdefault("sex", "M")
    return C.check(text, **kw)


def test_clean_cbc_and_lipid_have_no_errors_or_warnings():
    res = errors(GOOD_CBC + "\n" + GOOD_LIPID)
    assert len(res.rows) == 17
    assert not [i for i in res.issues if i.level != C.INFO], res.issues


def test_parses_tabs_flags_and_units_after_range():
    rows, _, _ = C.parse_text("Hemoglobin\t11.0\tg/dL\t13.5-17.5\tL\nWBC 7500 /cmm 4000 - 11000\nPlatelets 250 150 - 450 x10^3/uL")
    assert [(r.canonical, r.value, r.flag) for r in rows] == [("Hemoglobin", 11.0, "L"), ("WBC", 7500.0, ""), ("Platelets", 250.0, "")]
    assert rows[2].unit == "x10^3/uL"
    assert C.norm_unit("/cmm") == "/ul" and C.norm_unit("x10³/cmm") == "10^3/ul"


def test_wbc_per_cmm_is_an_accepted_unit_not_impossible():
    res = errors("WBC 7500 /cmm 4000 - 11000")
    assert not kinds(res, C.ERROR)


def test_cbc_indices_that_do_not_match():
    res = errors(GOOD_CBC.replace("MCV 84", "MCV 95").replace("MCHC 33.3", "MCHC 30.0"))
    msgs = [i.test for i in res.issues if i.kind == "CBC: المؤشرات مش متطابقة"]
    assert set(msgs) == {"MCV", "MCHC"}


def test_differential_not_100_and_high_mchc():
    res = errors(GOOD_CBC.replace("Lymphocytes % 30", "Lymphocytes % 40").replace("Hemoglobin 14.0", "Hemoglobin 16.5")
                 .replace("MCHC 33.3", "MCHC 39.3"))
    assert "CBC: الـ Differential مش مجموعه 100" in kinds(res, C.ERROR)
    assert "CBC: MCHC عالي بشكل مش طبيعي" in kinds(res, C.WARN)


def test_lipid_impossible_and_friedewald():
    res = errors(GOOD_LIPID.replace("HDL 50", "HDL 140"))
    assert "Lipid: رقم مستحيل" in kinds(res, C.ERROR)
    res = errors(GOOD_LIPID.replace("LDL 120", "LDL 60"))
    assert "Lipid: الـ LDL مش ماشي مع الباقي" in kinds(res, C.WARN)
    res = errors("Total Cholesterol 250 mg/dL < 200 H\nTriglycerides 500 mg/dL < 150 H\nHDL 40 mg/dL 40 - 90\nLDL 110 mg/dL < 130")
    assert "Lipid: LDL محسوب والدهون الثلاثية ≥ 400" in kinds(res, C.ERROR)


def test_lipid_units_mixed_in_one_profile():
    res = errors(GOOD_LIPID.replace("Triglycerides 100 mg/dL < 150", "Triglycerides 1.13 mmol/L < 1.7"))
    assert "وحدات مختلفة جوه نفس البروفايل" in kinds(res, C.ERROR)


def test_range_of_other_sex_and_wrong_unit_and_value_in_other_unit():
    res = errors("Hemoglobin 13.0 g/dL 12.0 - 15.5", sex="M")
    assert "رينج النوع التاني" in kinds(res, C.ERROR)
    res = errors("Creatinine 1.0 mg/L 0.7 - 1.3")
    assert "وحدة غلط" in kinds(res, C.ERROR)
    res = errors("Fasting Glucose 5.6 mg/dL 70 - 100")
    assert kinds(res, C.ERROR) == {"النتيجة بوحدة غير المكتوبة"}


def test_impossible_value_and_critical_and_flag_mismatch():
    res = errors("Potassium 45 mmol/L 3.5 - 5.1\nSodium 118 mmol/L 135 - 145 L\nHemoglobin 11 g/dL 13.5 - 17.5 N")
    k = kinds(res)
    assert "نتيجة مستحيلة (غلط كتابة؟)" in k and "قيمة حرجة" in k and "Flag مش مطابق للنتيجة" in k


def test_urea_bun_confusion_and_bilirubin_protein():
    res = errors("Urea 30 mg/dL 7 - 20 H")
    assert "Urea متكتب برينج BUN" in kinds(res, C.ERROR)
    assert "رينج مختلف عن المعتمد" not in kinds(res)  # no duplicate yellow for the same mistake
    res = errors("Total Bilirubin 0.5 mg/dL 0.1 - 1.2\nDirect Bilirubin 0.8 mg/dL 0 - 0.3 H\nTotal Protein 6.2 g/dL 6 - 8.3\nAlbumin 6.5 g/dL 3.5 - 5 H")
    assert {i.test for i in res.issues if i.kind == "LFT: رقم مستحيل"} == {"Direct Bilirubin", "Albumin"}


def test_sex_only_test_and_duplicates():
    res = errors("PSA 1.2 ng/mL 0 - 4", sex="F")
    assert "تحليل مش مناسب لنوع المريض" in kinds(res, C.ERROR)
    res = errors("HbA1c 6.0 % 4 - 5.6\nHbA1c 7.1 % 4 - 5.6")
    assert "نفس التحليل مكتوب مرتين بنتيجتين" in kinds(res, C.ERROR)


def test_interpretation_contradictions_and_negation():
    rep = "HbA1c 6.0 % 4 - 5.6 H\nHemoglobin 14 g/dL 13.5 - 17.5\nComment: All results are within normal limits. Patient is diabetic. Anemia."
    res = errors(rep)
    k = {i.msg for i in res.issues if i.test == "Interpretation"}
    assert any("طبيعية" in m for m in k) and any("diabetes" in m for m in k) and any("anemia" in m for m in k)
    res = errors("Hemoglobin 14 g/dL 13.5 - 17.5\nComment: no evidence of anemia.")
    assert not [i for i in res.issues if i.test == "Interpretation"]
    res = errors("HbA1c 6.0 % 4 - 5.6 H\nInterpretation: prediabetes range, repeat after 3 months.")
    assert not [i for i in res.issues if i.test == "Interpretation"]


def test_suggested_interpretation():
    res = errors("Hemoglobin 10 g/dL 13.5 - 17.5 L\nRBC 5.5 x10^6/uL 4.5 - 5.9\nMCV 65 fL 80 - 100 L\nMCH 18 pg 27 - 33 L\n"
                 "HbA1c 7.2 % 4 - 5.6 H\nCreatinine 1.0 mg/dL 0.7 - 1.3\nTSH 8 uIU/mL 0.4 - 4 H\nFT4 1.2 ng/dL 0.8 - 1.8")
    text = "\n".join(res.interpretation)
    assert "microcytic hypochromic" in text and "thalassemia trait" in text
    assert "diabetic range" in text and "subclinical hypothyroidism" in text and "eGFR" in text


def test_reads_a_text_pdf():
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i, line in enumerate(GOOD_LIPID.splitlines()):
        c.drawString(50, 800 - 20 * i, line)
    c.save()
    rows, _, _ = C.parse_text(C.pdf_text(buf.getvalue()))
    assert [r.canonical for r in rows] == ["Total Cholesterol", "Triglycerides", "HDL", "LDL"]


# ── approval gate ───────────────────────────────────────────────────────
NOW = datetime(2026, 12, 7, 10, 0)
writer = User("tech", "فني", "staff", "La Cite")
reviewer = User("doc", "دكتور", "reviewer", "")


def _rep():
    return R.new_report(writer, branch="", patient_name="مريض", lab_no="1", tests=["CBC"], prices={}, now=NOW)


def test_red_errors_need_a_note_to_approve():
    rep = _rep()
    R.attach_check(rep, writer, NOW, errors("Hemoglobin 13.0 g/dL 12.0 - 15.5").summary(), age=40, sex="M")
    assert R.check_errors(rep) == 1 and rep["events"][-1]["action"] == "checked"
    with pytest.raises(R.ReportRuleError):
        R.approve(rep, reviewer, NOW)
    R.approve(rep, reviewer, NOW, note="راجعت الرينج، صح")
    assert rep["review"]["check_errors"] == 1


def test_required_check_and_stale_after_fix():
    rep = _rep()
    with pytest.raises(R.ReportRuleError):
        R.approve(rep, reviewer, NOW, require_check=True)
    R.attach_check(rep, writer, NOW, errors(GOOD_CBC).summary())
    R.send_back(rep, reviewer, NOW, "صلّح الرينج")
    R.resubmit(rep, writer, NOW)
    assert R.check_errors(rep) is None
    with pytest.raises(R.ReportRuleError):
        R.approve(rep, reviewer, NOW, require_check=True)
    R.attach_check(rep, reviewer, NOW, errors(GOOD_CBC).summary())
    R.approve(rep, reviewer, NOW, require_check=True)
    assert rep["status"] == R.APPROVED
