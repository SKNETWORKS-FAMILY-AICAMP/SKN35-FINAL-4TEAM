import pytest
from eng_orch_fakes import FakeBrain, MemBackend
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import web
from slotagent.common.checks import CheckError
from slotagent.orchestrator import graph


def test_web_chat_approval_hands_off_draft_without_starting_it():
    backend = MemBackend()
    compiled = graph.build(backend, FakeBrain()).compile(checkpointer=InMemorySaver())
    started = web.start(compiled, user_id=1, text="비용 비교", agent_version_id=1, slot_id=1, pack_version_id=1)
    assert started["pending"]["kind"] == "goal"
    thread = started["thread_id"]
    with pytest.raises(CheckError) as denied:
        web.respond(compiled, user_id=2, thread_id=thread, kind="goal", action="approve")
    assert denied.value.code == "not_found"

    planned = web.respond(compiled, user_id=1, thread_id=thread, kind="goal", action="approve")
    assert planned["pending"]["kind"] == "plan"
    with pytest.raises(CheckError) as stale:
        web.respond(compiled, user_id=1, thread_id=thread, kind="plan", action="approve", approval_hash="stale")
    assert stale.value.code == "invalid_spec"
    assert not backend.exps

    saved = web.respond(compiled, user_id=1, thread_id=thread, kind="plan", action="approve",
                        approval_hash=planned["pending"]["hash"])
    assert saved["pending"]["kind"] == "draft"
    experiment = backend.exps[saved["pending"]["experiment_id"]]
    assert (experiment["status"], experiment["starts"]) == ("draft", 0)
    assert web.respond(compiled, user_id=1, thread_id=thread, kind="plan", action="approve",
                       approval_hash=planned["pending"]["hash"]) == saved
    assert len(backend.exps) == 1
