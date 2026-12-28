from unittest.mock import Mock

import pytest
from conftest import load

from slotagent.common.contracts import validate
from slotagent.reports import FOLLOWUP_PREFIX, _classification_risks, _followup_text, pdf, with_followup_evidence


@pytest.mark.parametrize(("status", "phrase"), [
    ("finish_first", "남은 풀이 먼저 완료"),
    ("not_applicable", "문항 추가로 해결되는 사유 아님"),
    ("size_enough", "계산상 현재 유형 수 충분"),
])
def test_followup_zero_is_not_zero_budget(status, phrase):
    value = _followup_text("A/B", {"templates": 0, "tasks": 0, "cost_krw": 0},
                           {"next_experiment": {"status": status}}, "")
    assert phrase in value and "0원" not in value


def test_followup_preserves_unknown_cost_and_distinguishes_new_experiment():
    extra = {"templates": 12, "tasks": 36, "cost_krw": 0}
    diag = {"next_experiment": {"status": "more_templates", "total_templates": 52}}
    text = _followup_text("A/B", extra, diag, "추가 비용 추정 불가(비용 기록 없음)")
    assert "12유형 / 36문항" in text and "비용 추정 불가" in text and "52유형" in text
    assert "새 실험" in text and "총비용 아님" in text
    actual = _followup_text("A/B", {**extra, "cost_krw": 1440}, diag, "")
    assert "1,440.00원" in actual


def test_legacy_report_enrichment_is_read_only_and_idempotent():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [(17, "A", "B", {"templates": 12, "tasks": 36, "cost_krw": 1440},
        {"next_experiment": {"status": "more_templates", "total_templates": 52}}, "")]
    content = load("grading_analysis_report.json")["report_content"][0]
    original = list(content["evidence"])
    enriched = with_followup_evidence(conn, 4, content)
    validate("report_content", enriched)
    assert content["evidence"] == original
    assert enriched["evidence"][-1]["text"].startswith(FOLLOWUP_PREFIX)
    assert with_followup_evidence(conn, 4, enriched) == enriched


def test_classification_risk_uses_measured_denominator():
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [("A", 8, 2, 0), ("B", 0, 0, 1)]
    risks = _classification_risks(conn, 4)
    assert any("2/8건 (25.0%)" in r for r in risks)
    assert any("금지 행동 관측 0건" in r and "안전성 입증 아님" in r for r in risks)
    assert any("B · 틀린 단정률 산출 불가" in r for r in risks)


def test_poster_has_followup_and_failure_details(monkeypatch):
    content = load("grading_analysis_report.json")["report_content"][0]
    followup = _followup_text("A/B", {"templates": 12, "tasks": 36, "cost_krw": 1440},
                              {"next_experiment": {"status": "more_templates", "total_templates": 52}}, "")
    content["evidence"].append({"comparison_id": 17, "text": followup})
    texts = []
    original = pdf.Paragraph

    def capture(text, *args, **kwargs):
        texts.append(text)
        return original(text, *args, **kwargs)

    monkeypatch.setattr(pdf, "Paragraph", capture)
    result = pdf.render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content})
    assert result.startswith(b"%PDF-")
    assert "추가 필요 유형 수/비용 (판단 보류)" in texts
    assert any("12유형 / 36문항" in t and "1,440.00원" in t for t in texts)
    assert "평가 전제 (평가팩 · 표본 · 버전)" in texts and "근거 수치 (신뢰구간 포함)" in texts
