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

# Independently check the changed turns' meaning; hashes alone do not prove relevance.
REVIEWED_CONTENT = {
    (1, 2): (("파일 명세", "Runner", "외부 API"), ()),
    (1, 3): (("파일 명세", "Runner", "외부 API"), ()),
    (2, 1): (("파일 업로드로 연결", "JSON", "YAML"), ("연결 코드", "doctor")),
    (2, 2): (("에이전트 이름", "모델명", "도구 정의"), ("Runner", "doctor")),
    (2, 3): (("JSON", "YAML"), ("Runner", "doctor")),
    (2, 4): (("공개 저장소", "JSON/YAML", "비공개 저장소"), ("Runner", "doctor")),
    (2, 5): (("내 에이전트", "검증", "슬롯"), ("Runner", "doctor")),
    (2, 6): (("비교 가능한 슬롯", "후보", "초안"), ("Runner", "doctor")),
    (3, 1): (("실행 프로그램", "설정 파일", "slotagent-runner agent", "slotagent-runner start"), ()),
    (3, 2): (("파일 명세:", "Runner:", "Plus 전용"), ("외부 API",)),
    (3, 3): (("Plus", "Python", "uv", "JSON/YAML"), ()),
    (3, 4): (("10분", "한 번", "연결 코드 받기", "start", "login"), ()),
    (3, 5): (("내 PC와 연결됐습니다", "slotagent-runner agent", "slotagent-runner start", "doctor", "PASS"), ()),
    (3, 6): (("CLI", "설정 파일형", "start", "LINK_CODE_INVALID"), ()),
    (4, 1): (("API A/B 비교", "운영자"), ("Runner", "doctor")),
    (4, 2): (("운영자", "API A·B", "URL"), ("Runner", "doctor")),
    (4, 3): (("HTTP 상태", "인증 실패", "시간 초과"), ("Runner", "doctor")),
    (4, 4): (("참고용 진단", "동일한 사용자 질문"), ("Runner", "doctor")),
    (4, 5): (("정식 평가가 아닙니다", "승자·순위", "산출하지 않습니다"), ("Runner", "doctor")),
    (4, 6): (("정식 평가가 아닙니다", "승자·순위", "산출하지 않습니다"), ("Runner", "doctor")),
    (7, 1): (("에이전트 간 비교(본인 소유 포함)", "이용 불가", "최대 3회"), ()),
    (7, 2): (("Plus 구독 회원만", "참고용 진단", "로그인 후"), ("doctor",)),
    (7, 5): (("실행 프로그램", "설정 파일", "10분", "slotagent-runner agent", "slotagent-runner start"), ()),
    (7, 6): (("Plus 전용", "본인 소유 포함", "Runner", "기간 제한 없이"), ()),
}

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
        if (scenario, case["turn"]) in REVIEWED_CONTENT:
            required, forbidden = REVIEWED_CONTENT[scenario, case["turn"]]
            answer_text = " ".join(
                " ".join(item["content"]) if isinstance(item["content"], list) else item["content"] or ""
                for item in evidence
            )
            assert all(word in answer_text for word in required), (question, required, answer_text)
            assert not any(word in answer_text for word in forbidden), (question, forbidden, answer_text)
        encoded = json.dumps(observed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        assert hashlib.sha256(encoded).hexdigest() == case["sha256"], (scenario, case["turn"], question)
