from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from slotagent.api.eng_intake import router
from slotagent.reports.demo import demo_report, render_demo_pdf


@pytest.mark.parametrize("selection,preference,expected", [
    ("C", "cost", "conditional"), ("CA", "cost", "conditional"),
    ("A", "cost", "hold"), ("C", "speed", "hold"), ("C", "none", "hold"),
])
def test_demo_report_matches_sample(selection, preference, expected):
    content = demo_report(selection, preference, 300)["content"]
    assert content["verdict"] == expected
    assert content["candidates"][0]["success"] == {"k": 76, "n": 92}
    assert content["candidates"][0]["monthly_cost_krw"] == 19350
    assert len(content["comparison_table"]) == len(selection)
    assert render_demo_pdf(selection, preference, 300).startswith(b"%PDF-")


def test_demo_pdf_http_without_database():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    response = client.get("/api/demo-report/pdf?selection=CA&preference=cost&daily_calls=300")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "slotagent-demo-report.pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF-")
    assert client.get("/api/demo-report/pdf?selection=B&preference=cost&daily_calls=300").status_code == 422
    assert client.get("/api/demo-report/pdf?selection=C&preference=cost&daily_calls=100001").status_code == 422
