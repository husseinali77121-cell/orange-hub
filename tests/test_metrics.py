from datetime import date

from hub.branches import normalize
from hub.metrics import _d, inventory_alerts, month_keys, qc_summary, quotes_summary, visits_summary

DAY = date(2026, 12, 7)


def test_normalize_branch_spellings():
    assert normalize("Orange (La Cité)") == "La Cite" == normalize("La Cite") == normalize("L")
    assert normalize("Diamond") == "Diamond" == normalize("D")
    assert normalize("") == "" == normalize("All")


def test_dates():
    assert _d("2026-12-07T10:00") == DAY and _d("07/12/2026") == DAY
    assert _d("2026-02") == date(2026, 2, 28) and _d("12/2026") == date(2026, 12, 31) and _d("x") is None


def test_visits():
    v = [
        {"id": 1, "branch": "Diamond", "visit_date": "2026-12-07", "status": "تمت", "total_price": 2050,
         "paid_amount": 2050, "payment_status": "مدفوع", "payment_date": "2026-12-07"},
        {"id": 2, "branch": "Diamond", "visit_date": "2026-12-07", "status": "مجدولة", "total_price": 500},
        {"id": 3, "branch": "Diamond", "visit_date": "2026-12-07", "status": "ملغية", "total_price": 900},
        {"id": 4, "branch": "Diamond", "visit_date": "2026-12-05", "status": "مجدولة"},
        {"id": 5, "branch": "La Cite", "visit_date": "2026-12-08", "status": "مجدولة"},
        {"id": 6, "branch": "Diamond", "visit_date": "2026-12-07", "status": "مجدولة", "deleted_at": "x"},
    ]
    s = visits_summary(v, DAY, "Diamond")
    assert (s["today"], s["done"], s["cancelled"], s["overdue_open"], s["tomorrow"]) == (2, 1, 1, 1, 0)
    assert s["expected_total"] == 2550 and s["paid_today"] == 2050 and s["unpaid_done"] == 0
    assert visits_summary(v, DAY, "La Cite")["tomorrow"] == 1


def test_quotes():
    ev = [{"type": "quote", "branch": "Orange (La Cité)", "ts": "2026-12-07T12:00"},
          {"type": "sent", "branch": "Orange (La Cité)", "ts": "2026-12-07T12:01", "total": 3040},
          {"type": "lost_sale", "branch": "Orange (Diamond)", "ts": "2026-12-07T13:00"},
          {"type": "sent", "branch": "Orange (La Cité)", "ts": "2026-12-06T12:01", "total": 99}]
    s = quotes_summary(ev, DAY, "La Cite")
    assert (s["quotes"], s["sent"], s["lost"], s["sent_value"]) == (1, 1, 0, 3040)
    assert quotes_summary(ev, DAY)["lost"] == 1


def test_qc():
    recs = [{"branch": "La Cite", "date": "2026-12-07", "overall_status": "reject", "test_name": "Glucose", "control_name": "L1"},
            {"branch": "La Cite", "date": "2026-12-07", "overall_status": "warning"},
            {"branch": "La Cite", "date": "2026-12-01", "overall_status": "reject", "capa": {"root_cause": "x"}}]
    s = qc_summary(recs, DAY, "La Cite")
    assert (s["runs"], s["rejects"], s["warnings"], s["open_rejects"]) == (2, 1, 1, 1)
    assert s["reject_tests"] == ["Glucose (L1)"]


def test_inventory_uses_latest_final_count():
    db = {"settings": {"expiry_warn_days": 60},
          "items": [{"id": "IT-1", "name": "CRP"}, {"id": "IT-2", "name": "ALT"}],
          "counts": [
              {"date": "2026-10-01", "group": "Chemicals", "state": "Final",
               "lines": [{"item_id": "IT-1", "branch": "D", "stock_qty": 1, "stock_exp": "2026-01-01"}]},
              {"date": "2026-12-01", "group": "Chemicals", "state": "Final",
               "lines": [{"item_id": "IT-1", "branch": "D", "stock_qty": 2, "stock_exp": "2026-12-20"},
                         {"item_id": "IT-2", "branch": "L", "active_qty": 1, "active_exp": "2026-12-01"},
                         {"item_id": "IT-2", "branch": "L", "active_qty": 0, "active_exp": "2026-11-01"}]},
              {"date": "2026-12-06", "group": "Chemicals", "state": "Draft", "lines": []}],
          "purchase_orders": [{"status": "Draft"}, {"status": "Sent"}]}
    s = inventory_alerts(db, DAY)
    assert [r["item"] for r in s["expiring"]] == ["CRP"] and [r["item"] for r in s["expired"]] == ["ALT"]
    assert s["draft_pos"] == 1 and s["last_count"] == "2026-12-01"
    assert inventory_alerts(db, DAY, "Diamond")["expired"] == []


def test_month_keys():
    assert month_keys(date(2026, 1, 5), 1) == ["2026-01", "2025-12"]
