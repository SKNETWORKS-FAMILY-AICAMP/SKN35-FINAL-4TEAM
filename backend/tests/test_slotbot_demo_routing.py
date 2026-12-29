"""Offline regression for natural presentation questions and scoped verdicts."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.api import chat
from slotagent.chatbot import guide_hybrid, router


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")

    class OfflineScorer:
        threshold = .35

        def scores(self, question):
            raise ValueError("offline regression")

    monkeypatch.setattr(guide_hybrid, "runtime_scorer", OfflineScorer)


@pytest.mark.parametrize("mode", ["A", "B", "C2"])
@pytest.mark.parametrize("question", [
    "이 플랫폼에서 에이전트를 비교하려면 어떻게 연결해야 해?",
    "SlotAgent에서 에이전트를 평가하려면 어떻게 등록하나요?",
    "에이전트끼리 비교할 때 어떻게 연결하면 돼?",
])
def test_natural_connection_overview(monkeypatch, mode, question):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", mode)
    graph = router.build(readers=router.Readers(guide=chat._read_guide)).compile()
    result = router.ask(graph, question, user_id=1)
    assert result["route"] == "guide"
    answer = result["sections"][0]["data"]
    assert answer["authoritative_guide"]
    assert all(term in answer["answer"] for term in ("파일 명세", "Runner", "API"))


@pytest.mark.parametrize("mode", ["A", "B", "C2"])
def test_runner_without_cli_keyword(monkeypatch, mode):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", mode)
    graph = router.build(readers=router.Readers(guide=chat._read_guide)).compile(
        checkpointer=InMemorySaver())
    reply = router.ask(graph, "러너를 사용하려면 무엇을 준비해야 해?", user_id=1, thread_id="runner")
    assert reply["route"] == "guide"
    answer = reply["sections"][0]["data"]["answer"]
    assert all(term in answer for term in ("Plus", "Python", "uv", "JSON/YAML 명세가 필요하지 않습니다"))
    followup = router.ask(graph, "그럼 JSON이나 YAML 파일 없이 연결할 수 있는 거야?",
                          user_id=1, thread_id="runner")
    assert followup["route"] == "guide"
    data = followup["sections"][0]["data"]
    assert "JSON/YAML 명세가 필요하지 않습니다" in data.get("answer", "\n".join(data["lines"]))


@pytest.mark.parametrize("question,aspect", [
    ("왜 판단 보류야? 두 후보의 성능이 같다는 뜻이야?", "hold_reason"),
    ("왜 판단 보류야?", "hold_reason"),
    ("왜 기각됐어?", "verdict"),
    ("기각된 이유가 뭐야?", "verdict"),
])
def test_short_verdict_reads_active_experiment(question, aspect):
    queries = []

    def read(query):
        queries.append(query)
        return {"experiment_id": query["experiment_id"], "metrics": []}

    graph = router.build(readers=router.Readers(guide=chat._read_guide, result=read)).compile()
    result = router.ask(graph, question, user_id=1, context={"experiment_id": 20, "labels": ["A", "B"]})
    assert result["route"] == "result"
    assert len(queries) == 1 and queries[0]["experiment_id"] == 20
    assert aspect in queries[0]["aspects"]


@pytest.mark.parametrize("question", ["판단 보류란 무엇인가요?", "기각은 무슨 뜻이야?"])
def test_verdict_definition_remains_public_guide(question):
    def no_result(query):
        pytest.fail("definition must not read private experiment data")

    graph = router.build(readers=router.Readers(guide=chat._read_guide, result=no_result)).compile()
    assert router.ask(graph, question, user_id=1, context={"experiment_id": 20})["route"] == "guide"
