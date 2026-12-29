"""Focused offline regression of the three partial AWS guide answers."""
import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.api import chat
from slotagent.chatbot import guide_hybrid, router


@pytest.mark.parametrize("mode", ["A", "B", "C2"])
@pytest.mark.parametrize("topic,question", [
    ("runner", "실행 프로그램형 Runner도 doctor 명령이 필요해?"),
    ("api", "외부 API로 연결할 때 어떤 정보가 필요해?"),
    ("plus", "Plus 회원만 이용할 수 있는 기능을 표로 정리해 줘."),
])
def test_aws_partial_guide_answers(monkeypatch, mode, topic, question):
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", mode)

    class OfflineScorer:
        threshold = .35

        def scores(self, question):
            raise ValueError("offline regression: no external embeddings")

    monkeypatch.setattr(guide_hybrid, "runtime_scorer", OfflineScorer)
    graph = router.build(readers=router.Readers(guide=chat._read_guide)).compile(
        checkpointer=InMemorySaver())
    if topic == "runner":
        previous = router.ask(graph, "Python 없이 uv만 있어도 Runner를 설치할 수 있어?",
                              user_id=1, thread_id="focused")
        assert previous["route"] == "guide"
    reply = router.ask(graph, question, user_id=1, thread_id="focused")
    assert reply["route"] == "guide"
    data = reply["sections"][0]["data"]
    assert data["found"]
    answer = data["answer"]
    if topic == "runner":
        assert data["authoritative_guide"]
        assert data["citations"][0]["heading"] == "실행 프로그램을 CLI Runner에 어떻게 연결하나요?"
        assert answer.startswith("실행 프로그램형은 login·doctor·run을 별도로 실행할 필요가 없습니다.")
        assert "slotagent-runner agent" in answer
        assert "설정 파일형은 slotagent-runner start로 연결·점검·비교 대기를 한 번에 진행합니다" in answer
        assert "기존 login → doctor → run도 사용할 수 있습니다" in answer
    elif topic == "api":
        assert data["authoritative_guide"]
        assert all(term in answer for term in ("운영자", "API URL", "인증 정보", "API A·B",
                                               "정식 외부 에이전트 평가는 Plus 전용"))
        # Support scope must follow the retrieved manual when the API feature evolves.
        scope = next(line.partition("\n")[2] for line in data["lines"]
                     if line.startswith("API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?"))
        assert scope and scope in answer
    else:
        assert data["authoritative_policy"]
        assert data["table"]["headers"] == ["기능", "Plus 이용 범위"]
        assert len(data["table"]["rows"]) == 5
        assert "Free 회원도" in data["table"]["note"]
        assert any("Runner" in row[0] for row in data["table"]["rows"])
