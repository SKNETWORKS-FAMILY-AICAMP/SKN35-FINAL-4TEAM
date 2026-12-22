from copy import deepcopy

import pytest
from conftest import load
from reportlab.platypus import Paragraph

from slotagent.reports.pdf import render_report_pdf


@pytest.mark.parametrize("variant", ["normal", "long", "missing", "restricted"])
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

    drawn = {}
    original = Paragraph.drawOn

    def capture(self, canvas, *args, **kwargs):
        drawn.setdefault(canvas.getPageNumber(), []).append(self.getPlainText())
        return original(self, canvas, *args, **kwargs)

    monkeypatch.setattr(Paragraph, "drawOn", capture)
    result = render_report_pdf({"report_id": 1, "experiment_id": 1, "content": content})
    assert result.startswith(b"%PDF-")
    first = " ".join(drawn[1])
    for heading in ("종합 판정", "평가 전제 (평가팩 · 표본 · 버전)", "근거 수치 (신뢰구간 포함)",
                    "월 비용 영향 (예상)", "위험 요인"):
        assert heading in first
    assert "상세 분석" not in first
    assert "후보별 통합 비교표" not in first
    assert "상세 분석" in drawn[2]
    assert "비교·풀이 근거" in " ".join(t for page, texts in drawn.items() if page > 1 for t in texts)
    if variant == "long":
        assert "금지 행동 기록 1건" in first
        assert "전체 16개 위험 항목 중 3개 요약" in first
        assert "C" in first
    if variant == "missing":
        assert "산출 불가" in first and "월 호출량 가정: 저장된 정보 없음" in first
    if variant == "restricted":
        assert "성공률 · 표시 제한" in first and "66.7%" not in first
    else:
        if variant != "missing":
            assert "95.0% [-50.0%p, +50.0%p]" in first
        if variant == "normal":
            assert "월 3,000회" in first and "0.6.0" in first and "6시행" in first
