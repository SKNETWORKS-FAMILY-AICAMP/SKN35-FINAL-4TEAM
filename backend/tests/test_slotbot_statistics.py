import pytest

from slotagent.chatbot.router import classify_rules
from slotagent.chatbot.statistics import significance_lines, statistic_lines


@pytest.mark.parametrize(("question", "aspect"), [
    ("후보 B 성공률 결론은?", "success_conclusion"),
    ("다음 실험에 추가 필요한 유형은 몇 개야?", "next_experiment"),
    ("격리 미확인 제외 건수 알려줘", "isolation_unverified"),
    ("풀이 시간 차이와 신뢰구간 알려줘", "latency_p50"),
    ("성공 1건당 비용과 신뢰구간 알려줘", "cost_per_success"),
])
def test_statistics_routed_to_results(question, aspect):
    reply = classify_rules(question)
    assert "result" in reply["intents"]
    assert aspect in reply["aspects"]


def test_stored_statistics_preserve_distinctions():
    row = {
        "label": "B", "baseline_label": "A", "metric": "success_rate",
        "verdict": "hold",
        "diagnostics": {
            "success_conclusion": {"text": "성공률이 기준보다 높다"},
            "next_experiment": {"status": "more_templates", "total_templates": 20},
        },
        "extra_needed": {"templates": 10, "tasks": 30, "cost_krw": 1200},
        "exclusions": {"by_reason": {"isolation_unverified": 3}},
    }
    lines = statistic_lines([row], {"success_conclusion", "next_experiment", "isolation_unverified"})
    assert "성공률이 기준보다 높다" in lines[0] and "채택 판정과 별개" in lines[0]
    assert "전체 유형 20개" in lines[1] and "추가 유형 10개" in lines[1]
    assert "추가 문항 30개" in lines[1] and "1,200.00원" in lines[1]
    assert "3개 시행 쌍" in lines[2]


@pytest.mark.parametrize(("status", "message"), [
    ("finish_first", "남은 풀이"),
    ("not_applicable", "해결할 수 있는"),
    ("size_enough", "현재 유형 수로 충분"),
])
def test_zero_extra_needed_has_distinct_meaning(status, message):
    row = {"label": "B", "baseline_label": "A", "metric": "success_rate",
           "diagnostics": {"next_experiment": {"status": status}},
           "extra_needed": {"templates": 0, "tasks": 0, "cost_krw": 0}}
    assert message in statistic_lines([row], {"next_experiment"})[0]


def test_legacy_missing_is_not_zero_and_cost_unknown_is_not_free():
    row = {"label": "B", "baseline_label": "A", "metric": "success_rate"}
    lines = statistic_lines([row], {"success_conclusion", "next_experiment", "isolation_unverified"})
    assert all("저장된" in line for line in lines)
    row.update(diagnostics={"next_experiment": {"status": "more_templates", "total_templates": 20}},
               extra_needed={"templates": 10, "tasks": 30, "cost_krw": 0},
               reason="추가 비용 추정 불가(비용 기록 없음)")
    assert "추가 비용 추정 불가" in statistic_lines([row], {"next_experiment"})[0]


def test_secondary_metrics_use_saved_ratios_and_time_basis():
    row = {"label": "B", "baseline_label": "A", "metric": "latency_p50", "n_tasks": 10,
           "baseline_value": 5, "candidate_value": 4,
           "diagnostics": {"ratio": 0.8, "ratio_ci_low": 0.7, "ratio_ci_high": 0.9,
                           "ratio_ci_level": 0.95, "time_basis": "wall_sec"}}
    lines = statistic_lines([row], {"latency_p50"})
    assert "기준 5.00초, 후보 4.00초" in lines[0]
    assert "0.800배 (95% 구간 0.700~0.900배)" in lines[1]
    assert "전체 경과 시간" in lines[2]


def test_legacy_one_template_hold_recommends_more_types_without_inventing_plan():
    row = {"label": "B", "baseline_label": "A", "metric": "success_rate", "verdict": "hold",
           "n_templates": 1, "reason": "템플릿 1개라 신뢰구간을 낼 수 없음"}
    lines = statistic_lines([row], {"next_experiment"})
    assert "평가 유형을 추가해야" in lines[0] and "추정하지 않습니다" in lines[0]
    assert "추가 실험이 필요해요" in lines[0] and "다른 유형에서도 같은 결과" in lines[0]
    assert len(lines) == 1 and row["reason"] not in lines[0]
    assert "평가 유형을 추가해야" not in statistic_lines([{**row, "verdict": "reject"}], {"next_experiment"})[0]
    assert "평가 유형을 추가해야" not in statistic_lines([{**row, "n_templates": 8}], {"next_experiment"})[0]


def test_significance_explains_missing_metrics_and_one_template_without_fabrication():
    row = {"label": "B", "baseline_label": "A", "metric": "success_rate", "n_templates": 1,
           "diff": 0, "ci_low": -1, "ci_high": 1}
    lines = significance_lines([row], ["cost_per_success", "latency_p50"])
    assert len(lines) == 2 and all("통계적 유의성을 판단할 수 없어요" in line for line in lines)
    assert "평가 유형이 1개뿐" in significance_lines([row], ["success_rate"])[0]
    row.update(n_templates=8, ci_low=-0.1, ci_high=0.2)
    assert "0이 포함" in significance_lines([row], ["success_rate"])[0]
    row.update(ci_low=0.05)
    assert "유의성을 확정하지 않습니다" in significance_lines([row], ["success_rate"])[0]
