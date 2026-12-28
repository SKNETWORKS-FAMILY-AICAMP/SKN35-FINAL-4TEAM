from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_slotbot_api import ExperimentStore

from slotagent.api import chat, eng_app
from slotagent.chatbot import insight_answer, router
from slotagent.common.checks import CheckError
from slotagent.common.llm import FakeModel


def comparison(candidate="B", *, complete=True, groups=True):
    differences = [{"tool": f"tool{i}", "differences": [{"pairs": i, "tasks": i,
                   "text": f"{candidate} 검색 결과에 없음", "look": "도구 설명", "code": "not_found_by_search"}]}
                   for i in range(1, 5)]
    return {"baseline": "A", "candidate": candidate, "compared_tasks": 28, "diverging_tasks": 7,
            "compared_pairs": 56, "diverging_pairs": 8, "baseline_only_success": 6, "candidate_only_success": 2,
            "tool_log_complete": complete, "unexplained_pairs": 3 if complete else None,
            "groups": [{"winner": "A", "loser": candidate, "cards": differences}] if groups else []}


def payload(status="ready", rows=None):
    return {"status": status, "experiment_id": 7, "analysis_id": 11 if status != "not_ready" else None,
            "notice": "관찰이며 판정에 쓰이지 않습니다.", "excluded_tasks": 2,
            "comparisons": [comparison()] if rows is None else rows}


def test_practice_observations_are_scoped_ranked_and_not_rates(monkeypatch):
    monkeypatch.setattr(insight_answer.insight, "problems", lambda *a: payload(rows=[comparison(), comparison("C")]))
    monkeypatch.setattr(insight_answer, "_eligible", lambda *a: True)
    out = insight_answer.answer(None, 7, 1, candidates=["B"], offer=True)
    text = "\n".join(out["metrics"])
    assert "28개 중 7개" in text and "56짝 중 8짝" in text
    assert "tool4" in text and "tool3" in text and "tool2" in text and "tool1" not in text
    assert "후보 C" not in text and "%" not in text
    assert out["verdict"] is None and not out["trials"] and out["improvement_offer"]
    assert "전체" in text and "비용" in text


@pytest.mark.parametrize("status", ["not_ready", "no_practice_tasks", "no_pairs", "no_difference"])
def test_unavailable_observation_never_offers_paid_generation(monkeypatch, status):
    monkeypatch.setattr(insight_answer.insight, "problems", lambda *a: payload(status, []))
    monkeypatch.setattr(insight_answer, "_eligible", lambda *a: pytest.fail("no eligible evidence"))
    out = insight_answer.answer(None, 7, 1, candidates=[], offer=True)
    assert insight_answer.STATUS[status] in out["metrics"] and not out["improvement_offer"]


@pytest.mark.parametrize("complete,groups,expected", [(False, True, "도구 기록이 완전하지"), (True, False, "도구 사용 차이로는")])
def test_empty_or_incomplete_tool_evidence(monkeypatch, complete, groups, expected):
    monkeypatch.setattr(insight_answer.insight, "problems", lambda *a: payload(rows=[comparison(complete=complete, groups=groups)]))
    out = insight_answer.answer(None, 7, 1, candidates=[], offer=True)
    assert expected in "\n".join(out["metrics"]) and "tool4" not in "\n".join(out["metrics"])
    assert not out["improvement_offer"]


@pytest.mark.parametrize("candidates,eligible", [(["A"], True), (["X"], True), (["B"], False)])
def test_baseline_unknown_or_unsupported_candidate_never_offers_generation(monkeypatch, candidates, eligible):
    monkeypatch.setattr(insight_answer.insight, "problems", lambda *a: payload())
    monkeypatch.setattr(insight_answer, "_eligible", lambda *a: eligible)
    out = insight_answer.answer(None, 7, 1, candidates=candidates, offer=True)
    assert not out["improvement_offer"]


def test_api_multiturn_insight_and_offer_are_read_only(monkeypatch):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    model = FakeModel([])
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    calls = []

    def read(*a, **kw):
        calls.append(kw)
        return {"experiment_id": 7, "improvement_offer": kw["offer"]}

    monkeypatch.setattr(insight_answer, "answer", read)
    monkeypatch.setattr(chat.results, "answer", lambda *a, **kw: {"experiment_id": 7})
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    first_request = {"text": "후보 B는 왜 졌어?", "experiment_id": 7, "request_id": "1" * 32}
    response = client.post("/api/chat/ask", json=first_request)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first["aspects"] == ["problem_analysis"]
    assert client.post("/api/chat/ask", json=first_request).json() == first
    assert len(calls) == 1
    thread = first["thread_id"]
    response = client.post("/api/chat/ask", json={"text": "그럼 개선해 줘", "thread_id": thread})
    assert response.status_code == 200, response.text
    assert response.json()["sections"][0]["data"]["improvement_offer"]
    assert calls == [{"candidates": ["B"], "offer": False}, {"candidates": ["B"], "offer": True}]
    assert all(row[4] in {None, "get_results"} for row in store.chat_records)
    assert all(7 in row[6] for row in store.chat_records)
    response = client.post("/api/chat/ask", json={"text": "초안 만들어 줘", "thread_id": thread})
    assert response.status_code == 200 and calls[-1] == {"candidates": ["B"], "offer": True}
    response = client.post("/api/chat/ask", json={"text": "그 후보의 성공률은?", "thread_id": thread})
    assert response.status_code == 200 and response.json()["aspects"] == ["success_rate"]
    assert len(calls) == 3
    def expired(*args):
        raise CheckError("subscription_required", ["expired"])
    with monkeypatch.context() as patch:
        patch.setattr(chat.eng_limits, "check_result_access", expired)
        replay = client.post("/api/chat/ask", json=first_request)
        assert replay.status_code == 200 and not replay.json()["sections"]
    assert len(calls) == 3
    store.owner = 2
    assert client.post("/api/chat/ask", json={"text": "문제점 분석해 줘", "thread_id": thread}).status_code == 404
    assert len(calls) == 3
    assert model.requests == []


def test_scoped_followup_does_not_leak_candidate_across_experiments():
    calls = []
    graph = router.build(readers=router.Readers(result=lambda q: calls.append(q) or {"experiment_id": q["experiment_id"]})).compile(checkpointer=InMemorySaver())
    thread = "a" * 32
    router.ask(graph, "후보 B의 문제점", user_id=1, context={"experiment_id": 7, "labels": ["A", "B"]}, thread_id=thread)
    router.ask(graph, "이 실험의 문제점", user_id=1, context={"experiment_id": 8, "labels": ["A", "B"]}, thread_id=thread)
    assert calls[1]["experiment_id"] == 8 and not calls[1]["candidates"]


@pytest.mark.parametrize("question", [
    "이번 실험에서 후보 A와 B의 성능을 비교하고, 최종 판정 근거와 개선해야 할 점을 알려줘.",
    "이번 실험에서 후보 A와 B의 성공률, 비용, 처리 시간, 금지 행동, 최종 판정 근거와 문제점을 알려줘.",
])
def test_compound_presentation_reads_both_sources_without_starting_improvement(monkeypatch, question):
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", "fake")
    model = FakeModel([])
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))
    calls = []

    def read_observations(conn, experiment_id, user_id):
        calls.append(("observations", experiment_id, user_id))
        return payload(rows=[comparison(), comparison("C")])

    def read_results(conn, experiment_id, user_id, text, *, aspects, candidates):
        calls.append(("results", experiment_id, user_id, set(aspects), candidates))
        return {"experiment_id": experiment_id, "analysis_id": 11, "report_ids": [99],
                "verdict": "후보 B 기각", "metrics": ["저장된 성공률 비교", "저장된 비용 비교"],
                "notes": ["저장된 공식 판정 근거"], "trials": [], "focused": True}

    monkeypatch.setattr(insight_answer.insight, "problems", read_observations)
    monkeypatch.setattr(insight_answer, "_eligible", lambda *a: pytest.fail("advice must not start generation"))
    monkeypatch.setattr(chat.results, "answer", read_results)
    client = TestClient(eng_app.create_app(connect=lambda: nullcontext(store)))
    response = client.post("/api/chat/ask", json={"text": question, "experiment_id": 7})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert set(answer["aspects"]) >= {"success_rate", "cost_per_success", "latency_p50", "verdict", "forbidden_actions", "problem_analysis"}
    assert calls, answer
    assert calls[0] == ("observations", 7, 1)
    assert calls[1] == ("results", 7, 1, set(answer["aspects"]) - {"problem_analysis"}, ["A", "B"])
    data = answer["sections"][0]["data"]
    assert data["verdict"] == "후보 B 기각" and data["report_ids"] == [99]
    assert data["metrics"][:2] == ["저장된 성공률 비교", "저장된 비용 비교"]
    assert any("연습 문항 관찰" in line and "28개 중 7개" in line for line in data["metrics"])
    assert any("먼저 확인해 볼 곳" in line for line in data["metrics"])
    assert not any("후보 C" in line for line in data["metrics"])
    assert "저장된 공식 판정 근거" in data["notes"]
    assert not data["improvement_offer"] and model.requests == []


def test_compound_does_not_mix_different_analysis_snapshots():
    result = {"experiment_id": 7, "analysis_id": 11, "verdict": "후보 B 기각", "metrics": ["official"], "notes": []}
    observation = {"experiment_id": 7, "analysis_id": 12, "metrics": ["stale"], "improvement_offer": True}
    merged = insight_answer.combine(result, observation)
    assert merged["metrics"] == ["official"] and merged["verdict"] == "후보 B 기각"
    assert not merged.get("improvement_offer") and "일치하지" in merged["notes"][0]


def test_presentation_reference_can_be_either_named_alternative():
    calls = []
    graph = router.build(readers=router.Readers(result=lambda q: calls.append(q) or {"experiment_id": q["experiment_id"]})).compile(checkpointer=InMemorySaver())
    context = {"experiment_id": 123, "labels": ["A", "B"], "candidate_labels": ["A"], "baseline_labels": ["B"]}
    reply = router.ask(graph, "후보 A와 B의 성능을 비교하고 판정 근거와 개선할 점을 알려줘.",
                       user_id=1, thread_id="new-experiment", context=context)
    assert reply["route"] == "result" and calls[0]["experiment_id"] == 123
    assert calls[0]["candidates"] == ["A", "B"]
    assert "problem_analysis" in calls[0]["aspects"]
