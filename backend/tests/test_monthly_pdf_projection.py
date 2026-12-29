from copy import deepcopy
from unittest.mock import Mock

import pytest
from conftest import load
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from slotagent.api import eng_experiments, eng_intake
from slotagent.reports import pdf
from slotagent.reports.monthly_projection import with_monthly_projection


def report_fixture():
    content = load("grading_analysis_report.json")["report_content"][0]
    return {"report_id": 14, "experiment_id": 20, "content": content}


def costs(a=8.6574038, b=7.5285278):
    return {"experiment_id": 20, "candidates": [
        {"label": "A", "avg_cost_krw": a}, {"label": "B", "avg_cost_krw": b},
    ]}


@pytest.mark.parametrize("calls,a,b,delta", [(3000, 25972, 22586, -3386), (10000, 86574, 75285, -11289)])
def test_projection_matches_screen_and_preserves_stored_result(calls, a, b, delta):
    report = report_fixture()
    original = deepcopy(report)
    result = with_monthly_projection(report, calls, costs())["content"]
    assert report == original
    assert [c["monthly_cost_krw"] for c in result["candidates"]] == [a, b]
    assert result["verdict"] == original["content"]["verdict"]
    assert result["evidence"] == original["content"]["evidence"]
    pair = result["comparison_table"][0]
    row = pair["rows"][-1]
    assert (row["baseline"], row["candidate"], row["change"]) == (f"{a:,}원", f"{b:,}원", f"{delta:,}원")
    assert pair["rows"][:-1] == original["content"]["comparison_table"][0]["rows"][:-1]


def test_missing_average_does_not_reuse_old_cost_and_zero_is_measured():
    result = with_monthly_projection(report_fixture(), 1, costs(0, None))["content"]
    assert result["candidates"][0]["monthly_cost_krw"] == 0
    assert "monthly_cost_krw" not in result["candidates"][1]
    assert result["comparison_table"][0]["rows"][-1]["change"] == "산출 불가"
    assert with_monthly_projection(report_fixture(), 1, costs(0.5, 1.5))["content"]["candidates"][1]["monthly_cost_krw"] == 2


def test_download_actual_pdf_and_validates_query(monkeypatch):
    report = report_fixture()
    original = deepcopy(report)
    monkeypatch.setattr(eng_intake, "read_report", Mock(return_value=report))
    lookup = Mock(return_value=costs())
    monkeypatch.setattr(eng_experiments, "attempt_costs_route", lookup)
    captured = []
    paragraph = pdf.Paragraph

    def capture(text, *args, **kwargs):
        captured.append(text)
        return paragraph(text, *args, **kwargs)

    monkeypatch.setattr(pdf, "Paragraph", capture)
    app = FastAPI()
    app.include_router(eng_intake.router)
    client = TestClient(app)
    response = client.get("/api/reports/14/pdf?monthly_calls=3000")
    assert response.status_code == 200 and response.content.startswith(b"%PDF-")
    assert response.headers["cache-control"] == "private, no-store"
    assert any("25,972" in line for line in captured)
    assert any("22,586" in line for line in captured)
    assert any("-3,386" in line for line in captured)
    assert any("월 3,000회" in line for line in captured)
    assert lookup.call_args.args[1] == 20
    assert report == original
    for value in ("-1", "0", "1.5", "9007199254740992"):
        assert client.get(f"/api/reports/14/pdf?monthly_calls={value}").status_code == 422
    assert lookup.call_count == 1
    assert client.get("/api/reports/14/pdf").status_code == 200
    assert lookup.call_count == 1
    lookup.return_value = costs(None, None)
    captured.clear()
    assert client.get("/api/reports/14/pdf?monthly_calls=3000").status_code == 200
    assert not any(line in {"예상 월 비용 변화", "월 비용 영향 (예상)", "예상 월 비용", "후보별 월 비용 상세"} for line in captured)
    assert any(line.startswith("종합 판정") for line in captured)
    eng_intake.read_report.side_effect = HTTPException(status_code=404)
    assert client.get("/api/reports/14/pdf?monthly_calls=3000").status_code == 404
    assert lookup.call_count == 2
