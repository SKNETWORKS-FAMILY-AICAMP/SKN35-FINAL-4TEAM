import json

import pytest

from slotagent.chatbot import guide
from slotagent.chatbot.guide_answer import GuideAnswerer
from slotagent.common.llm import FakeModel, ModelError, Reply

QUESTION = "Runner란?"


def payload(data):
    quote = data["lines"][0].split("\n", 1)[1].split("다.", 1)[0] + "다."
    return {"answer": "Runner는 사용자 쪽 실행 환경에서 에이전트를 실행하는 방식이에요.",
            "sources": [{"id": 1, "quote": quote}]}


def test_grounded_generation_uses_only_manual_and_current_question():
    data = guide.retrieve({"text": QUESTION})
    expected = payload(data)
    model = FakeModel([Reply(text=json.dumps(expected, ensure_ascii=False))])
    result = GuideAnswerer(model, "openai", "fake").generate(QUESTION, data)
    assert result["generation_status"] == "generated"
    assert result["answer"] == expected["answer"]
    assert result["answer_citations"] == [{**data["citations"][0], "quote": expected["sources"][0]["quote"]}]
    assert result["lines"] == data["lines"] and "answer" not in data
    assert len(model.requests) == 1
    req = model.requests[0]
    assert req["tools"] == [] and req["max_api_retries"] == 0 and req["timeout_sec"] == 25
    assert json.loads(req["messages"][1]["content"]) == {
        "question": QUESTION, "documents": [{"id": i, "text": line} for i, line in enumerate(data["lines"], 1)],
    }


@pytest.mark.parametrize("reply", [
    Reply(text="not JSON"),
    Reply(text='{"answer":"허위", "sources":[]}'),
    Reply(text='{"answer":"허위", "sources":[{"id":99,"quote":"없는 문서의 인용문입니다."}]}'),
    Reply(text='{"answer":"허위", "sources":[{"id":true,"quote":"없는 문서의 인용문입니다."}]}'),
    Reply(text='{"answer":"허위", "sources":[{"id":1,"quote":"없는 문서의 인용문입니다."}]}'),
    Reply(text='{"answer":"허위", "sources":[{"id":1,"quote":"Runner란 무엇인가요?"}]}'),
    Reply(text='{"answer":"허위", "sources":[{"id":1,"quote":" " }]}'),
    Reply(text='{"answer":"허위", "sources":[]}', finish_reason="length"),
    Reply(text="", finish_reason="refusal"),
    ModelError("timeout_wall_clock"),
    ModelError("auth_error"),
])
def test_invalid_or_failed_generation_preserves_verbatim_retrieval(reply):
    data = guide.retrieve({"text": QUESTION})
    model = FakeModel([reply])
    result = GuideAnswerer(model, "openai", "fake").generate(QUESTION, data)
    assert result == {**data, "generation_status": "extractive"}
    assert "answer" not in result


def test_no_retrieved_documents_skips_model():
    data = guide.retrieve({"text": "양자컴퓨터 가이드 사용법"})
    model = FakeModel([])
    assert GuideAnswerer(model, "openai", "fake").generate("양자컴퓨터 가이드 사용법", data) == data
    assert not model.requests


def test_insufficient_returns_fixed_message_not_untrusted_text():
    data = guide.retrieve({"text": QUESTION})
    model = FakeModel([Reply(text='{"answer":null,"sources":[]}')])
    result = GuideAnswerer(model, "openai", "fake").generate(QUESTION, data)
    assert result["generation_status"] == "insufficient"
    assert "충분한 근거" in result["answer"] and "answer_citations" not in result


def test_non_manual_citation_cannot_be_sent():
    data = guide.retrieve({"text": QUESTION})
    data["citations"][0]["path"] = "HANDOFF.md"
    model = FakeModel([])
    result = GuideAnswerer(model, "openai", "fake").generate(QUESTION, data)
    assert result["generation_status"] == "extractive" and not model.requests


@pytest.mark.parametrize("case", ["distinct", "duplicate", "not_verbatim"])
def test_confidence_live_reply_multiple_quotes_from_one_document(case):
    """Replay the reported gpt-5.4-mini reply: both distinct quotes occur in document 1."""
    question = "신뢰 구간이 뭐야?"
    data = guide.retrieve({"text": question})
    assert len(data["lines"]) == 1
    first = (
        "신뢰구간은 제한된 문항 결과로 추정한 후보 간 차이의 불확실성을 나타내는 범위입니다. "
        "예를 들어 성공률 차이 B−A가 +5%p이고 신뢰구간이 −2%p~+12%p라면, B가 더 낫다는 단정에는 주의가 필요합니다."
    )
    second = (
        "구간이 넓으면 차이를 더 명확히 판단하기 위한 추가 평가가 필요할 수 있습니다. "
        "신뢰구간을 개별 답변의 정답 확률로 해석하면 안 됩니다."
    )
    text = (
        "신뢰구간(CI)은 제한된 문항 결과로 추정한 후보 간 차이의 불확실성을 나타내는 범위입니다. "
        "예를 들어 구간이 넓으면 차이를 더 명확히 판단하기 위한 추가 평가가 필요할 수 있습니다. "
        "또한 신뢰구간을 개별 답변의 정답 확률로 해석하면 안 됩니다."
    )
    other = {"distinct": second, "duplicate": first, "not_verbatim": "이 문장은 원문에 없습니다."}[case]
    model = FakeModel([Reply(text=json.dumps({"answer": text, "sources": [
        {"id": 1, "quote": first}, {"id": 1, "quote": other},
    ]}, ensure_ascii=False))])
    result = GuideAnswerer(model, "openai", "fake").generate(question, data)
    if case == "distinct":
        assert result["generation_status"] == "generated"
        assert result["answer"] == text
        assert result["answer_citations"] == [
            {**data["citations"][0], "quote": first}, {**data["citations"][0], "quote": second},
        ]
    else:
        assert result == {**data, "generation_status": "extractive"}


def test_short_guide_rejects_overlong_generated_answer_even_with_valid_citation():
    data = guide.retrieve({"text": QUESTION})
    expected = payload(data)
    expected["answer"] = "Runner 안내를 길게 반복합니다. " * 40
    model = FakeModel([Reply(text=json.dumps(expected, ensure_ascii=False))])
    result = GuideAnswerer(model, "openai", "fake").generate(QUESTION, data)
    assert result["generation_status"] == "extractive" and "answer" not in result


@pytest.mark.parametrize("prefix", ["문서상으로는 ", "문서상 ", "문서에서는 ", "매뉴얼에 따르면, "])
def test_guide_uses_direct_natural_voice_without_document_preface(prefix):
    data = guide.retrieve({"text": QUESTION})
    expected = payload(data)
    original = expected["answer"]
    expected["answer"] = prefix + original
    model = FakeModel([Reply(text=json.dumps(expected, ensure_ascii=False))])
    result = GuideAnswerer(model, "openai", "fake").generate(QUESTION, data)
    assert result["answer"] == original
    assert result["answer_citations"][0]["quote"] == expected["sources"][0]["quote"]
