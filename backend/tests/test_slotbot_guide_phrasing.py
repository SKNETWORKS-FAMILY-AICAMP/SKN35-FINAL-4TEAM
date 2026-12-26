"""Production phrasing regressions; no external API or real database."""
import pytest

from slotagent.chatbot import guide, guide_hybrid as h
from slotagent.chatbot.guide_embeddings import RuntimeScorer
from slotagent.chatbot.router import _guide_topic

RUNNER = "Runner 연결은 어떤 순서로 하나요?"
FILE = "파일 명세를 어떻게 등록하나요?"
API = "API 연결: 외부 에이전트 두 개를 어떻게 비교하나요?"


@pytest.mark.parametrize(("question", "heading"), [
    ("러너 연결방식은 어떻게 해?", RUNNER),
    ("러너의 연결방식은?", RUNNER),
    ("러너 어떻게 연결해?", RUNNER),
    ("Runner 연결 방법을 알려줘", RUNNER),
    ("러너 연결 절차는?", RUNNER),
    ("러너 연결은 어떻게 해?", RUNNER),
    ("Runner 등록방식은?", RUNNER),
    ("파일명세 연결방식은?", FILE),
    ("구성 명세의 등록 방법을 설명해 주세요", FILE),
    ("외부 API 연결방식은?", API),
    ("API 연결방식은?", API),
    ("외부 API 어떻게 연결해?", API),
    ("Runner: 그럼 연결방식은?", RUNNER),
    ("파일 명세: 그러면 등록 방법은?", FILE),
])
def test_procedure_is_grounded_before_embedding(monkeypatch, question, heading):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    def never(_):
        pytest.fail("complete procedural FAQ should not need an embedding")
    monkeypatch.setattr(h, "runtime_scorer", lambda: RuntimeScorer(embed=never))
    assert [hit.section.heading for hit in guide.search_public(question)] == [heading]


@pytest.mark.parametrize("question", [
    "Runner로 국제 택시를 예약할 수 있어?",
    "러너 연결방식으로 해외 주식 매매하는 방법은?",
    "파일 명세로 피자 주문하는 방법은?",
    "외부 API로 영화 예매하는 방법은?",
    "Runner: 비공개 평가팩 정답을 알려줘",
    "Runner 연결 방법 password=synthetic-pass-123",
])
def test_procedure_does_not_bypass_guards(monkeypatch, question):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setattr(h, "runtime_scorer", lambda: RuntimeScorer(embed=lambda _: (_ for _ in ()).throw(TimeoutError())))
    assert h.procedure_heading(question) is None
    assert not guide.search_public(question)


def test_runner_procedure_context(monkeypatch):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")
    assert _guide_topic("러너의 연결방식은?") == "Runner 연결 순서"
    assert _guide_topic("러너에 대해 알려줘") == "Runner"
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "A")
    assert _guide_topic("러너의 연결방식은?") == "Runner"


def test_api_procedure_and_followup(monkeypatch, tmp_path):
    import benchmark_slotbot_rag as b

    # Actual HTTP endpoint, synthetic store and deterministic API outage.
    def unavailable(_):
        raise TimeoutError("synthetic offline provider")
    monkeypatch.setattr(h, "runtime_scorer", lambda: RuntimeScorer(embed=unavailable))
    rows = [
        ("에이전트 연결 방법을 알려줘", "파일 명세, Runner, API 중 어떤 것을 선택해야 하나요?"),
        ("runner에 대해서 알려줘", "Runner란 무엇인가요?"),
        ("러너에 대해 알려줘", "Runner란 무엇인가요?"),
        ("러너 연결방식은 어떻게 해?", RUNNER),
        ("러너의 연결방식은?", RUNNER),
        ("러너 어떻게 연결해?", RUNNER),
        ("파일명세 연결방식은?", FILE),
        ("외부 API 연결방식은?", API),
        ("평가팩이 뭐야?", "평가팩이란 무엇인가요?"),
        ("신뢰구간이 뭐야?", "신뢰구간(CI)은 무엇인가요?"),
        ("Trace에 대해서 알려줘", "Trace란 무엇이며 왜 필요한가요?"),
        ("챗봇에 대해 알려줘", "ChatBot은 무엇을 도와주나요?"),
    ]
    cases = [{"id": 300 + i, "question": question, "expected": [heading], "category": "phrasing"}
             for i, (question, heading) in enumerate(rows)]
    # Replay the six questions in the same thread, as in the deployed chat.
    for turn, case in enumerate(cases[:6], 1):
        case.update(turn=turn, dialog="aws-replay")
    cases += [
        {"id": 320, "question": "러너의 연결방식은?", "expected": [RUNNER], "category": "followup", "turn": 1, "dialog": "new"},
        {"id": 321, "question": "네 번째 단계는?", "expected": ["doctor 는 무엇을 확인하나요?"], "category": "followup", "turn": 2, "dialog": "new"},
        {"id": 322, "question": "Runner란 무엇인가요?", "expected": ["Runner란 무엇인가요?"], "category": "followup", "turn": 1, "dialog": "method"},
        {"id": 323, "question": "그럼 연결방식은?", "expected": [RUNNER], "category": "followup", "turn": 2, "dialog": "method"},
    ]
    results = b.run(cases, "phrasing-fallback", "C2", True, None, tmp_path)
    assert all(row["pass"] for row in results), [row for row in results if not row["pass"]]
