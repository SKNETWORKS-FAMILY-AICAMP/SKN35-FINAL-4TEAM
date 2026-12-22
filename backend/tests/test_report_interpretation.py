from copy import deepcopy
from unittest.mock import Mock

import pytest
from conftest import load

from slotagent.common.contracts import validate
from slotagent.reports import FOLLOWUP_PREFIX
from slotagent.reports.comparison_table import with_comparison_table
from slotagent.reports.interpretation import build_result_interpretation


def _row(metric, baseline, candidate, change, **kwargs):
    return dict(metric=metric, baseline=baseline, candidate=candidate, change=change,
                interval="산출 불가", note="", **kwargs)


def _report(verdict="conditional"):
    success = _row("성공률", "80.0%", "83.2%", "+3.2%p", comparison_id=11)
    success["interval"] = "95.0% [-2.8%p, +9.2%p]"
    time = _row("풀이 시간 중앙값", "2.000초", "2.000초", "-0.000초", comparison_id=13)
    time["note"] = "20문항 · 전체 경과 시간"
    return {
        "verdict": verdict, "headline": "저장된 대표 판정 근거",
        "comparison_table": [{"baseline_label": "A", "candidate_label": "B", "verdict": verdict,
                              "rows": [success, _row("성공 1건당 비용", "10.0000원", "9.0000원", "-1.0000원",
                                                     comparison_id=12), time,
                                       _row("예상 월 비용", "100.00원", "200.00원", "+100.00원")]}],
        "evidence": [], "premises": [], "risks": ["상세 위험 요인"],
        "caveats": {"exploratory": True, "grader_validated": False},
    }


@pytest.mark.parametrize(("verdict", "label"), [
    ("adopt", "채택"), ("conditional", "조건부 채택"), ("hold", "판단 보류"), ("reject", "기각"),
])
def test_existing_decision_is_preserved(verdict, label):
    result = build_result_interpretation(_report(verdict))
    assert result["status"] == "available"
    assert result["summary"].startswith(f"기존 대표 판정: {label}.")
    assert result["decision_reason"] == "저장된 대표 판정 근거"
    assert result["pairs"][0]["decision"] == label


def test_observations_use_projected_values_and_do_not_mutate_report():
    content = _report()
    original = deepcopy(content)
    result = build_result_interpretation(content)
    assert content == original
    assert result == build_result_interpretation(content)
    pair = result["pairs"][0]
    assert pair["comparison_ids"] == [11, 12, 13]
    success, cost, time, monthly = pair["observations"]
    assert "높게 관측됨 (변화량 +3.2%p)" in success
    assert "낮게 관측됨 (변화량 -1.0000원)" in cost
    assert "표시 정밀도에서 차이 없이" in time and "전체 경과 시간" in time
    assert "+100.00원" in monthly and "실제 청구액 아님" in monthly
    assert "95.0% [-2.8%p, +9.2%p]" in pair["uncertainty"]
    assert any("탐색적" in note for note in result["cautions"])
    assert any("채점 검증 미완료" in note for note in result["cautions"])
    assert any("위험 요인" in note for note in result["cautions"])


@pytest.mark.parametrize("guard", ["http", "customer", "isolation", "row"])
def test_restricted_comparisons_do_not_leak_values_or_reasons(guard):
    content = _report("hold")
    if guard == "http":
        content["premises"] = ["HTTP MCP 포함"]
    elif guard == "customer":
        content["premises"] = ["고객 실행 환경"]
    elif guard == "isolation":
        content["evidence"] = [{"comparison_id": 11, "text": "격리 기록 미확인"}]
    else:
        content["comparison_table"][0]["rows"][0]["change"] = "표시 제한"
    content["evidence"].append({"comparison_id": 11, "text": f"{FOLLOWUP_PREFIX} · B · 추가 10유형"})
    result = build_result_interpretation(content)
    assert result["status"] == "restricted"
    assert len(result["executive_summary"]) == 2
    assert result["pairs"] == [] and result["decision_reason"] is None and result["cautions"] == []
    assert "3.2" not in str(result) and "10유형" not in str(result)


def test_missing_and_zero_values_are_distinct():
    content = _report("hold")
    success, _, time, monthly = content["comparison_table"][0]["rows"]
    success.update(change="산출 불가", interval="산출 불가")
    time["note"] = "시간 기준 미기록"
    monthly.update(change="+0.00원")
    pair = build_result_interpretation(content)["pairs"][0]
    assert "산출 불가" in pair["observations"][0]
    assert "시간 기준 미기록" in pair["observations"][2]
    assert "표시 정밀도에서 차이 없이" in pair["observations"][3]
    assert "신뢰구간 산출 불가" in pair["uncertainty"]
    assert "정보 없음" in pair["followup"][0]


def test_multiple_pairs_keep_decision_and_followup_bound_to_comparison_id():
    content = _report("hold")
    other = deepcopy(content["comparison_table"][0])
    other.update(candidate_label="C", verdict="adopt")
    for row in other["rows"]:
        if "comparison_id" in row:
            row["comparison_id"] += 10
    content["comparison_table"].append(other)
    content["evidence"] = [
        {"comparison_id": 11, "text": f"{FOLLOWUP_PREFIX} · A/B · 추가 4유형 / 12문항 · 추가 분량 비용 추정 불가"},
        {"comparison_id": 21, "text": f"{FOLLOWUP_PREFIX} · A/C · 추가 99유형"},
        {"comparison_id": 12, "text": f"{FOLLOWUP_PREFIX} · 잘못된 지표 · 추가 88유형"},
    ]
    content["detail"] = {"pilot_comparisons": [{"comparison_id": 11, "hold_reason": "저장된 보류 사유"},
                                             {"comparison_id": 21, "hold_reason": "다른 후보 근거"}]}
    result = build_result_interpretation(content)
    first, second = result["pairs"]
    assert first["hold_reason"] == "저장된 보류 사유"
    assert first["followup"] == ["A/B · 추가 4유형 / 12문항 · 추가 분량 비용 추정 불가"]
    assert second["decision"] == "채택" and second["followup"] == [] and second["hold_reason"] is None
    assert any("순위나 승자를 의미하지 않습니다" in note for note in result["cautions"])


def test_no_comparison_does_not_turn_legacy_headline_into_new_decision():
    result = build_result_interpretation({"verdict": "adopt", "headline": "이전 리포트"})
    assert result["status"] == "unavailable"
    assert len(result["executive_summary"]) == 2
    assert result["decision_reason"] is None and result["pairs"] == []


def test_missing_decision_is_not_guessed_from_metrics():
    content = _report(None)
    content.pop("headline")
    result = build_result_interpretation(content)
    assert result["pairs"][0]["decision"] == "판정 미기록"
    assert result["decision_reason"] is None


def test_executive_summary_limits_length_and_preserves_observed_differences():
    content = _report("hold")
    summary = build_result_interpretation(content)["executive_summary"]
    assert len(summary) == 3
    assert "+3.2%p" in summary[0]
    assert "추정값" in summary[0]
    assert "보류 사유" in summary[-1]
    content["comparison_table"][0]["rows"][0]["change"] = "산출 불가"
    assert "성공률 변화량 산출 불가" in build_result_interpretation(content)["executive_summary"][0]
    content["comparison_table"].append(deepcopy(content["comparison_table"][0]))
    assert build_result_interpretation(content)["executive_summary"][0].startswith("첫 번째 비교")


def test_existing_projection_and_contract_are_unchanged():
    content = load("grading_analysis_report.json")["report_content"][0]
    content.pop("comparison_table", None)
    conn = Mock()
    conn.execute.return_value.fetchall.return_value = [
        (11, "A", "B", "success_rate", .75, .80, .05, -.10, .20, .95, 6, 2, "hold", None),
        (12, "A", "B", "cost_per_success_krw", 2, 1, -1, -1.5, -.5, .95, 6, 2, None, None),
    ]
    projected = with_comparison_table(conn, 1, content)
    original = deepcopy(projected)
    conn.reset_mock()
    result = build_result_interpretation(projected)
    assert result["status"] == "available"
    assert "+5.0%p" in result["pairs"][0]["observations"][0]
    assert "-1.0000원" in result["pairs"][0]["observations"][1]
    assert projected == original and "comparison_table" not in content
    validate("report_content", projected)
    conn.execute.assert_not_called()
