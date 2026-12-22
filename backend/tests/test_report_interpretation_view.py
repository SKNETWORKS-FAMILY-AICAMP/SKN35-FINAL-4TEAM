from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from conftest import load
from reportlab.platypus import Paragraph

from slotagent.api import eng_intake
from slotagent.common.contracts import validate
from slotagent.reports import pdf
from slotagent.reports.interpretation import build_result_interpretation


@pytest.mark.parametrize("status", ["available", "restricted", "unavailable"])
def test_report_response_and_pdf_share_interpretation(monkeypatch, status):
    content = load("grading_analysis_report.json")["report_content"][0]
    content["premises"] = []
    if status == "restricted":
        content["premises"] = ["HTTP MCP 포함"]
    elif status == "unavailable":
        content["comparison_table"] = []
    original = deepcopy(content)
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (3, 5, content)
    conn.execute.return_value.fetchall.return_value = []
    connect = MagicMock()
    connect.return_value.__enter__.return_value = conn
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(connect=connect)))
    monkeypatch.setattr(eng_intake, "_user", lambda: 1)
    monkeypatch.setattr(eng_intake, "comparison_kind", lambda *_: "standard")
    monkeypatch.setattr(eng_intake, "final_analysis_id", lambda *_: 5)
    monkeypatch.setattr(eng_intake.eng_limits, "check_retention", lambda *_: None)
    response = eng_intake.read_report(request, 7)
    assert response["interpretation"]["status"] == status
    assert response["interpretation"] == build_result_interpretation(response["content"])
    assert content == original and "interpretation" not in response["content"]
    validate("api", response, part="report_response")
    validate("report_content", response["content"])

    # The PDF uses the already generated response object, not a second
    # independent interpretation. Capture the actual drawn text.
    def fail_recompute(*_):
        pytest.fail("PDF recomputed the response interpretation")

    monkeypatch.setattr(pdf, "build_result_interpretation", fail_recompute)
    drawn = []
    original_draw = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.append(self.getPlainText())
        return original_draw(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    assert pdf.render_report_pdf(response).startswith(b"%PDF-")
    interpretation = response["interpretation"]
    assert "종합 결과 해석" in drawn
    assert interpretation["summary"] in drawn
    for pair in interpretation["pairs"]:
        for text in [pair["guidance"], *pair["observations"], pair["uncertainty"], *pair["followup"]]:
            assert text.replace("−", "-") in drawn
    for caution in interpretation["cautions"]:
        assert caution in drawn
