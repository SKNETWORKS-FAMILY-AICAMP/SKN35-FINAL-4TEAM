"""Opt-in live guide smoke test, isolated from databases and customer data."""

import json
import os
from contextlib import nullcontext

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from test_slotbot_api import ExperimentStore

from slotagent.api import chat, eng_app
from slotagent.common.llm import ModelError, ProviderModel

LIVE_MODEL = os.getenv("SLOTAGENT_LIVE_GUIDE_MODEL", "").strip()


@pytest.mark.skipif(not LIVE_MODEL, reason="Set SLOTAGENT_LIVE_GUIDE_MODEL to authorize three live calls")
@pytest.mark.parametrize(("question", "expected_heading"), [
    ("Runner란?", "Runner란 무엇인가요?"),
    ("API A/B 비교 결과로 응답시간과 오류를 볼 수 있나?", "API A/B 비교에서 어떤 결과를 볼 수 있나요?"),
    ("신뢰 구간이 뭐야?", "신뢰구간"),
], ids=["runner", "api_ab", "confidence"])
def test_live_guide_rag_integration(monkeypatch, question, expected_heading):
    """One live call per selected case; no retries, DB, or experiment queries."""
    store, saver = ExperimentStore(), InMemorySaver()
    monkeypatch.delenv("SLOTAGENT_PUBLIC_URL", raising=False)
    monkeypatch.setenv("SLOTAGENT_USER_ID", "1")
    monkeypatch.setenv("SLOTAGENT_CHAT_MODEL", LIVE_MODEL)
    monkeypatch.setattr(chat.db, "get_database_url", lambda: "unused")
    monkeypatch.setattr(chat.runtime, "checkpointer", lambda _: nullcontext(saver))

    def forbid_result(*args, **kwargs):
        pytest.fail("Guide must not read private experiment results")

    monkeypatch.setattr(chat.results, "answer", forbid_result)
    calls = []
    replies = []

    class TracedProvider(ProviderModel):
        def chat(self, **request):
            prompt = json.loads(request["messages"][-1]["content"])
            assert set(prompt) == {"question", "documents"}
            assert request["tools"] == [] and request["max_api_retries"] == 0
            record = {"model": request["model"]}
            calls.append(record)
            try:
                reply = super().chat(**request)
            except ModelError as exc:
                record["error"] = exc.reason
                raise
            record.update(source=reply.source, input_tokens=reply.in_tokens, output_tokens=reply.out_tokens,
                          elapsed=reply.duration_sec, finish_reason=reply.finish_reason)
            replies.append(reply.text)
            return reply

    model = TracedProvider()
    monkeypatch.setattr(chat, "ProviderModel", lambda: model)
    with TestClient(eng_app.create_app(connect=lambda: nullcontext(store))) as client:
        def ask(question):
            response = client.post("/api/chat/ask", json={"text": question})
            assert response.status_code == 200
            result = response.json()
            assert result["route"] == "guide"
            return result["sections"][0]["data"]

        missed = ask("양자컴퓨터 가이드 사용법")
        assert not missed["found"] and not calls
        answer = ask(question)
        assert len(calls) == 1
        if answer["generation_status"] != "generated":
            # Fixed public-manual questions only. Never print API headers or provider exceptions.
            print(json.dumps({"question": question, "generation_status": answer["generation_status"],
                              "model_output": replies[-1][:6000] if replies else None,
                              "retrieved_lines": answer["lines"], "call": calls[-1]}, ensure_ascii=False))
        assert answer["generation_status"] == "generated", (question, calls[-1])
        assert answer["answer"] and answer["answer_citations"]
        assert any(expected_heading in cite["heading"] for cite in answer["answer_citations"])
        for cite in answer["answer_citations"]:
            idx = next(i for i, source in enumerate(answer["citations"])
                       if source["heading"] == cite["heading"])
            assert cite["quote"] in answer["lines"][idx].partition("\n")[2]
        print(json.dumps({"question": question, "answer": answer["answer"],
                          "citations": answer["answer_citations"], "call": calls[-1]}, ensure_ascii=False))
