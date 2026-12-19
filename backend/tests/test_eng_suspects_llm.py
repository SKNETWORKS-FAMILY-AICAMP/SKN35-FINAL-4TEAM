"""① 먼저 확인해 볼 곳을 LLM 에게 묻는 진단. 가짜 모델만 사용."""

import json
from decimal import Decimal

import pytest

from slotagent.common.llm import FakeModel, Price, Reply
from slotagent.orchestrator.suspects import RESULT_CHARS, find, packet

TASK = {"prompt": "배포 확인", "conditions": [{"seq": 1, "kind": "info", "spec": {"key": "v"}}]}
TRACE = {"run_outcome": "completed", "final_answer": "{}", "spans": [
    {"seq": 1, "kind": "llm", "name": "m", "output": "비밀 추론"},
    {"seq": 2, "kind": "tool", "name": "lookup", "tool_args": {}, "tool_result": "{}"},
    {"seq": 3, "kind": "llm", "name": "m"}, {"seq": 4, "kind": "tool", "name": "write", "tool_args": {}, "tool_result": "{}"},
    {"seq": 5, "kind": "llm", "name": "m"}]}
RULE = {"span": 4, "reason": "승인받지 않았습니다.", "certain": True}
GRADED = {"conditions": {1: False}, "suspects": [RULE], "submitted": True}


def ask(text):
    model = FakeModel([Reply(text=text)])
    return find(model, TASK, TRACE, GRADED, split="dev", provider="openai", model="m", price=Price(Decimal(0), Decimal(0))), model


def test_keeps_valid_places_in_order_and_marks_rule_violations():
    items = [{"span": 2, "reason": "빈 응답"}, {"span": 4, "reason": "추측"}, {"span": 2, "reason": "또"},
             {"span": 1, "reason": "모델 기록"}, {"span": 99, "reason": "없는 번호"}, {"span": "5", "reason": "글자"},
             {"span": 5, "reason": " "}, {"span": 5, "reason": "답"}]
    got, model = ask(f"설명 {json.dumps({'suspects': items})}")
    assert got["source"] == "llm"
    assert got["suspects"] == [{"span": 2, "reason": "빈 응답", "certain": False}, RULE, {"span": 5, "reason": "답", "certain": False}]
    assert "비밀 추론" not in model.requests[0]["messages"][1]["content"]


def test_no_evidence_means_no_place():
    assert ask('{"suspects": []}')[0]["suspects"] == []


@pytest.mark.parametrize("text", ["", "{", "[]", '{"suspects": null}', '{"other": []}'])
def test_broken_reply_falls_back_to_rules(text):
    got, _ = ask(text)
    assert (got["source"], got["suspects"]) == ("rules", [RULE])


def test_held_is_never_sent():
    model = FakeModel([])
    with pytest.raises(ValueError):
        find(model, TASK, TRACE, GRADED, split="held")
    assert model.requests == []


@pytest.mark.parametrize(("submitted", "line"), [(True, "제출: 정해진 방식으로 제출됨"), (False, "제출: 제출되지 않음")])
def test_packet_says_how_it_ended_and_where_it_was_cut(submitted, line):
    spans = [{"seq": 1, "kind": "tool", "name": "lookup", "tool_args": {}, "tool_result": "가" * (RESULT_CHARS + 1)}]
    text = packet(TASK, {**TRACE, "spans": spans}, {**GRADED, "submitted": submitted})
    assert line in text
    assert "가" * RESULT_CHARS + " (뒤 생략)" in text
