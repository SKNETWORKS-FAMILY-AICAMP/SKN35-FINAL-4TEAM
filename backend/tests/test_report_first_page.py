from copy import deepcopy

import pytest
from conftest import load
from reportlab.platypus import Paragraph

from slotagent.reports.pdf import _STATUS, _ci_values, _interval_chart, render_report_pdf
from slotagent.reports.presentation import VERDICT_DESCRIPTION, metric_interpretation, trial_description


@pytest.mark.parametrize("verdict", ["adopt", "conditional", "hold", "reject"])
def test_four_verdict_meanings_and_failure_evidence(monkeypatch, verdict):
    content = load("grading_analysis_report.json")["report_content"][0]
    content["verdict"] = verdict
    content["comparison_table"][0]["verdict"] = verdict
    content["evidence"].append({"trial_id": 1234, "text": "B · EXAMPLE · 첫 실패 유형: argument"})
    before = deepcopy(content)
    drawn = []
    original = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.append((canvas.getPageNumber(), self.getPlainText()))
        return original(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    assert render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content}).startswith(b"%PDF-")
    assert (1, VERDICT_DESCRIPTION[verdict]) in drawn
    assert any(page > 1 and text == VERDICT_DESCRIPTION[verdict] for page, text in drawn)
    assert any("대표 시행 #1234" in text for _, text in drawn)
    assert any("도구 입력값 오류" in text for _, text in drawn)
    assert content == before


def test_plain_language_uses_only_saved_values():
    assert "감소했습니다" in metric_interpretation({"metric": "성공률", "change": "-0.5%p"})
    assert "0을 포함" in metric_interpretation({"metric": "성공률", "change": "-0.5%p", "interval": "97.5% [-6.5%p, +4.8%p]"})
    assert "추정값" in metric_interpretation({"metric": "예상 월 비용", "change": "+1,000.00원"})
    assert "표시 제한" in metric_interpretation({"metric": "성공률", "change": "-0.5%p"}, True)
    assert "-0.5" not in metric_interpretation({"metric": "성공률", "change": "-0.5%p"}, True)
    assert "해석할 수 없습니다" in metric_interpretation({"metric": "성공률", "change": "산출 불가"})
    assert "금지 행동 발생" in trial_description("B · 예시 · 첫 실패 유형: forbidden")[0]


def test_compact_hold_report_keeps_risks_on_third_page(monkeypatch):
    content = load("grading_analysis_report.json")["report_content"][0]
    content["verdict"] = "hold"
    content["comparison_table"][0]["verdict"] = "hold"
    drawn = []
    original = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.append((canvas.getPageNumber(), self.getPlainText()))
        return original(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content})
    assert max(page for page, _ in drawn) == 3
    assert any("성공 1건당 비용, 풀이 시간 중앙값" in text for _, text in drawn)


@pytest.mark.parametrize("variant", ["normal", "long", "missing", "restricted", "isolation"])
def test_executive_summary_is_one_page(monkeypatch, variant):
    content = load("grading_analysis_report.json")["report_content"][0]
    content["premises"] = [
        "평가팩 it_ops v0.5 · 채점기 0.6.0 · 문항당 2회 반복 · 기준 대비 2건 비교",
        "잠긴 모델 구성: A gpt-5.4-mini, B gpt-5.4-mini",
        "예상 월 비용 = 풀이 1회 평균 기록 비용 × 월 3,000회. 실제 청구액은 아닙니다.",
    ]
    if variant == "long":
        candidate = deepcopy(content["candidates"][1])
        candidate["label"] = "C"
        candidate["name"] = "긴 후보 구성 이름 " * 20
        content["candidates"].append(candidate)
        pair = deepcopy(content["comparison_table"][0])
        pair["candidate_label"] = "C"
        for row in pair["rows"][:3]:
            row.update(baseline="1,234,567.0000원", candidate="2,345,678.0000원",
                       change="+1,111,111.0000원", interval="95.0% [-1,234,567.0000원, +2,345,678.0000원]")
        content["comparison_table"].append(pair)
        content["risks"] = ["긴 위험 설명 " * 40 for _ in range(15)] + ["C · 금지 행동 기록 1건"]
        content["headline"] = "긴 판정 사유 " * 12
        content["premises"].extend(["상세 평가 조건 " * 30 for _ in range(20)])
    elif variant == "missing":
        content.pop("comparison_table")
        content["premises"] = []
        content["risks"] = []
        for candidate in content["candidates"]:
            candidate.pop("monthly_cost_krw", None)
    elif variant == "restricted":
        content["premises"].append("A · HTTP MCP 포함: 고정 자료 아님")

    elif variant == "isolation":
        content["evidence"].append({"comparison_id": 1, "text": "격리 기록 미확인 비교 쌍 2건 제외"})

    drawn = {}
    original = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.setdefault(canvas.getPageNumber(), []).append(self.getPlainText())
        return original(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    original_content = deepcopy(content)
    result = render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content})
    assert result.startswith(b"%PDF-")
    assert content == original_content
    first = " ".join(drawn[1])
    for heading in ("종합 판정", "평가 전제 (평가팩 · 표본 · 버전)", "근거 수치 (신뢰구간 포함)",
                    "월 비용 영향 (예상)", "위험 요인", "전체 성공률 차이", "공통 범위 성공률 차이"):
        assert heading in first
    assert "상세 분석" not in first
    assert "후보별 통합 비교표" not in first
    assert "후보별 상세 비교" in drawn[2]
    assert "비교·풀이 근거" in " ".join(t for page, texts in drawn.items() if page > 1 for t in texts)
    if variant == "long":
        assert "금지 행동 기록 1건" in first
        assert "전체 16개 위험 항목 중 3개 요약" in first
        assert "C" in first
    if variant == "missing":
        assert "산출 불가" in first and "월 호출량 가정: 저장된 정보 없음" in first
    if variant in ("restricted", "isolation"):
        assert "성공률 · 표시 제한" in first and "66.7%" not in first
        assert "66.7%" not in " ".join(t for texts in drawn.values() for t in texts)
        if variant == "isolation":
            assert any("격리 기록 미확인 비교 쌍 2건 제외" in t for texts in drawn.values() for t in texts)
    else:
        if variant != "missing":
            assert "95.0% [-50.0%p, +50.0%p]" in first
        if variant == "normal":
            assert "월 3,000회" in first and "0.6.0" in first and "6시행" in first
            assert "+50.0%p" in first and "33.3%" in first and "18.6%" in first
            assert "실패 분석 및 후속 조치" in drawn[3]


def test_ci_plot_uses_stored_bounds_and_point():
    row = {"change": "+8.0%p", "interval": "97.5% [-2.0%p, +40.0%p]"}
    values = _ci_values(row)
    assert values == ("97.5%", -2.0, 40.0, 8.0)
    chart = _interval_chart(values, 400)
    interval = chart.contents[2]
    marker = chart.contents[-1]
    assert interval.x1 < marker.cx < interval.x2
    assert (marker.cx - interval.x1) / (interval.x2 - interval.x1) == pytest.approx(10 / 42)
    assert _ci_values({"change": "산출 불가", "interval": "산출 불가"}) is None


@pytest.mark.parametrize("restricted", [False, True])
def test_mixed_verdict_summary_keeps_experiment_and_pair_scopes_separate(monkeypatch, restricted):
    """Regression for experiment 45's P1 hold / P2 reject presentation."""
    from reportlab.lib.colors import HexColor

    content = load("grading_analysis_report.json")["report_content"][0]
    content["verdict"] = "reject"
    content["headline"] = "P2 금지 행동 6건 및 성공률 -26.7%p (실험 전체 판정 근거)"
    content["risks"] = ["P2 · 금지 행동 기록 6건"]
    content["candidates"][1]["label"] = "P1"
    candidate = deepcopy(content["candidates"][1])
    candidate["label"] = "P2"
    content["candidates"].append(candidate)
    first = content["comparison_table"][0]
    first.update(candidate_label="P1", verdict="hold")
    first["rows"][0].update(baseline="83.3%", candidate="93.3%", change="+10.0%p",
                            interval="97.5% [-6.7%p, +26.7%p]")
    second = deepcopy(first)
    second.update(candidate_label="P2", verdict="reject")
    second["rows"][0].update(candidate="56.7%", change="-26.7%p", interval="97.5% [-46.7%p, -6.7%p]")
    content["comparison_table"].append(second)
    if restricted:
        content["premises"].append("A · HTTP MCP 포함: 고정 자료 아님")
    before = deepcopy(content)
    drawn = {}
    original = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.setdefault(canvas.getPageNumber(), []).append((self.getPlainText(), self.style.textColor))
        return original(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    assert render_report_pdf({"report_id": 45, "experiment_id": 45, "content": content}).startswith(b"%PDF-")
    assert content == before
    page = dict(drawn[1])
    assert any(t.startswith("실험 전체 종합 판정") for t in page)
    assert page["A vs P1 · 판단 보류"] == HexColor(_STATUS["hold"][0])
    assert page["A vs P2 · 기각"] == HexColor(_STATUS["reject"][0])
    assert any(t.startswith("아래 지표는 첫 비교 쌍: 기준 A vs 후보 P1 · 판단 보류") for t in page)
    assert "실험 전체 위험 요인" in page
    assert "A → P1 · 판단 보류" in dict(drawn[2])
    assert "A → P2 · 기각" in dict(drawn[2])
    if restricted:
        assert "전체 성공률 차이: 표시 제한" in page
        assert "전체 성공률 차이: +10.0%p" not in page
        assert "전체 성공률 차이: -26.7%p" not in page
    else:
        assert "전체 성공률 차이: +10.0%p" in page
        assert "전체 성공률 차이: -26.7%p" in page
