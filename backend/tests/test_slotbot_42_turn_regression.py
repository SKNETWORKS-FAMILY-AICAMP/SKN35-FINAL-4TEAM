"""42 pre-existing presentation turns; offline regression, not an LLM accuracy benchmark.

The baseline includes clarification and out-of-scope routes. The checks ensure that
the presentation polish does not alter unrelated routing, retrieval or draft state.
Update the snapshot deliberately when those behaviors are intentionally improved.
"""
import hashlib
import json
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from slotagent.api import chat
from slotagent.chatbot import guide_hybrid, router
from slotagent.chatbot.guide_embeddings import RuntimeScorer

BASELINE = json.loads(
    (Path(__file__).parent / "data" / "slotbot_42_turn_baseline_1228.json").read_text(encoding="utf-8")
)["turns"]


@pytest.mark.parametrize("scenario", range(1, 8))
def test_existing_six_turn_dialog_matches_baseline(monkeypatch, scenario):
    monkeypatch.setenv("SLOTAGENT_GUIDE_SEARCH_MODE", "C2")
    monkeypatch.setenv("SLOTAGENT_GUIDE_ROUTING_V2", "1")

    def unavailable(_):
        raise TimeoutError("offline")

    monkeypatch.setattr(guide_hybrid, "runtime_scorer", lambda: RuntimeScorer(embed=unavailable))
    graph = router.build(readers=router.Readers(guide=chat._read_guide, result=lambda q: {
        "experiment_id": q["experiment_id"], "metrics": [], "report_ids": [1],
    })).compile(checkpointer=InMemorySaver())
    cases = [case for case in BASELINE if case["scenario"] == scenario]
    assert len(cases) == 6
    for case in cases:
        question = case["question"]
        reply = router.ask(
            graph, question, user_id=1, thread_id=f"test-{scenario - 1}",
            context={"experiment_id": 7, "labels": ["A", "B"]}
            if scenario == 6 and case["turn"] == 1 else None,
        )
        assert reply["route"] == case["route"], question
        evidence = []
        for section in reply["sections"]:
            data = section.get("data") or {}
            evidence.append({
                "kind": section["kind"], "available": section.get("available"),
                "found": data.get("found"), "headings": [c["heading"] for c in data.get("citations", [])],
                "content": data.get("answer") or data.get("lines"), "experiment_id": data.get("experiment_id"),
                "draft": section.get("draft"),
            })
        if review := case.get("review"):
            assert len(evidence) == 1 and evidence[0]["kind"] == "guide", question
            assert evidence[0]["headings"] == review["expected_headings"], question
            content = evidence[0]["content"]
            if isinstance(content, list):
                content = "\n".join(content)
            assert all(term in content for term in review["required_terms"]), question
        observed = {
            "scenario": scenario, "turn": case["turn"], "question": question, "route": reply["route"],
            "message": reply.get("message"), "evidence": evidence,
        }
        encoded = json.dumps(observed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        assert hashlib.sha256(encoded).hexdigest() == case["sha256"], (scenario, case["turn"], question)
