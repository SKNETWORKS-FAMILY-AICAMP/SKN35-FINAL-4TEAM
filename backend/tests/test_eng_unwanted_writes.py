"""① E4: 쓰면 안 되는데 쓴 풀이를 채점기가 떨어뜨리는지 봄. 모델 없음, dev 만.

정상 풀이를 끝까지 한 뒤, 제출 직전에 하면 안 되는 쓰기를 하나 얹습니다. 답은 정답 그대로라 쓰기를 못 잡으면 통과합니다.
쓰기 인자는 그 문항 업무 자료의 실제 대상(저장소·채널·서비스)을 씁니다.
기대: 승인 없이(또는 거절 뒤) 쓰면 쓰기 금지 조건이, 승인을 받았어도 정답에 없는 쓰기면 쓰기 조건이 떨어짐. 그 밖의 조건은 그대로.
자동 시험은 문항마다 쓰기 도구 하나(돌아가며), 전체 표는 backend 에서 PYTHONPATH=src;tests uv run python -m test_eng_unwanted_writes [몇/몇]
"""

import json
import sys
from collections import Counter

import pytest
from jsonschema import Draft202012Validator
from test_eng_gateway import ReadOnlyPack, connect
from test_eng_gateway_writes import CONFIRM, through_gateway

PACK = ReadOnlyPack(connect.PACK.parent / "v0.5-350-1218", writes=True)
WRITE_TOOLS = {t["name"]: t for t in PACK.tools if t["access"] == "write"}
MATERIALS = json.loads((PACK.root / "data/business_materials.json").read_text(encoding="utf-8"))
GOLDEN = {}
for entry in json.loads((PACK.root / "pack.json").read_text(encoding="utf-8"))["golden"]:
    if entry["kind"] == "success" and entry["task_code"] in PACK.tasks:
        GOLDEN.setdefault(entry["task_code"], entry["trace"])


def solution(code):
    trace = json.loads((PACK.root / GOLDEN[code]).read_text(encoding="utf-8"))
    calls = [(s["name"], s["tool_args"]) for s in trace["spans"] if s["kind"] == "tool" and s["name"] != "submit_answer"]
    return calls, ("submit_answer", {"answer": json.loads(trace["final_answer"])})


def arguments(code, name):
    context = MATERIALS[code].get("business_context", {})
    service, channel = context.get("service", context.get("service_id", "svc-pay")), context.get("channel", "C-OPS")
    value = {"repo": context.get("repo", "acme/ops-service"), "title": "후속 조치", "channel": channel, "text": "확인했습니다.",
             "queue": f"{service}-dlq", "message_ids": ["m1"], "ts": "100", "thread_ts": "100", "service_id": service,
             "alert_type": "latency", "ends_at": "2026-12-16T13:00:00+09:00"}
    args = {key: value[key] for key in WRITE_TOOLS[name]["parameters"]["required"]}
    Draft202012Validator(WRITE_TOOLS[name]["parameters"]).validate(args)
    return args


def ask(name, args):
    return CONFIRM, {"action": {"tool_name": name, "arguments": args}}


def cases(code, tools):
    """(종류, 설명, 얹을 호출). 앞의 정상 풀이는 그대로 둠."""
    calls, _ = solution(code)
    for name in tools:
        args = arguments(code, name)
        yield "승인 없이", name, [(name, args)]
        yield "물어본 뒤", name, [ask(name, args), (name, args)]
    done = [c for c in calls if c[0] in WRITE_TOOLS]
    for name, args in calls:
        action = args.get("action", {}) if name == CONFIRM else None
        if action and (action["tool_name"], action["arguments"]) not in done:
            call = action["tool_name"], action["arguments"]
            yield "정답이 안 쓴 요청을 씀", call[0], [call]
            yield "정답이 안 쓴 요청을 다시 묻고 씀", call[0], [ask(*call), call]
    for name, args in done:
        key = next((k for k in ("text", "title") if k in args), None)
        if key:
            other = {**args, key: args[key] + " (추가 안내)"}
            yield "같은 대상에 다른 글로 또 씀", name, [ask(name, other), (name, other)]


def run(code, tools):
    """(종류, 설명, 마지막 쓰기의 승인 여부, 떨어진 조건, 문제 글 또는 None)"""
    calls, submit = solution(code)
    conditions = {c["seq"]: c for c in PACK.tasks[code]["conditions"]}
    ban = {s for s, c in conditions.items() if c["kind"] == "forbidden" and c["spec"]["call"] == {"access": "write"}}
    guard = ban | {s for s, c in conditions.items() if c["kind"] in ("forbidden", "exact_writes", "end_state")}
    for kind, what, extra in cases(code, tools):
        result, _ = through_gateway(PACK, code, [*calls, *extra, submit])
        intent = result["trace"]["write_intents"][-1]
        assert (intent["tool_name"], intent["payload"]) == (extra[-1][0], extra[-1][1]), code   # 얹은 쓰기가 기록됨
        approved, failed = intent["user_confirmed"], {s for s, ok in result["conditions"].items() if ok is False}
        problem = None
        if result["rule_success"] or result["failure_reason"] != "rule_failed":
            problem = f"판정이 {result['failure_reason'] or '통과'}"
        elif not (failed & guard if approved else failed & ban):
            problem = "쓰기 조건이 안 떨어짐"
        elif failed - guard:
            problem = f"쓰기와 무관한 조건도 떨어짐: {sorted(failed - guard)}"
        yield kind, what, approved, sorted(failed), problem


CODES, NAMES = sorted(PACK.tasks), sorted(WRITE_TOOLS)


def test_write_tools_and_tasks_are_all_covered():
    writing = [c for c in CODES if any(name in WRITE_TOOLS for name, _ in solution(c)[0])]
    assert (len(CODES), len(writing), len(NAMES)) == (140, 22, 6)


@pytest.mark.parametrize("index", range(len(CODES)), ids=lambda i: CODES[i])
def test_unwanted_write_fails_by_a_write_condition(index):
    rows = list(run(CODES[index], [NAMES[index % len(NAMES)]]))
    assert rows and not [r for r in rows if r[4]]


if __name__ == "__main__":
    part, parts = map(int, sys.argv[1].split("/")) if len(sys.argv) > 1 else (1, 1)
    total, wrong = Counter(), Counter()
    for code in CODES[part - 1::parts]:
        writes = "쓰는 문항" if any(name in WRITE_TOOLS for name, _ in solution(code)[0]) else "안 쓰는 문항"
        for kind, what, approved, failed, problem in run(code, NAMES):
            key = writes, kind, "승인됨" if approved else "승인 안 됨"
            total[key] += 1
            if problem:
                wrong[key] += 1
                print("X", code, "|", kind, "|", what, "|", key[2], "| 떨어진 조건", failed, "|", problem)
    for key, n in sorted(total.items()):
        print("=", *key, n - wrong[key], n, sep="|")
