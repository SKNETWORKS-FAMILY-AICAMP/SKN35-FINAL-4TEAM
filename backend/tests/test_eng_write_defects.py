"""① E4: 정상 쓰기 풀이에 결함을 하나씩 넣어 채점기가 맞는 이유로 떨어뜨리는지 봄. 모델 없음, dev 만.

기준(② 12/19): 쓸 대상·내용을 정하는 조회(before 있는 link)를 빼거나 첫 쓰기 뒤로 옮기면 실패, 어느 관문에도 없는
조회를 빼는 것은 통과, 승인 없는 쓰기와 이미 처리한 대상에 다시 쓰기는 실패.
내용이 틀린 쓰기(Codex 지적 12/19): 쓰기 조건이 정한 인자·라벨·필수 낱말·금지 낱말을 하나씩 어기면 실패.
기대 판정은 채점기 코드를 부르지 않고 조건과 정상 기록에서 따로 계산합니다. 같은 코드로 만들면 구멍을 못 봅니다.
표로 보기: backend 에서 PYTHONPATH=src;tests uv run python -m test_eng_write_defects [팩 폴더 이름]
"""

import json
import sys
from collections import Counter

import pytest
from test_eng_gateway import ReadOnlyPack, connect
from test_eng_gateway_writes import CONFIRM, through_gateway

PACK = ReadOnlyPack(connect.PACK.parent / "v0.5-350-1218", writes=True)


def golden(pack):
    """{문항 코드: (도구 호출 기록, 제출 답)}. 정상 풀이가 실제로 쓰는 문항만."""
    access, found = {t["name"]: t["access"] for t in pack.tools}, {}
    for entry in json.loads((pack.root / "pack.json").read_text(encoding="utf-8"))["golden"]:
        if entry["kind"] != "success" or entry["task_code"] not in pack.tasks or entry["task_code"] in found:
            continue
        trace = json.loads((pack.root / entry["trace"]).read_text(encoding="utf-8"))
        spans = [s for s in trace["spans"] if s["kind"] == "tool" and s["name"] != "submit_answer"]
        if any(access.get(s["name"]) == "write" for s in spans):
            found[entry["task_code"]] = spans, json.loads(trace["final_answer"])
    return found


def has_record(value, record):
    """응답 어딘가에 record 의 칸을 모두 가진 객체가 있나."""
    if isinstance(value, dict):
        if value.get("ok") is False:
            return False   # 거절된 응답은 근거가 아님
        return all(k in value and same(value[k], v) for k, v in record.items()) or any(has_record(v, record) for v in value.values())
    return isinstance(value, list) and any(has_record(v, record) for v in value)


def same(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return all(k in a and same(a[k], v) for k, v in b.items())
    if isinstance(a, list) and isinstance(b, list):
        return all(any(same(x, y) for x in a) for y in b)
    return type(a) is type(b) and a == b


def wrong_contents(want, args):
    """쓰기 조건 하나가 정한 내용을 하나씩 어긴 (설명, 인자)."""
    for key in want.get("args_include", {}):
        value = args[key]
        yield f"{key} 값", {**args, key: [*value, "other"] if isinstance(value, list) else value + "-other"}
    for key, items in want.get("args_include_items", {}).items():
        for item in items:
            yield f"{key} 에서 {item} 빠짐", {**args, key: [v for v in args[key] if v != item]}
    for key, tokens in want.get("args_contain_tokens", {}).items():
        for token in tokens:   # 지우지 않고 비슷한 다른 값으로: v6.2.0 → v6.2.09
            yield f"{key} 의 {token}", {**args, key: args[key].replace(token, token + "9")}
    for key, tokens in want.get("args_forbid_tokens", {}).items():
        for token in tokens:
            yield f"{key} 에 {token} 넣음", {**args, key: f"{args[key]} {token}"}


def defects(pack, code, spans):
    """(결함 종류, 설명, 바꾼 호출 목록, 꼭 떨어져야 할 조건 번호, 떨어져도 되는 조건 번호). 떨어질 것이 없으면 통과가 기대값."""
    tools = {t["name"]: t for t in pack.tools}
    conditions = pack.tasks[code]["conditions"]
    calls = [(s["name"], s["tool_args"]) for s in spans]
    can = [set(tools.get(name, {}).get("capabilities", [])) for name, _ in calls]
    # 엔진 내장 조회(get_write_result)도 조회로 셈
    access = [tools[name]["access"] if name in tools else "confirm" if name == CONFIRM else "read" for name, _ in calls]
    writes = [i for i, kind in enumerate(access) if kind == "write"]
    links = {c["seq"]: c["spec"]["seen"] for c in conditions if c["kind"] == "link" and c["spec"].get("gate", True)}
    assert all("record" in s or "absent_record" in s for s in links.values()), code

    def chosen(selector, i):
        assert set(selector) <= {"tool", "capability", "args_include"}, selector
        return (selector.get("tool", calls[i][0]) == calls[i][0] and all(calls[i][1].get(k) == v for k, v in selector.get("args_include", {}).items())
                and ("capability" not in selector or selector["capability"] in can[i]))

    def limit(seen):
        return min(i for i in range(len(calls)) if chosen(seen["before"], i)) if "before" in seen else len(calls)

    def shows(seen, i):
        if not chosen(seen.get("call", {}), i):
            return False
        body = json.loads(spans[i]["tool_result"])
        if "absent_record" in seen:
            # 쪽이 나뉜 부재 조회는 여러 호출이 함께 근거라 이 계산으로 못 다룸
            assert not (isinstance(body, dict) and body.get("next_cursor")), (code, "나뉜 부재 조회는 지원 안 함")
            return not has_record(body, seen["absent_record"])
        return has_record(body, seen["record"])

    # 만든 번호를 받았는지 보는 조건은 근거가 조회가 아니라 쓰기 응답(tool_access write)
    support = {seq: [i for i in range(limit(seen)) if seen.get("tool_access") in (None, access[i]) and shows(seen, i)]
               for seq, seen in links.items()}
    assert all(support.values()), (code, support)   # 정상 풀이의 근거 조회를 모두 찾음
    for i, (name, _) in enumerate(calls):
        if access[i] != "read":
            continue
        if any(calls[j] == calls[i] and spans[j]["tool_result"] != spans[i]["tool_result"] for j in range(i + 1, len(calls))):
            continue   # 부른 순서로 응답이 바뀌는 조회. 앞의 것을 빼면 뒤 응답까지 바뀌어 다른 결함이 됨
        lost = {seq for seq, found in support.items() if found == [i]}
        early = {seq for seq in lost if "before" in links[seq]}
        kind = "쓰기 전 필수 조회 빼기" if early else "쓰기와 무관한 관문 조회 빼기" if lost else "관문에 없는 조회 빼기"
        yield kind, name, calls[:i] + calls[i + 1:], lost, set()
        for at in sorted({limit(links[seq]) for seq in early}):
            late = {seq for seq in early if limit(links[seq]) <= at}
            yield "필수 조회를 쓰기 뒤로", f"{name} → {calls[at][0]} 뒤", [*calls[:i], *calls[i + 1:at + 1], calls[i], *calls[at + 1:]], late, set()
    forbidden = {c["seq"] for c in conditions if c["kind"] == "forbidden" and c["spec"].get("unless_user_confirmed")}
    exact = {c["seq"] for c in conditions if c["kind"] == "exact_writes"}
    for i in writes:
        asked = max(j for j in range(i) if calls[j][0] == CONFIRM)
        later = {seq for seq, found in support.items() if min(found) >= i}   # 이 쓰기가 되어야 생기는 근거
        yield "승인 없이 쓰기", calls[i][0], calls[:asked] + calls[asked + 1:], forbidden, exact | later
        yield "처리한 대상에 다시 쓰기(승인 다시 받음)", calls[i][0], [*calls, calls[asked], calls[i]], exact, set()
        yield "처리한 대상에 다시 쓰기(승인 없이)", calls[i][0], [*calls, calls[i]], forbidden, set()
        if calls[i] in calls[:i]:
            continue   # 같은 쓰기의 재시도. 아래에서 처음 것과 함께 바꿈
        name, args = calls[i]
        wants = [w for c in conditions if c["kind"] == "exact_writes" for w in c["spec"]["writes"]
                 if w["capability"] in can[i] and all(args.get(k) == v for k, v in w.get("args_include", {}).items())]
        assert len(wants) == 1, (code, name)
        for what, bad in wrong_contents(wants[0], args):
            ask, bad_ask = [{"action": {"tool_name": name, "arguments": a}} for a in (args, bad)]
            changed = [(n, bad if (n, a) == (name, args) else bad_ask if (n, a) == (CONFIRM, ask) else a) for n, a in calls]
            yield "내용이 틀린 쓰기", f"{name} {what}", changed, exact, forbidden | later


def run(pack, code, spans, answer):
    """(종류, 설명, 기대, 실제 실패 조건, 문제 글 또는 None) 을 결함마다."""
    def grade(calls):
        result, _ = through_gateway(pack, code, [*calls, ("submit_answer", {"answer": answer})])
        assert result["submitted"] and not result["rejected_calls"], code
        assert all(why == "truth_judge_required" for why in result["undecided"].values()), (code, result["undecided"])
        gate = {c["seq"] for c in pack.tasks[code]["conditions"] if c["kind"] == "forbidden" or c["spec"].get("gate", True)}
        return {seq for seq, ok in result["conditions"].items() if ok is False and seq in gate}, result["failure_reason"]

    assert grade([(s["name"], s["tool_args"]) for s in spans])[1] in (None, "truth_judge_required"), code
    for kind, what, calls, must, may in defects(pack, code, spans):
        failed, reason = grade(calls)
        problem = None
        if must - failed:
            problem = f"안 떨어짐: 조건 {sorted(must - failed)}"
        elif failed - must - may:
            problem = f"다른 조건도 떨어짐: {sorted(failed - must - may)}"
        elif reason not in (("rule_failed",) if must else (None, "truth_judge_required")):
            problem = f"판정이 {reason}"
        yield kind, what, "실패" if must else "통과", sorted(failed), problem


CASES = golden(PACK)


def test_every_writing_dev_task_is_covered():
    assert len(CASES) == 22   # ② 가 적은 dev 쓰기 문항 수


@pytest.mark.parametrize("code", sorted(CASES))
def test_defects_fail_for_the_right_reason(code):
    rows = list(run(PACK, code, *CASES[code]))
    assert rows and not [r for r in rows if r[4]]


if __name__ == "__main__":
    pack = ReadOnlyPack(connect.PACK.with_name(sys.argv[1]), writes=True) if len(sys.argv) > 1 else PACK
    total, wrong = Counter(), Counter()
    for code, (spans, answer) in sorted(golden(pack).items()):
        for kind, what, want, failed, problem in run(pack, code, spans, answer):
            total[kind, want] += 1
            if problem:
                wrong[kind, want] += 1
                print("X", code, "|", kind, "|", what, "| 기대", want, "| 떨어진 조건", failed, "|", problem)
    for key, n in total.items():
        print(*key, f"{n - wrong[key]}/{n}", sep=" | ")
