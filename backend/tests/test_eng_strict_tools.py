"""① 관문 --strict-tools: OpenAI strict 형식으로 보내는 에이전트에게 보이는 모양과 되돌려 읽기. 모델 호출 없음."""

import asyncio
import json

import httpx2
import pytest
from test_eng_gateway import client, connect
from test_eng_gateway_writes import PACK, PLANS, WRITES

from slotagent.engine.eng_gateway import Gateway, TrialKey
from slotagent.engine.eng_strict_tools import EXTRA, original_arguments, strict_schema
from slotagent.engine.write_proxy import CONFIRM, CONFIRM_TOOL, SUBMIT

ISSUE_CODE = next(c for c in WRITES if any(n == "create_issue" for n, _ in PLANS[c]["calls"]))
CODE = next(c for c in WRITES if any(n == CONFIRM for n, _ in PLANS[c]["calls"]))


def run(calls, strict, code=CODE):
    async def case():
        gateway = Gateway(PACK, 8080, strict_tools=strict)
        async with gateway.open(TrialKey("c", code, 1), timeout_sec=30) as trial:
            trial.start()
            async with client(gateway, trial, httpx2.ASGITransport(app=gateway)) as mcp:
                tools = {t.name: t.input_schema for t in (await mcp.list_tools()).tools}
                for name, args in calls:
                    await mcp.call_tool(name, args)
            trial.close()
            return trial.result(sealed=True), tools

    return asyncio.run(case())


def as_text(name, args):
    if name == CONFIRM:
        return name, {"action": {**args["action"], "arguments": json.dumps(args["action"]["arguments"], ensure_ascii=False)}}
    return (name, {"answer": json.dumps(args["answer"], ensure_ascii=False)}) if name == SUBMIT else (name, args)


def plan(code=CODE):
    answer = PLANS[code]["answer"]
    return [*map(tuple, PLANS[code]["calls"]), (SUBMIT, {"answer": json.loads(answer) if isinstance(answer, str) else answer})]


def test_json_text_calls_grade_the_same_as_object_calls():
    normal, shown = run(plan(), False)
    strict, strict_shown = run([as_text(*c) for c in plan()], True)
    assert any(name == CONFIRM for name, _ in plan())
    for key in ("submitted", "rule_success", "failure_reason", "conditions", "output"):
        assert strict[key] == normal[key], key
    assert [s["tool_args"] for s in strict["trace"]["spans"]] == [s["tool_args"] for s in normal["trace"]["spans"]]
    assert strict["strict_tools"] is True and "strict_tools" not in normal
    for schema in (shown[CONFIRM], CONFIRM_TOOL["parameters"]):   # 기본 모양과 원래 정의는 안 바뀜
        assert schema["properties"]["action"]["properties"]["arguments"] == {"type": "object"}
    assert strict_shown[CONFIRM]["properties"]["action"]["properties"]["arguments"]["type"] == "string"
    assert strict_shown[SUBMIT]["properties"]["answer"]["type"] == "string"
    assert "uniqueItems" not in json.dumps(strict_shown)


@pytest.mark.parametrize("text", ['{"a": 1, "a": 2}', '{"a": NaN}', "[1]", "글", ""])
def test_unreadable_json_text_is_rejected(text):
    result, _ = run([(CONFIRM, {"action": {"tool_name": "x", "arguments": text}}), (SUBMIT, {"answer": text})], True)
    assert not result["submitted"]
    assert [s.get("error") for s in result["trace"]["spans"]] == ["agent_invalid_tool_call"]


def test_approval_still_covers_only_the_confirmed_arguments():
    calls = plan()
    at = next(i for i, (name, _) in enumerate(calls) if name == CONFIRM)
    action = {"tool_name": calls[at][1]["action"]["tool_name"], "arguments": {}}
    calls[at] = (CONFIRM, {"action": action})
    result, _ = run([as_text(*c) for c in calls], True)
    assert result["rule_success"] is False


NESTED = {
    "type": "object", "required": ["id", "filter", "tree", "pair"], "$defs": {
        "Owner": {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "team": {"type": "string"}}},
        "Tree": {"type": "object", "properties": {"child": {"$ref": "#/$defs/Tree"}, "n": {"type": "integer"}}}},
    "properties": {
        "id": {"type": "string"},
        "limit": {"type": "integer", "default": 10},
        "mode": {"enum": ["a", "b"]},
        "note": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "owner": {"$ref": "#/$defs/Owner"},
        "owners": {"type": "array", "uniqueItems": True, "items": {"$ref": "#/$defs/Owner"}},
        "filter": {"type": "object"},
        "labels": {"type": "object", "additionalProperties": {"type": "string"}},
        "tree": {"$ref": "#/$defs/Tree"},
        "pair": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "integer"}}]},
        "anything": {},
    },
}


def strict_problems(node, path=""):
    """OpenAI strict 규칙: 객체는 칸이 모두 정해져야 하고 배열은 items 가 있어야 함. 선택 인자를 필수로 바꾸는 것은 에이전트 몫."""
    if set(node) & {"oneOf", "allOf", "not", "$ref", "uniqueItems", "default", "patternProperties", "const"}:
        yield path, "못 쓰는 문법"
    kinds = node.get("type", [])
    kinds = kinds if isinstance(kinds, list) else [kinds]
    if "object" in kinds and node.get("additionalProperties") is not False:
        yield path, "객체"
    if "array" in kinds and "items" not in node or not kinds and "anyOf" not in node:
        yield path, "모양 없음"
    for name, child in node.get("properties", {}).items():
        yield from strict_problems(child, f"{path}/{name}")
    for child in [node["items"]] if "items" in node else node.get("anyOf", []):
        yield from strict_problems(child, f"{path}/*")


def test_any_tool_schema_is_shown_in_strict_shape():
    before = json.dumps(NESTED)
    shown = strict_schema(NESTED)
    assert shown["required"] == NESTED["required"]
    assert shown["properties"]["limit"] == {"type": "integer", "description": "(기본값 10)"}   # 선택 인자에 null 을 우리가 안 넣음
    assert list(strict_problems(strict_schema(NESTED))) == []
    assert json.dumps(NESTED) == before
    for tool in PACK.tools:
        assert list(strict_problems(strict_schema(tool["parameters"]), tool["name"])) == []


@pytest.mark.parametrize("child", [
    True, {}, {"type": ["string", "integer"]}, {"$ref": "other.json#/x"}, {"$ref": "#"}, {"const": 3}, {"type": "null"},
    {"anyOf": [{"type": "string"}, {"type": "object"}]}, {"type": ["object", "null"], "properties": {"b": {"type": "string"}}},
    {"type": "object", "properties": {"b": {"type": "string"}}, "additionalProperties": True}, {"type": "array"},
])
def test_unusual_schemas_are_shown_and_read(child):
    schema = {"type": "object", "properties": {"a": child}}
    assert list(strict_problems(strict_schema(schema))) == []
    assert original_arguments(schema, {}) == {}
    assert set(original_arguments(schema, {"a": '{"b": "1"}'})) == {"a"}


def test_open_tools_keep_other_argument_names():
    schema = {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"], "additionalProperties": True}
    assert EXTRA in strict_schema(schema)["properties"] and strict_schema(schema)["additionalProperties"] is False
    assert original_arguments(schema, {"id": "1", EXTRA: '{"team": "a"}'}) == {"id": "1", "team": "a"}
    assert original_arguments(schema, {"id": "1", EXTRA: None}) == {"id": "1"}
    clash = {"id": "1", EXTRA: '{"id": "2"}'}
    assert original_arguments(schema, clash)["id"] == "1"
    for closed in (False, None):   # 안 적었거나 닫힌 도구에는 안 보임
        other = {k: v for k, v in {**schema, "additionalProperties": closed}.items() if v is not None}
        assert EXTRA not in strict_schema(other)["properties"]


def test_arguments_return_to_the_original_shape():
    sent = {
        "id": "A-1", "limit": None, "mode": None, "note": None, "owner": {"name": "kim", "team": None},
        "owners": [{"name": "lee", "team": None}], "filter": '{"state": "open", "x": null}', "labels": '{"k": "v"}',
        "tree": {"child": '{"child": {"n": 3}, "n": 2}', "n": None}, "pair": "[1, 2]", "anything": None}
    got = original_arguments(NESTED, sent)
    assert got == {
        "id": "A-1", "note": None, "owner": {"name": "kim"}, "owners": [{"name": "lee"}],   # note 는 원래 null 을 받는 칸
        "filter": {"state": "open", "x": None}, "labels": {"k": "v"}, "tree": {"child": {"child": {"n": 3}, "n": 2}}, "pair": [1, 2],
        "anything": None}
    assert original_arguments(NESTED, got) == got   # 이미 원래 모양이면 그대로
    assert original_arguments(NESTED, {"pair": "plain", "id": None, "zzz": None}) == {"pair": "plain", "id": None, "zzz": None}


def test_nulls_for_unused_arguments_do_not_break_calls_or_approval():
    calls = []
    for name, args in plan():
        unused = {t["name"]: t for t in PACK.tools}.get(name, {"parameters": {}})["parameters"]
        fill = lambda a, s: {**{k: None for k in s.get("properties", {}) if k not in s.get("required", [])}, **a}  # noqa: E731
        if name == CONFIRM:
            target = {t["name"]: t for t in PACK.tools}[args["action"]["tool_name"]]["parameters"]
            args = {"action": {**args["action"], "arguments": fill(args["action"]["arguments"], target)}}
        calls.append(as_text(name, fill(args, unused)))
    normal, _ = run(plan(), False)
    strict, _ = run(calls, True)
    assert (strict["rule_success"], strict["failure_reason"]) == (normal["rule_success"], normal["failure_reason"])
    assert [s["tool_args"] for s in strict["trace"]["spans"]] == [s["tool_args"] for s in normal["trace"]["spans"]]


@pytest.mark.parametrize("asked,written", [(True, False), (False, True), (True, True)])
def test_unused_nulls_are_the_same_write_without_strict(asked, written):
    """strict 를 켜지 않은 외부 에이전트도 같은 규칙 (본실험 H, 12/24)."""
    schemas = {t["name"]: t["parameters"] for t in PACK.tools}
    writes = {t["name"] for t in PACK.tools if t["access"] == "write"}

    def fill(name, args):
        s = schemas[name]
        return {**{k: None for k, v in s["properties"].items() if k not in s.get("required", []) and v.get("type") == "array"}, **args}

    calls, changed = [], 0
    for name, args in plan(ISSUE_CODE):
        if asked and name == CONFIRM:
            action = args["action"]
            args = {"action": {**action, "arguments": fill(action["tool_name"], action["arguments"])}}
        elif written and name in writes:
            args = fill(name, args)
        changed += None in args.get("action", {}).get("arguments", args).values()
        calls.append((name, args))
    assert changed
    normal, _ = run(plan(ISSUE_CODE), False, ISSUE_CODE)
    nulls, _ = run(calls, False, ISSUE_CODE)
    assert all(i["user_confirmed"] for i in nulls["trace"]["write_intents"]) and nulls["trace"]["write_intents"]
    assert nulls["conditions"] == normal["conditions"] and nulls["rule_success"] == normal["rule_success"]
    assert [s["tool_args"] for s in nulls["trace"]["spans"]] == [s["tool_args"] for s in normal["trace"]["spans"]]


def test_results_with_other_tool_shapes_are_not_mixed(tmp_path, capsys):
    out = tmp_path / "rows.jsonl"
    out.write_text('{"strict_tools": true}\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        connect.main(["--local-dev", "--candidate", "c", "--task", CODE, "--out", str(out), "--", "x"])
    assert "모두 켜거나" in capsys.readouterr().err and out.read_text(encoding="utf-8").count("\n") == 1
