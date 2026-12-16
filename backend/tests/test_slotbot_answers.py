"""복합·후속 질문의 실제 답변 확인.

결과 조회 stub 이 저장값 모양 그대로 돌려주고, 라우터가 그 값을 빠뜨리지 않고
한 응답에 담는지 확인합니다. 임시 DB 기반 /api/chat/ask E2E 는 P0 배선 후
test_slotbot_api.py 에서 같은 시나리오로 확인합니다.
"""

from langgraph.checkpoint.memory import InMemorySaver

from slotagent.chatbot import router

BASE = {"experiment_id": 7, "labels": ["A", "B", "C"]}


def _lines(candidate: str) -> dict:
    return {
        "success_rate": f"후보 {candidate} − 기준 A · 성공률 차이 +50.0%p · 판단 보류",
        "cost_per_success": f"후보 {candidate} − 기준 A · 성공 1건당 풀이 비용 차이 -16.00원 · 기준 A 20.00원 · 후보 {candidate} 4.00원",
        "verdict": f"후보 {candidate} 판단 보류",
        "hold_reason": f"후보 {candidate} · 신뢰구간이 0을 포함해 차이를 확정할 수 없음",
        "failed_trials": f"과제 #2 · 반복 1회차 · 후보 {candidate} 실패 시행 #44 · 첫 실패 단계 final_answer",
        "overview": f"후보 {candidate} · 성공 1 / 2건 · 월 예상 비용 1200원",
    }


def _result_reader(calls):
    def result(query):
        calls.append(query)
        aspects = query["aspects"]
        candidates = query["candidates"] or ["B"]
        lines = _lines(candidates[0])
        return {
            "experiment_id": query["experiment_id"],
            "analysis_id": 11,
            "report_ids": [21],
            "verdict": "판단 보류",
            "metrics": [lines[aspect] for aspect in aspects if aspect in lines],
            "notes": [],
            "trials": [
                {"trial_id": 44, "task_id": 2, "label": candidates[0], "success": False,
                 "first_fail_type": "final_answer", "cost_krw": "3.50", "tool_sec": "1.20",
                 "cited": False, "steps": []},
            ] if "failed_trials" in aspects else [],
        }

    return result


def _guide_reader(query):
    return {
        "lines": ["비열등성은 미리 정한 허용 마진 안에 있음을 확인하는 검정입니다."],
        "citations": [{"path": "docs/chatbot/slotbot_design.md", "heading": "질문별 답변 출처"}],
    }


def test_compound_result_question_keeps_every_requested_part_in_one_answer():
    calls = []
    graph = router.build(readers=router.Readers(result=_result_reader(calls))).compile()
    text = "B가 C보다 싼데 왜 보류야? 실패한 문항도 보여줘"
    reply = router.ask(graph, text, user_id=1, context=BASE)

    assert reply["route"] == "result"
    assert set(reply["aspects"]) == {"cost_per_success", "verdict", "hold_reason", "failed_trials"}
    assert reply["candidates"] == ["B", "C"]
    assert calls == [{
        "experiment_id": 7, "user_id": 1, "text": text,
        "aspects": reply["aspects"], "candidates": ["B", "C"],
    }]

    (section,) = reply["sections"]
    assert (section["kind"], section["available"]) == ("result", True)
    data = section["data"]
    joined = "\n".join(data["metrics"])
    assert "성공 1건당 풀이 비용" in joined
    assert "신뢰구간이 0을 포함해" in joined
    assert "첫 실패 단계 final_answer" in joined
    assert [trial["trial_id"] for trial in data["trials"]] == [44]
    assert (data["analysis_id"], data["report_ids"]) == (11, [21])
    assert reply["message"] == ""


def test_compound_result_and_guide_answer_contains_both_with_citations():
    calls = []
    graph = router.build(readers=router.Readers(
        result=_result_reader(calls), guide=_guide_reader,
    )).compile()
    reply = router.ask(graph, "결과 요약하고 사용법도 알려줘", user_id=1, context=BASE)

    assert reply["route"] == "result"
    assert reply["intents"] == ["result", "guide"]
    assert [section["kind"] for section in reply["sections"]] == ["result", "guide"]

    result_section, guide_section = reply["sections"]
    assert result_section["data"]["verdict"] == "판단 보류"
    assert "월 예상 비용 1200원" in result_section["data"]["metrics"][0]
    assert guide_section["available"] is True
    assert guide_section["data"]["citations"] == [
        {"path": "docs/chatbot/slotbot_design.md", "heading": "질문별 답변 출처"},
    ]
    assert reply["message"] == ""


def test_follow_up_answers_with_the_previous_candidate_and_drops_old_sections():
    calls = []
    compiled = router.build(readers=router.Readers(result=_result_reader(calls))).compile(
        checkpointer=InMemorySaver(),
    )

    first = router.ask(compiled, "후보 B 비용 알려줘", user_id=1, context=BASE, thread_id="t1")
    assert first["route"] == "result"
    assert first["candidates"] == ["B"]
    assert calls[0]["aspects"] == ["cost_per_success"]

    second = router.ask(compiled, "그 후보는 왜 보류야?", user_id=1, thread_id="t1")
    assert second["route"] == "result"
    assert second["candidates"] == ["B"]
    assert calls[-1]["experiment_id"] == 7
    assert calls[-1]["candidates"] == ["B"]
    assert set(calls[-1]["aspects"]) == {"verdict", "hold_reason"}

    (section,) = second["sections"]
    assert section["available"] is True
    joined = "\n".join(section["data"]["metrics"])
    assert "후보 B" in joined and "신뢰구간이 0을 포함해" in joined
    assert "풀이 비용" not in joined


def test_follow_up_without_resolvable_candidate_asks_instead_of_guessing():
    calls = []
    graph = router.build(readers=router.Readers(result=_result_reader(calls))).compile()
    reply = router.ask(graph, "그 후보는 왜 보류야?", user_id=1, context=BASE)

    assert reply["route"] == "clarify"
    assert calls == []
    assert "어느 후보" in reply["message"]
    assert reply["sections"] == []
