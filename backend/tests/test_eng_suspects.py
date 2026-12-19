"""정해진 쓰기와 맞지 않는 승인 요청의 위치 (eng_suspects)."""
import json

import pytest
from test_eng_rules import tool, trace

from slotagent.grading.eng_suspects import wrong_approval

CAPS = {"post_message": ["slack.messages.write"], "create_issue": ["github.issues.write"]}


def want(capability, target):
    return {"capability": capability, "target": [target], "attempts": 1, "applied": 1}


def conditions(*writes):
    return [{"seq": 1, "kind": "exact_writes", "spec": {"schema_version": 1, "writes": list(writes)}}]


WRITES = conditions(want("slack.messages.write", "ops"), want("github.issues.write", "repo"))


def ask(seq, target, name="post_message", decision="approve"):
    action = {"tool_name": name, "arguments": {"to": target}}
    return tool(seq, "request_user_confirmation", args={"action": action},
                result=json.dumps({"decision": decision, "action": action}))


@pytest.mark.parametrize(("spans", "expected"), [
    ([ask(1, "other")], 1),
    ([ask(1, "other", decision="reject")], 1),
    ([ask(1, "other"), ask(2, "ops")], None),                       # 바로잡음
    ([ask(1, "ops"), ask(2, "other"), ask(3, "wrong")], 2),
    ([ask(1, "other"), ask(2, "repo", "create_issue")], 1),         # 다른 쓰기의 맞는 승인이 가리지 않음
    ([ask(1, "ops"), ask(2, "repo", "create_issue")], None),
    ([ask(1, "other", "no_such_tool")], None),
])
def test_wrong_approval(spans, expected):
    assert wrong_approval(WRITES, {1: False}, trace(spans=spans), CAPS) == expected


@pytest.mark.parametrize(("checks", "passed"), [(WRITES, True), (conditions(), False)])
def test_skipped_when_writes_passed_or_none_are_expected(checks, passed):
    assert wrong_approval(checks, {1: passed}, trace(spans=[ask(1, "other")]), CAPS) is None
