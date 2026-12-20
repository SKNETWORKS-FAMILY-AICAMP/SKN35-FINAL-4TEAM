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
