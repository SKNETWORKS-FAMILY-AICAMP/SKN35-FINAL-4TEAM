"""① 올라온 에이전트를 우리 엔진·연습 도구·규칙 채점으로 그대로 돌리는 dev 실행기 (12/14, 계약 변경 없음).

에이전트는 흐름 파일 하나(scripts/eng_agent_flows/<이름>.py)로 적습니다. 에이전트 지시문은 고치지 않고 불러만 씁니다.
  ROLES = {역할: {"instructions": 글, "tools": True|False, "runtime": {덮어쓸 실행 설정}, "hand_over_tools": True|False}}
    hand_over_tools: ask 가 돌려주는 글 뒤에 그 역할이 실제로 받은 도구 응답을 붙임 (기본 False, 최종 역할에는 쓰지 않음)
  def flow(prompt, ask) -> 최종 답 글        # ask(역할, 입력 글, by=부른 역할) -> 그 역할이 끝에 낸 글
- 역할 한 번 = run_agent 한 번. 모델·연습 서버(상태 포함)·단계 한도·제한 시간은 모든 역할이 나눠 씀.
  단계 = 모델 호출 + 도구 호출 (기준형과 같은 30). 시간이 모자라 다음 역할을 못 부르면 timeout_wall_clock.
- 도구 없는 역할: 모델에 도구를 보이지 않고(최종 역할이면 submit_answer 만), 실행 경계에서도 막음.
- 글 종료 등 제출 누락은 JSONL에 submission_missing으로 표시하고 원본 엔진 trace를 보존.
- 최종 답은 흐름의 최종 역할이 submit_answer 로 냄(기준형 A 와 같은 경로, 그 역할 runtime 에 answer_tool).
- 역할들의 기록은 trace 하나로 합침. span attributes: agent.role·agent.call(모든 span),
  호출 첫 span 에 agent.parent("역할#호출", by 를 준 호출만)·agent.input(16 KiB 까지)·agent.input_sha.
- 채점은 규칙만 (판정기 없음). 판정기가 필요한 조건(requires_truth_judge)은 통과로 세지 않고 judge_pending.
- shortcut: 승인(P-05)·쓰기 상태는 역할 호출마다 새로 시작함(엔진, R2). 그래서 도구 역할은 하나만 받고,
  그 역할을 다시 부를 때 앞에 확인·쓰기 기록이 있으면 시행을 거절(FlowRejected). 엔진이 상태를 나누면 풂.
- shortcut: 연습 서버는 Docker 이미지가 아니라 팩 폴더의 server.py 를 바로 부름 (같은 코드, dev 점검용).

실행 (backend 폴더에서, 실제 모델은 .env 의 OPENAI_API_KEY):
  uv run python ../scripts/eng_agent_runner.py --flow base --tasks SCHEDULED_JOB_MISSING_RUN-001 --reps 2 --out <jsonl>
  --tasks 생략 = dev 전체. held 문항은 거절. 결과 한 줄 = 시행 하나 (trace 포함).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib
import importlib.util
import json
import sys
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "scripts"))

import run_pilot_1205 as pilot  # noqa: E402

from slotagent.common import checks, contracts  # noqa: E402
from slotagent.common.llm import Price  # noqa: E402
from slotagent.engine.loop import Dependencies, run_agent  # noqa: E402
from slotagent.engine.write_proxy import CONFIRM, SUBMIT, ToolExecutionError  # noqa: E402
from slotagent.grading.eng_context import from_snapshot  # noqa: E402
from slotagent.grading.eng_json_evidence import attempted  # noqa: E402
from slotagent.grading.eng_rules import RulePolicyRequired, _calls, check, submitted_seq  # noqa: E402
from slotagent.grading.eng_suspects import wrong_approval  # noqa: E402

PACK = pilot.PACK
FLOWS = ROOT / "scripts/eng_agent_flows"
PREREG = json.loads((ROOT / "contracts/examples/experiment.json").read_text(encoding="utf-8"))["prereg"]
INPUT_BYTES = 16 * 1024
MIN_ROLE_SECONDS = 10   # 이보다 적게 남으면 다음 역할을 부르지 않음
DEV_PRICES = {
    # backend/db/seeds/0005_openai_price_gpt54mini.sql, 표준 단가(캐시 할인 미반영).
    ("openai", "gpt-5.4-mini"): Price(Decimal("1.007925"), Decimal("6.04755")),
    ("openai", "gpt-6.2-sol"): Price(Decimal("2.6878"), Decimal("13.439")),   # 0012_openai_price_gpt62sol.sql
}


def base_snapshot() -> dict:
    """기준형 A 와 같은 스냅숏 (도구 50개·모델·실행 설정·팩 지시문)."""
    spec = pilot.agent_spec()
    return pilot.snapshot(spec, pilot.components(spec)["A"])


def load_flow(name: str):
    return importlib.import_module(f"eng_agent_flows.{name}")


def practice_tools(task_code: str):
    """문항에 묶인 연습 서버. 역할들이 같은 상태(조회 횟수)를 나눠 씀."""
    spec = importlib.util.spec_from_file_location("eng_practice_server", PACK / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    data = server.PackData(task_code, PACK)

    def call_tool(name, args, timeout):
        result = server.call_result(data, name, args)
        text = result.content[0].text
        if result.is_error:
            raise ToolExecutionError(text)
        return text

    return call_tool


class _Stop(Exception):
    pass


class FlowRejected(Exception):
    """실행기가 지금 평가할 수 없는 흐름 (도구 역할 둘 이상, 확인·쓰기 뒤 도구 역할 재호출). 시행으로 세지 않음."""


def merge(parts: list[dict], final: str | None, last: dict | None) -> dict:
    """역할 호출별 trace 를 하나로. seq·승인 span 번호를 밀고, 멈춘 역할이 있으면 그 결과를 따름.
    parts 하나 = {role, call, parent, input, trace}."""
    spans, intents = [], []
    for part in parts:
        trace, shift = part["trace"], len(spans)
        for i, s in enumerate(trace["spans"]):
            s = copy.deepcopy(s)
            s["seq"] += shift
            attrs = s.setdefault("attributes", {})
            if "confirmation_span_seq" in attrs:
                attrs["confirmation_span_seq"] += shift
            attrs["agent.role"], attrs["agent.call"] = part["role"], part["call"]
            if i == 0:
                if part["parent"]:
                    attrs["agent.parent"] = part["parent"]
                raw = part["input"].encode("utf-8")
                attrs["agent.input"] = raw[:INPUT_BYTES].decode("utf-8", "ignore")
                attrs["agent.input_sha"] = hashlib.sha256(raw).hexdigest()
            spans.append(s)
        intents += [{**i, "span_seq": i["span_seq"] + shift} for i in trace["write_intents"]]
    usage = {k: sum(p["trace"]["usage"][k] for p in parts) for k in parts[0]["trace"]["usage"]} if parts else {}
    merged = {"schema_version": 1, "spans": spans, "write_intents": intents, "usage": usage,
              "final_answer": None if last else final, "run_outcome": last["run_outcome"] if last else "completed"}
    if last and "outcome_reason" in last:
        merged["outcome_reason"] = last["outcome_reason"]
    return contracts.validate("trace", merged)


def tool_records(spans: list[dict]) -> str:
    """역할이 실제로 받은 도구 응답. 모델이 쓴 보고는 근거를 빠뜨릴 수 있어 trace 에서 만듦. 부른 순서대로 호출마다 한 줄이고,
    attempt 는 같은 도구·인자로 몇 번째인지. 묶어서 적으면 횟수나 순서를 잃어 다음 역할이 재시도를 더 시킵니다(12/20 실제 실행)."""
    seen, lines = Counter(), []
    for s in (s for s in spans if s["kind"] == "tool"):
        call = json.dumps([s["name"], s.get("tool_args")], ensure_ascii=False, sort_keys=True)
        seen[call] += 1
        lines.append(json.dumps({"tool": s["name"], "args": s.get("tool_args"), "attempt": seen[call],
                                 "result": s.get("tool_result")}, ensure_ascii=False))
    return "도구 기록 (실행기가 남긴 원문, 부른 순서, attempt = 같은 도구·인자로 몇 번째 호출인지):\n" + ("\n".join(lines) or "없음")


def tool_menu(tools: list[dict], names: frozenset[str]) -> str:
    """도구를 직접 안 쓰는 역할에 주는 조회 도구 목록. 없으면 있지도 않은 자료를 찾으라고 합니다(12/20)."""
    return "조회 역할이 쓸 수 있는 도구 (조회만 적음, 확인·쓰기 도구는 뺀 목록):\n" + "\n".join(
        json.dumps({"name": t["name"], "description": t["description"]}, ensure_ascii=False)   # 설명의 줄바꿈이 새 항목·지시처럼 보이지 않게
        for t in tools if t["name"] in names)


def _stopped(reason: str) -> dict:
    return {"run_outcome": checks.run_outcome_for(reason, PREREG), "outcome_reason": reason}


def run_trial(flow, task: dict, seed: int, model, base: dict, *, call_tool=None,
              clock=time.monotonic, price: Price | None = None, read_only: bool = False) -> tuple[dict, float]:
    """(합친 trace, 경과 초 = 문항 전달부터 최종 제출·중단까지). 평가할 수 없는 흐름이면 FlowRejected."""
    if not read_only and sum(bool(r.get("tools", True)) for r in flow.ROLES.values()) > 1 and base["write_tools"]:
        raise FlowRejected("도구(쓰기 포함) 역할이 둘 이상: 승인 상태를 역할끼리 나누지 못함 (엔진 R2)")
    call_tool = call_tool or practice_tools(task["code"])
    limit, parts = base["runtime"], []
    stateful = {CONFIRM, *base["write_tools"], *(t["name"] for t in base["tools"] if t["access"] == "write")}
    read_tools = frozenset(t["name"] for t in base["tools"] if t["access"] == "read" and t["name"] not in stateful)
    price = price or Price()

    def ask(role: str, text: str, by: str | None = None) -> str:
        spec, tools = flow.ROLES[role], flow.ROLES[role].get("tools", True)
        if tools and not read_only and any(
            s["kind"] == "tool" and s["name"] in stateful and s.get("error") != "agent_invalid_tool_call"
            for p in parts for s in p["trace"]["spans"]
        ):
            raise FlowRejected(f"{role} 호출 전에 확인·쓰기 기록이 있음: 새 호출의 승인 순번이 0 부터라 채점과 어긋남")
        left = limit["max_steps"] - sum(len(p["trace"]["spans"]) for p in parts)
        seconds = int(limit["timeout_sec"] - (clock() - started))
        if seconds < MIN_ROLE_SECONDS:
            raise _Stop(_stopped("timeout_wall_clock"))
        if left < 1:
            raise _Stop(_stopped("agent_max_steps"))
        if spec.get("see_tools"):
            text = f"{text}\n\n{tool_menu(base['tools'], read_tools)}"
        snap = copy.deepcopy(base)
        snap["instructions"] = spec["instructions"]
        snap["runtime"] = {**snap["runtime"], "answer_tool": False, "require_tool_call": False,
                           **spec.get("runtime", {}), "max_steps": left, "timeout_sec": seconds}
        allowed = None
        if not tools or read_only:
            allowed = read_tools if tools else frozenset()
            if snap["runtime"]["answer_tool"]:
                allowed = allowed | {SUBMIT}
            if not allowed:
                snap["runtime"]["require_tool_call"] = False
        deps = Dependencies(model, call_tool, price=price, allowed_tools=allowed)
        trace = run_agent(snap, text, seed, deps, prereg=PREREG, confirmation=task.get("confirmation"),
                          write_scenario=task.get("write_scenario") if tools else None).trace
        parent = next((f"{p['role']}#{p['call']}" for p in reversed(parts) if p["role"] == by), None)
        call = 1 + sum(p["role"] == role for p in parts)
        accepted = None
        if snap["runtime"]["answer_tool"] and trace["final_answer"] and submitted_seq(trace, trace["final_answer"]):
            accepted = clock()
        parts.append({"role": role, "call": call, "parent": parent, "input": text, "trace": trace,
                      "accepted": accepted})
        if trace["run_outcome"] != "completed":
            raise _Stop(trace)
        said = trace["final_answer"] or ""
        return f"{said}\n\n{tool_records(trace['spans'])}" if spec.get("hand_over_tools") else said

    started = clock()
    try:
        final, last = flow.flow(task["prompt"], ask), None
    except _Stop as stop:
        final, last = None, stop.args[0]
    accepted = parts[-1]["accepted"] if final and parts and parts[-1]["trace"]["final_answer"] == final else None
    ended = accepted if accepted is not None else clock()
    return merge(parts, final, last), ended - started


def stuck_seq(spans: list[dict], submitted: bool) -> int | None:
    """마지막으로 새 응답을 얻은 도구 호출의 다음 도구 호출 = 필요한 자료를 못 찾고 헤매기 시작한 곳.

    거절된 호출과, 같은 호출로 같은 응답을 또 받은 것은 새 응답으로 세지 않음.
    답을 냈고 성공한 조회가 하나라도 있으면 None: 거절이 실패 원인인지 trace 만으로 알 수 없어 답 위치를 그대로 씀.
    """
    tools = [s for s in spans if s["kind"] == "tool" and s["name"] != SUBMIT]
    seen, last_ok = set(), 0
    for s in tools:
        key = json.dumps([s["name"], s.get("tool_args"), s.get("tool_result")], sort_keys=True, ensure_ascii=False)
        if not s.get("error") and key not in seen:
            seen.add(key)
            last_ok = s["seq"]
    if submitted and last_ok:
        return None
    return next((s["seq"] for s in tools if s["seq"] > last_ok), None)


def surplus_write(spec: dict, trace: dict, context: dict) -> list[int]:
    """정한 횟수를 처음 넘긴 쓰기. 쓰기를 앞에서부터 하나씩 늘려 가며 봅니다."""
    intents = sorted(trace["write_intents"], key=lambda w: w["span_seq"])
    for n, intent in enumerate(intents, 1):
        _, evidence = check("exact_writes", spec, {**trace, "write_intents": intents[:n]}, **context)
        for (tried, applied), want in zip(evidence["found"][0]["counts"], spec["writes"], strict=True):
            most = want["attempts"].get("max") if isinstance(want["attempts"], dict) else want["attempts"]
            if applied > want["applied"] or (most is not None and tried > most):
                return [intent["span_seq"]]
    return []


def link_boundary(spec: dict, trace: dict, context: dict) -> list[int]:
    """근거 조회가 먼저여야 하는 호출(대개 쓰기). 채점과 같은 경계: v2 는 마지막 정상 호출, v3 는 오류도 센 첫 호출(실행 전 거절은 뺌)."""
    tools = attempted([s for s in trace["spans"] if s["kind"] == "tool"])   # v2 는 어차피 오류 호출을 뺌
    marks, _ = _calls(tools, spec["seen"]["before"], {w["span_seq"] for w in trace["write_intents"]},
                      context["tool_access"], context["tool_access_complete"], context["confirmation"])
    if spec["schema_version"] == 2:
        return [max(s["seq"] for s in normal)] if (normal := [s for s in marks if "error" not in s]) else []
    return [min(s["seq"] for s in marks)] if marks else []


WITHOUT_BEFORE = "필요한 자료를 확인하기 전에 실행했습니다."
WITHOUT_ANSWER = "필요한 자료를 확인하지 못한 채 답했습니다."
REASONS = {"forbidden": "승인받지 않았거나 하면 안 되는 호출입니다.", "exact_writes": "요청과 다르거나 정한 횟수를 넘긴 쓰기입니다.",
           "calls": "정한 횟수나 페이지 순서를 어긴 조회입니다.", "order": "정한 순서와 다른 호출입니다.",
           "info": "답이 채점 조건과 다릅니다.", "end_state": "최종 상태가 채점 조건과 다릅니다."}
CERTAIN = {"forbidden", "exact_writes", "calls"}   # 기록만으로 규칙 위반이 확인되는 조건. 나머지는 추정


def missed_lookup(spec: dict, trace: dict, context: dict, useful: set[int],
                  answer: list[int]) -> list[tuple[int, str]]:
    """필요한 자료를 못 얻었을 때 의심할 (기록 번호, 이유). 첫째 = 그 자료를 찾으려던 조회 중 얻은 게 없는 첫 조회,
    없으면 자료 없이 한 행동(쓰기·답).

    잘못으로 보지 않는 조회: 통과한 다른 link 의 근거(useful), 처음 받은 다음 쪽이 남은 응답, 찾던 대상의 옛 상태,
    뒤에 다시 시도해 응답을 받은 오류.
    """
    seen = spec["seen"]
    limit = link_boundary(spec, trace, context) if "before" in seen else []
    without = [(seq, WITHOUT_BEFORE if limit else WITHOUT_ANSWER) for seq in (limit if "before" in seen else answer)]
    if not without or "call" not in seen or seen.get("tool_access") == "write":
        return without
    # 인자가 틀려 실행 전에 거절된 호출도 찾으려던 시도로 봄
    tools = [{k: v for k, v in s.items() if k != "error"} for s in trace["spans"] if s["kind"] == "tool"
             and s["seq"] < without[0][0]]
    selector = {k: v for k, v in seen["call"].items() if k != "args_include"}
    tried, _ = _calls(tools, selector, {w["span_seq"] for w in trace["write_intents"]},
                      context["tool_access"], context["tool_access_complete"], context["confirmation"])
    errors, pages = {s["seq"] for s in trace["spans"] if s.get("error")}, set()
    partial, empty, failed = [], [], []
    for span in tried:
        try:
            body = json.loads(span.get("tool_result") or "")
        except ValueError:
            body = None
        page = body.get("next_cursor") if isinstance(body, dict) else None
        page = None if page is None else json.dumps(page)
        if page is not None and page not in pages:
            pages.add(page)
        elif span["seq"] in errors or (isinstance(body, dict) and body.get("ok") is False):
            failed.append((span["seq"], "필요한 자료를 찾으려던 조회가 오류로 끝났습니다."))
        elif span["seq"] in useful:
            partial.append((span["seq"], "조회했지만 필요한 자료 일부가 빠져 있습니다."))
        elif not older_state(body, seen.get("record", {})):
            empty.append((span["seq"], "필요한 자료를 찾으려던 조회인데 응답에 그 자료가 없습니다."))
    # 일부만 받아 온 조회는 쓰기 앞이면 지목하지 않음: 그 조회보다 자료 없이 쓴 것이 잘못
    return [*empty, *failed, *([] if limit else partial), *without]


def older_state(value, record: dict) -> bool:
    """응답에 찾던 기록과 칸이 절반 넘게 같은 객체가 있나 = 대상은 맞게 찾았고 값만 옛것."""
    if isinstance(value, dict):
        return sum(k in value and value[k] == v for k, v in record.items()) * 2 > len(record) or any(
            older_state(v, record) for v in value.values())
    return isinstance(value, list) and any(older_state(v, record) for v in value)


def grade(task: dict, trace: dict, base: dict, flow) -> dict:
    """규칙 조건만. 판정 불가는 None 과 사유. 성공 = 완료 + (answer_tool 이면) 실제 제출 + 관문 조건 전부 True.

    판정기 몫 관문(requires_truth_judge)은 규칙이 False 면 실패, 아니면 None·"truth_judge_required" 로 보류.
    first_failure_span 은 떨어진 조건이 가리키는 기록 중 가장 앞입니다. 답 조건이면 답을 낸 자리이고, 실패 원인이 시작된 곳이 아닐 수 있습니다.
    suspects 는 먼저 확인해 볼 곳 최대 3개({span, reason, certain}). 첫째 = first_failure_span. 진단용이라 판정에 안 씀.
    judge_pending은 진위 판정만 남은 경우, rule_undecidable은 다른 규칙 관문이 보류된 경우입니다.
    """
    context = from_snapshot(base, task.get("confirmation"))
    values, undecided, first, more, missed, useful = {}, {}, [], [], [], set()
    grading_trace = {**trace, "spans": [s for s in trace["spans"]
                                       if not (s["kind"] == "tool" and s["name"] == SUBMIT)]}
    answer_tool = any(r.get("runtime", {}).get("answer_tool") for r in flow.ROLES.values())
    submitted = bool(trace["final_answer"]) and (
        not answer_tool or bool(submitted_seq(grading_trace, trace["final_answer"]))
    )
    submission_missing = answer_tool and not submitted and (
        trace["run_outcome"] == "completed" or trace.get("outcome_reason") in {"agent_max_steps", "agent_output_truncated"}
    )
    if submission_missing:
        grading_trace["final_answer"] = None
    gates = [c["seq"] for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"])]
    for c in task["conditions"]:
        seq, kind = c["seq"], c["kind"]
        try:
            values[seq], evidence = check(kind, c["spec"], grading_trace, **context)
        except RulePolicyRequired as exc:
            values[seq], undecided[seq] = None, exc.code
            continue
        if values[seq] is True and checks.requires_truth_judge([c]):
            values[seq], undecided[seq] = None, "truth_judge_required"
        if values[seq] is False and (seq in gates or kind == "forbidden"):
            spans = evidence["span_seqs"]
            if kind == "exact_writes":
                # 전체 쓰기 기록 중 조건에 맞지 않는 실행만 실패 위치로 사용합니다.
                spans = evidence["found"][0]["extra"] + surplus_write(c["spec"], grading_trace, context)
            elif kind == "link":
                missed.append(c["spec"])   # 다른 link 의 근거를 다 본 뒤 정함
                spans = []
            elif kind == "calls":
                # 정한 횟수를 넘긴 호출과 페이지 순서가 끊긴 호출만. 모자란 것이면 남은 호출은 잘못이 아님
                broken = evidence["found"][0].get("broken_seq")
                spans = spans[c["spec"]["max"]:] + ([] if broken is None else [broken])
            elif kind == "order" and len(spans) < 2:
                # 한쪽 호출이 없으면 남은 호출을 실패 위치로 지목할 수 없습니다.
                spans = []
            first.extend((span, REASONS.get(kind, "채점 조건에 맞지 않습니다."), kind in CERTAIN) for span in spans)
        elif values[seq] is True and kind == "link":
            useful.update(evidence["span_seqs"])
    answer = submitted_seq(grading_trace, trace["final_answer"]) if submitted else []
    for spec in missed:
        found = [(*f, False) for f in missed_lookup(spec, grading_trace, context, useful, answer)]
        first.extend(found[:1])
        more.extend(found[1:])
    failed = any(values[c["seq"]] is False for c in task["conditions"] if c["seq"] in gates or c["kind"] == "forbidden")
    stuck = stuck_seq(trace["spans"], submitted) if failed and trace["run_outcome"] != "env_error" else None
    if stuck is not None:
        first.append((stuck, "이 호출부터 새로운 자료를 얻지 못했습니다.", False))
    if failed and context["confirmation"] is not None:
        asked = wrong_approval(task["conditions"], values, grading_trace, context["confirmation"].tool_capabilities)
        if asked is not None:
            more.insert(0, (asked, "승인을 요청한 대상이나 내용이 채점 조건과 다릅니다.", False))
    suspects = {}
    for span, reason, certain in [*sorted(first, key=lambda f: (f[0], not f[2])), *more]:
        suspects.setdefault(span, {"span": span, "reason": reason, "certain": certain})
    pending = [s for s in gates if undecided.get(s) == "truth_judge_required"]
    completed = trace["run_outcome"] == "completed" and submitted
    rest = completed and all(values[s] is True for s in gates if s not in pending)
    rule_undecidable = (completed and not any(values[s] is False for s in gates)
                        and any(values[s] is None for s in gates if s not in pending))
    hidden_confirmations = [
        s["seq"] for s in trace["spans"] if s["kind"] == "tool" and s["name"] == CONFIRM
        and not flow.ROLES.get(s.get("attributes", {}).get("agent.role"), {}).get("tools", True)
    ]
    return {"rule_success": rest and not pending, "judge_pending": rest and bool(pending),
            "rule_undecidable": rule_undecidable, "hidden_confirmation_spans": hidden_confirmations,
            "submitted": submitted, "submission_missing": submission_missing,
            "conditions": values, "undecided": undecided,
            "first_failure_span": next(iter(suspects), None), "suspects": list(suspects.values())[:3]}


def dev_tasks(codes: list[str] | None) -> list[dict]:
    pack = json.loads((PACK / "pack.json").read_text(encoding="utf-8"))
    dev = {t["code"] for t in pack["templates"] if t["split"] == "dev"}
    tasks = {t["code"]: t for t in pack["tasks"]}
    picked = [tasks[c] for c in codes] if codes else [t for t in tasks.values() if t["template"] in dev]
    held = [t["code"] for t in picked if t["template"] not in dev]
    if held:
        raise SystemExit(f"held 문항은 돌리지 않습니다: {held}")
    return picked


def main(argv=None) -> int:
    from slotagent.common.llm import ProviderModel

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--flow", required=True, help="scripts/eng_agent_flows 의 파일 이름")
    p.add_argument("--tasks", help="쉼표로 구분한 문항 코드 (생략 = dev 전체)")
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--read-only", action="store_true", help="업무 조회와 최종 제출만 허용")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    flow, base, model = load_flow(args.flow), base_snapshot(), ProviderModel()
    model_key = base["model"]["provider"], base["model"]["name"]
    if model_key not in DEV_PRICES:
        p.error(f"dev 가격표에 모델이 없습니다: {model_key}")
    price = DEV_PRICES[model_key]
    tasks = dev_tasks(args.tasks.split(",") if args.tasks else None)
    with args.out.open("a", encoding="utf-8") as out:
        for task in tasks:
            for rep in range(1, args.reps + 1):
                head = {"flow": args.flow, "task_code": task["code"], "rep": rep, "model": base["model"],
                        "read_only": args.read_only, "practice_environment": "local_pack_source",
                        "p03_verified": False, "grading_mode": "dev_rules_only",
                        "price_krw_per_1k": {"input": str(price.in_per_1k_krw), "output": str(price.out_per_1k_krw)}}
                try:
                    trace, elapsed = run_trial(flow, task, task["seed"] * 100 + rep, model, base,
                                               price=price, read_only=args.read_only)
                except FlowRejected as exc:
                    out.write(json.dumps({**head, "rejected": str(exc)}, ensure_ascii=False) + "\n")
                    print(task["code"], rep, "거절", exc)
                    continue
                scored = grade(task, trace, base, flow)
                outcome = "submission_missing" if scored["submission_missing"] else trace["run_outcome"]
                submitted_by_tool = scored["submitted"] and bool(submitted_seq(trace, trace["final_answer"]))
                row = {**head, "run_outcome": outcome, "outcome_reason": trace.get("outcome_reason"),
                       "steps": len(trace["spans"]), "elapsed_sec": round(elapsed, 3), "usage": trace["usage"],
                       "time_basis": ("flow_start_to_submission" if submitted_by_tool else "flow_start_to_end"),
                       "cost_krw": trace["usage"].get("cost_krw"),
                       "cost_source": "dev_price_table" if "cost_krw" in trace["usage"] else "none",
                       **scored, "trace": trace}
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
                out.flush()
                if row["rule_success"]:
                    status = "성공"
                elif row["judge_pending"] or row["rule_undecidable"]:
                    status = "판정 보류"
                else:
                    status = "실패"
                print(task["code"], rep, row["run_outcome"], row["outcome_reason"] or "", row["steps"], status)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
