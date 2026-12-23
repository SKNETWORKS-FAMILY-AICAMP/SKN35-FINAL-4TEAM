from unittest.mock import Mock

from conftest import load

from slotagent.common.contracts import validate
from slotagent.reports.comparison_table import with_comparison_table
from slotagent.reports.pdf import render_report_pdf


def _content():
    content = load("grading_analysis_report.json")["report_content"][0]
    content.pop("comparison_table", None)
    return content


def _row(cid, candidate, metric, a, b, diff, lo, hi, tasks=6, templates=2, verdict=None, diag=None):
    return (cid, "A", candidate, metric, a, b, diff, lo, hi, 0.95, tasks, templates, verdict, diag)


def test_table_projects_real_pair_values_and_distinguishes_missing_metrics():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [
        _row(1, "B", "success_rate", .75, .8, .05, -.10, .20, verdict="hold"),
        _row(2, "B", "cost_per_success_krw", 2, 1, -1, -1.5, -.5),
        _row(3, "B", "latency_p50_sec", 4, 3, -1, -2, 0, diag={"time_basis": "wall_sec"}),
        _row(4, "C", "success_rate", None, None, 0, -1, 1, tasks=0, templates=0, verdict="hold"),
    ]
    content = _content()
    projected = with_comparison_table(conn, 1, content)
    validate("report_content", projected)
    assert "comparison_table" not in content
    b, c = projected["comparison_table"]
    success, cost, time, monthly = b["rows"]
    assert (success["baseline"], success["candidate"], success["change"]) == ("75.0%", "80.0%", "+5.0%p")
    assert success["interval"] == "95.0% [-10.0%p, +20.0%p]"
    assert cost["change"] == "-1.0000원" and time["change"] == "-1.000초"
    assert "전체 경과 시간" in time["note"]
    assert monthly["change"] == "-960.00원" and monthly["interval"] == "해당 없음"
    assert c["rows"][0]["change"] == c["rows"][0]["interval"] == "산출 불가"
    assert c["rows"][1]["candidate"] == "산출 불가"
    assert c["rows"][3]["candidate"] == "산출 불가"
    assert {e.get("comparison_id") for e in projected["evidence"]} >= {1, 2, 3, 4}
    assert with_comparison_table(conn, 1, projected) is projected
    assert render_report_pdf({"report_id": 1, "experiment_id": 1, "content": projected}).startswith(b"%PDF-")


def test_single_template_sentinel_and_customer_success_suppression():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [
        _row(1, "B", "success_rate", 1, .5, -.5, -1, 1, templates=1, verdict="hold"),
    ]
    content = _content()
    row = with_comparison_table(conn, 1, content)["comparison_table"][0]["rows"][0]
    assert row["change"] == "-50.0%p" and row["interval"] == "산출 불가"
    content["premises"].append("A · HTTP MCP 포함: 고정 자료 아님")
    row = with_comparison_table(conn, 1, content)["comparison_table"][0]["rows"][0]
    assert all(row[key] == "표시 제한" for key in ("baseline", "candidate", "change", "interval"))
