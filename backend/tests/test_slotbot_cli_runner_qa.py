"""Offline CLI Runner guide QA; no DB, paid model calls or external tools."""
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.api import chat
from slotagent.chatbot import guide, guide_hybrid, router


class OfflineScorer:
    threshold = .35

    def scores(self, _):
        raise ValueError("offline")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setattr(guide_hybrid, "runtime_scorer", OfflineScorer)


@pytest.mark.parametrize("mode", ["A", "B", "C2"])
@pytest.mark.parametrize(("question", "heading", "terms"), [
    ("무료 회원도 CLI Runner를 사용할 수 있어?", "Runner를 사용하려면 무엇을 준비해야 하나요?", ("Plus", "무료 계정", "사용할 수 없습니다")),
    ("CLI Runner 연결이 정상적으로 됐는지 어떻게 확인해?", "실행 프로그램을 CLI Runner에 어떻게 연결하나요?", ("내 PC와 연결됐어요", "doctor 명령을 별도로 실행할 필요가 없습니다")),
    ("CLI Runner를 설치하려면?", "저장소 없이 CLI Runner를 설치하려면 어떻게 하나요?", ("10분", "Python", "uv", "slotagent-runner --help")),
    ("CLI 실행 프로그램은 JSON YAML이 필요해?", "Runner를 사용하려면 무엇을 준비해야 하나요?", ("JSON/YAML 명세가 필요하지 않습니다", "설정 파일 방식")),
    ("CLI Runner에서 내 실제 도구로 시험하면 웹 리포트에 나오나요?", "CLI Runner에서 내 실제 도구로 시험하면 웹 리포트에 나오나요?", ("웹 리포트·교체 판정에 포함되지 않습니다", "PC에만")),
    ("CLI Runner 버전과 도구 구성 비교 방법은?", "CLI Runner로 버전 또는 도구 구성을 비교할 수 있나요?", ("참고용", "3·7·14")),
])
def test_cli_questions(monkeypatch, mode, question, heading, terms):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", mode)
    response = guide.retrieve({"text": question})
    assert response["found"] and response["authoritative_guide"]
    assert [c["heading"] for c in response["citations"]] == [heading]
    assert all(term in response["answer"] for term in terms)


def test_cli_context_and_named_experiment_boundary(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    reads = []
    def result(q):
        reads.append(q)
        return {"experiment_id": q["experiment_id"], "metrics": []}
    graph = router.build(readers=router.Readers(guide=chat._read_guide, result=result)).compile(checkpointer=InMemorySaver())
    turns = [
        ("CLI Runner를 설치하려면 어떻게 해?", "10분"),
        ("그럼 연결은 어떻게 해?", "slotagent-runner agent"),
        ("연결이 됐는지 어떻게 확인해?", "내 PC와 연결됐어요"),
        ("무료 회원도 쓸 수 있어?", "무료 계정"),
        ("실제 도구로 시험한 결과를 리포트로 볼 수 있어?", "웹 리포트·교체 판정에 포함되지 않습니다"),
    ]
    for question, term in turns:
        reply = router.ask(graph, question, user_id=1, thread_id="cli")
        assert reply["route"] == "guide", (question, reply["route"])
        assert term in reply["sections"][0]["data"]["answer"], question
    assert reads == []
    reply = router.ask(graph, "실험 #45의 결과를 알려줘", user_id=1, thread_id="cli")
    assert reply["route"] == "result" and reads[-1]["experiment_id"] == 45
