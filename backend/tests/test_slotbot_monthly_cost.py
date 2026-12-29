"""Monthly estimates reuse final report values or the public PDF projection."""
from copy import deepcopy
from decimal import Decimal

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from slotagent.chatbot import results, router
from slotagent.common.checks import CheckError
from slotagent.reports.monthly_projection import with_monthly_projection

CONTENT = {
    "verdict": "reject",
    "premises": ["예상 월 비용 = 풀이 1회 평균 기록 비용 × 월 3,000회 (환경 오류 제외 최종 시행 기준). 실제 청구액은 아닙니다."],
    "candidates": [
        {"label": "A", "role": "baseline", "monthly_cost_krw": 57043.07},
        {"label": "S", "role": "candidate", "monthly_cost_krw": 103425.36},
        {"label": "B", "role": "candidate"},
    ],
}


class Store:
    def __init__(self):
        self.content = deepcopy(CONTENT)
        self.queries = []
        self.costs = [
            ("A", 5, 5, 57043.07 / 3000), ("S", 5, 5, 103425.36 / 3000), ("B", 5, 4, 1.0)
        ]

    def execute(self, sql, params):
        assert sql.lstrip().startswith("SELECT"), sql
        self.queries.append(sql)
        if "SELECT 1 FROM sa_experiments" in sql:
            self.rows = [(1,)] if params == (77, 1) else []
        elif "FROM sa_reports" in sql:
            self.rows = [(55, self.content)]
        elif "FROM sa_experiment_candidates" in sql:
            assert params == (77,)
            self.rows = self.costs
        else:
            pytest.fail(sql)
        return self

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows


@pytest.fixture
def store_and_graph(monkeypatch):
    store = Store()
    monkeypatch.setattr(results, "final_analysis_id", lambda *_: 9)
    monkeypatch.setattr(results, "comparisons_for_analysis", lambda *_, **__: [{
        "label": "S", "baseline_label": "A", "metric": "success_rate", "n_tasks": 5,
        "n_templates": 5, "baseline_value": Decimal(".6"), "candidate_value": Decimal("0"),
        "diff": Decimal("-.6"), "ci_low": Decimal("-1"), "ci_high": Decimal("-.2"),
        "ci_level": Decimal(".95"), "verdict": "reject", "reason": "저장된 근거", "diagnostics": {},
        "comparison_id": 7,
    }])
    graph = router.build(readers=router.Readers(result=lambda q: results.answer(
        store, q["experiment_id"], q["user_id"], q["text"], aspects=q["aspects"], candidates=q["candidates"],
    ))).compile(checkpointer=InMemorySaver())
    return store, graph


def ask(graph, question):
    reply = router.ask(graph, question, user_id=1, thread_id="monthly",
                       context={"experiment_id": 77, "labels": ["A", "S", "B"], "baseline_labels": ["A"]})
    assert reply["route"] == "result"
    return reply["sections"][0]["data"]


def test_saved_cost_and_missing_record(store_and_graph):
    store, graph = store_and_graph
    data = ask(graph, "이번 실험의 월 예상 비용을 A와 S 각각 알려줘.")
    assert data["focused"]
    assert data["metrics"] == [
        "기준 A · 월 예상 비용 57,043.07원", "후보 S · 월 예상 비용 103,425.36원",
        "후보 S − 기준 A · 월 예상 비용 차이 +46,382.29원"]
    assert "월 3,000회" in data["notes"][0]
    assert len(store.queries) == 2 and store.content == CONTENT
    data = ask(graph, "이번 실험의 후보별 월 예상 비용을 알려줘.")
    assert "후보 B · 월 예상 비용 산출 불가" in "\n".join(data["metrics"])


@pytest.mark.parametrize("count,phrase", [(3000,"월 3,000회"), (10000,"월 10,000회"), (10000,"한 달 1만 회")])
def test_explicit_projection_matches_pdf(store_and_graph, count, phrase):
    store, graph = store_and_graph
    data = ask(graph, f"이번 실험의 월 예상 비용을 알려줘. {phrase} 기준이야.")
    projected = with_monthly_projection({"content": CONTENT}, count, {"candidates": [
        {"label": label, "avg_cost_krw": avg if total == measured else None}
        for label,total,measured,avg in store.costs]})["content"]
    metrics = "\n".join(data["metrics"])
    for c in projected["candidates"]:
        val = c.get("monthly_cost_krw")
        assert f"{val:,.2f}원" in metrics if val is not None else "후보 B · 월 예상 비용 산출 불가" in metrics
    assert f"월 {count:,}회" in data["notes"][0]
    assert len(data["notes"]) == 1 and "성공 1건당" not in metrics and store.content == CONTENT


@pytest.mark.parametrize("phrase", ["월 0회", "월 -1회", "월 3.5회", "월 999999999999999999999999999999회"])
def test_invalid_calls_never_fall_back_to_stored_estimate(store_and_graph, phrase):
    store, graph = store_and_graph
    data = ask(graph, f"이번 실험 월 예상 비용 {phrase} 기준")
    assert "정수" in data["metrics"][0] and len(store.queries) == 2


def test_cost_types_remain_separate(store_and_graph):
    store, graph = store_and_graph
    data = ask(graph, "이번 실험의 월 예상 비용과 성공 1건당 비용 비교해줘.")
    joined = "\n".join(data["metrics"])
    assert "월 예상 비용 57,043.07원" in joined and "성공 1건당 비용 비교 산출 불가" in joined
    data = ask(graph, "이번 실험의 성공 1건당 비용만 알려줘.")
    assert "월 예상 비용" not in "\n".join(data["metrics"])


def test_latest_and_ownership(store_and_graph):
    store, graph = store_and_graph
    assert router.latest_result_request("최근 실험의 월 예상 비용은 얼마야?")
    with pytest.raises(CheckError):
        results.answer(store, 77, 2, "월 예상 비용 알려줘", aspects=["monthly_cost"])
    assert len(store.queries) == 1


def test_no_report_does_not_project(store_and_graph):
    store, graph = store_and_graph
    store.content["premises"] = ["고객 실행 환경"]
    data = ask(graph, "이번 실험의 월 예상 비용을 알려줘. 월 10,000회 기준이야.")
    assert data["restricted_result"] and not any("FROM sa_experiment_candidates" in q for q in store.queries)


def test_aws_77_observed_result_screen_values(store_and_graph):
    """Regression values observed on the live result page, including explicit 10k simulation."""
    store, graph = store_and_graph
    store.content["candidates"] = [
        {"label": "A", "role": "baseline", "monthly_cost_krw": 48065.28},
        {"label": "S", "role": "candidate", "monthly_cost_krw": 99778.12},
    ]
    store.costs = [("A", 5, 5, 48065.28/3000), ("S", 5, 5, 99778.12/3000)]
    saved = ask(graph, "이번 실험의 월 예상 비용을 A와 S 각각 알려줘.")
    assert saved["metrics"] == [
        "기준 A · 월 예상 비용 48,065.28원", "후보 S · 월 예상 비용 99,778.12원",
        "후보 S − 기준 A · 월 예상 비용 차이 +51,712.84원"]
    simulated = ask(graph, "이번 실험의 월 예상 비용을 A와 S 각각 알려줘. 월 10,000회 기준이야.")
    assert simulated["metrics"] == [
        "기준 A · 월 예상 비용 160,218.00원", "후보 S · 월 예상 비용 332,594.00원",
        "후보 S − 기준 A · 월 예상 비용 차이 +172,376.00원"]
