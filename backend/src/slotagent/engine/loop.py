"""① DB를 모르는 실행 코어. 모델·읽기 도구·시계·중단 신호를 외부에서 주입합니다.

쓰기와 확인 도구는 write_proxy가 밖으로 보내지 않고 처리합니다. 도구 검색 후보는 검색으로 찾은 도구만 모델에 보입니다.
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from jsonschema import Draft202012Validator

from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_json
from slotagent.common.llm import ChatModel, ModelError, Price, openai_tools, storage_text
from slotagent.engine import fixed_tools
from slotagent.engine.tool_search import SEARCH, SEARCH_TOOL, ToolSearch
from slotagent.engine.tracing import Recorder, storable_args
from slotagent.engine.write_proxy import (
    SUBMIT,
    SUBMIT_TOOL,
    InvalidCall,
    ToolExecutionError,
    WriteProxy,
    fill_defaults,
)
from slotagent.grading.eng_rules import MAX_ANSWER_DEPTH, RulePolicyRequired, read_answer_json

# 같은 (도구, 인자)의 tool_error 를 이만큼 받으면 그다음 같은 호출은 실행하지 않습니다.
# 일시 오류 재시도는 허용해야 함: 평가팩 RETRY_EXHAUSTED_READ 가 같은 조회 3번 실패를 확인하는 문항.
MAX_SAME_FAILURES = 3


class RunCancelled(RuntimeError):
    """취소·임대 상실은 후보 실패로 채점하지 않고 호출자에게 돌려줍니다."""


class ToolEnvironmentError(RuntimeError):
    def __init__(self, reason: str = "env_mcp_server_down", detail: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail  # 운영자 로그용 원인. 계약의 실패 사유·trace 에는 넣지 않습니다.


@dataclass
class Dependencies:
    model: ChatModel
    call_tool: Callable[[str, dict, float], str]
    price: Price = field(default_factory=Price)
    cancelled: Callable[[], bool] = lambda: False
    clock: Callable[[], float] = time.monotonic
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    on_model_span: Callable[[dict], None] = lambda span: None
    # 새 모델 호출 직전에만 부름 (예산 확인). 막으려면 RunCancelled. 받은 응답 뒤에는 부르지 않아 마지막 답은 저장됨
    before_model_call: Callable[[], None] = lambda: None
    # test_space·dry_run 쓰기를 보내는 연결 (러너·API, ④). 승인된 쓰기만 받음. 없으면 그런 도구가 있는 후보는 거절
    send_write: Callable[[str, dict, str, float], str] | None = None
    # 역할별 제한이 있으면 모델 요청과 실제 호출 검사에 같은 목록을 사용합니다.
    allowed_tools: frozenset[str] | None = None


@dataclass(frozen=True)
class RunResult:
    trace: dict

    @property
    def outcome(self) -> str:
        return self.trace["run_outcome"]


def submitted_answer(arguments: str) -> str | None:
    """submit_answer 인자 원문에서 answer 객체를 JSON 글로. 잘못됐으면 None.

    다시 직렬화하기 전에 strict 채점과 같은 경계(중복 키·범위 밖 수·깊이)로 읽어, 직렬화가 원문 문제를 지우지 않게 합니다.
    shortcut: Anthropic 은 SDK 가 인자를 이미 객체로 읽어 중복 키를 못 잡음, 회사별 원문을 받게 되면 바꿈.
    """
    if not isinstance(arguments, str):
        return None
    try:
        value = read_answer_json(arguments, MAX_ANSWER_DEPTH + 1)  # 포장 한 단계를 빼면 strict 답과 같은 깊이
    except RulePolicyRequired:
        return None
    if not isinstance(value, dict) or set(value) != {"answer"} or not isinstance(value["answer"], dict):
        return None
    return json.dumps(value["answer"], ensure_ascii=False, allow_nan=False)


def invalid_call_feedback(parameters: dict | None, names) -> str:
    """틀린 호출의 이유(runtime.clarify_invalid_calls). 외부 에이전트 관문도 같은 글을 씁니다. parameters 가 None 이면 모르는 도구."""
    feedback = {"error": "agent_invalid_tool_call",
                "message": "공개 도구 이름과 입력 스키마의 필드·자료형·허용값을 확인하세요. 이름이나 값을 임의 보정하지 않았습니다."}
    return json.dumps({**feedback, **({"available_tools": sorted(names)} if parameters is None else {"input_schema": parameters})},
                      ensure_ascii=False)


def run_agent(
    snap: dict,
    task_prompt: str,
    seed: int,
    deps: Dependencies,
    *,
    prereg: dict,
    confirmation: dict | None = None,
    write_scenario: dict | None = None,
    stop_on_output_truncation: bool = True,
) -> RunResult:
    """설정·정답 없는 문항만 받아 trace를 만듭니다. 입력 dict는 변경하지 않습니다.

    confirmation(P-05 고정 답)과 write_scenario는 엔진 전용이며 모델 메시지에 넣지 않습니다.
    stop_on_output_truncation=False는 변경 전 trace를 재생할 때만 사용합니다.
    """
    snap = copy.deepcopy(contracts.validate("config_snapshot", snap))
    search = ToolSearch(snap) if snap.get("tool_search") else None
    proxy = WriteProxy(snap, confirmation, write_scenario, deps.send_write)
    runtime = snap["runtime"]
    started = deps.clock()
    deadline = started + runtime["timeout_sec"]
    record = Recorder(seed)
    answer_tool = bool(runtime.get("answer_tool"))
    # 예전 요청 dict 를 그대로 두려고 켰을 때만 넘깁니다.
    forced = {"require_tool": True} if runtime.get("require_tool_call") else {}
    if "reasoning_effort" in runtime:
        forced["reasoning_effort"] = runtime["reasoning_effort"]
    every = [*snap["tools"], *proxy.tools, *([SEARCH_TOOL] if search else []), *([SUBMIT_TOOL] if answer_tool else [])]
    if deps.allowed_tools is not None:
        every = [tool for tool in every if tool["name"] in deps.allowed_tools]
    roles = snap.get("roles")
    final = None
    steps = 0
    failed: Counter[str] = Counter()  # tool_error 로 끝난 (도구, 인자)별 횟수 (12/08 파일럿 단계 초과 233건이 반복)

    def remaining() -> float:
        if deps.cancelled():
            raise RunCancelled("풀이가 취소됐거나 현재 시도의 소유권을 잃었습니다.")
        seconds = deadline - deps.clock()
        if seconds <= 0:
            raise TimeoutError
        return seconds

    def finish(reason: str | None = None) -> RunResult:
        return RunResult(record.finish(checks.run_outcome_for(reason, prereg), reason, final, proxy.intents))

    def run_role(messages: list, every: list, last: bool) -> RunResult | str:
        """역할 하나의 루프. 마지막 역할이면 RunResult, 앞 역할이면 다음 역할에 넘길 최종 글. 단계·시간·승인 상태는 시행 하나에 하나."""
        nonlocal steps, final
        for _ in range(runtime["max_steps"]):
            if steps >= runtime["max_steps"]:
                return finish("agent_max_steps")
            seconds = remaining()
            deps.before_model_call()
            steps += 1
            at = deps.now()
            # 이번 요청에 보여 준 도구만 부를 수 있습니다. 같은 응답에서 검색한 도구는 다음 요청부터입니다.
            definitions = {t["name"]: t for t in every if search is None or t["name"] not in search.hidden}
            tools = openai_tools(list(definitions.values()))
            try:
                reply = deps.model.chat(
                    provider=snap["model"]["provider"],
                    model=snap["model"]["name"],
                    messages=copy.deepcopy(messages),
                    tools=tools,
                    temperature=snap["model"]["temperature"],
                    seed=seed,
                    max_tokens=runtime.get("max_output_tokens"),
                    max_api_retries=runtime.get("max_api_retries", 0),
                    timeout_sec=seconds,
                    price=deps.price,
                    # 앞 역할은 글로 끝내야 다음 역할로 넘어가므로 호출을 강제하지 않습니다 (12/19 실제 모델이 단계를 다 씀).
                    **{k: v for k, v in forced.items() if last or k != "require_tool"},
                )
            except ModelError as exc:
                record.model_error(snap["model"]["name"], at, exc)
                return finish(exc.reason)
            output_truncated = stop_on_output_truncation and reply.finish_reason == "length"
            record.model(snap["model"]["name"], at, reply, output_truncated=output_truncated)
            # 소유권·취소 검사보다 먼저, 이미 받은 응답의 비용을 호출자에게 넘깁니다.
            deps.on_model_span(copy.deepcopy(record.spans[-1]))
            storage_text(reply.message())
            remaining()
            if output_truncated:
                return finish("agent_output_truncated")
            messages.append(reply.message())
            if reply.finish_reason == "refusal":
                return finish("agent_llm_refused")
            if not reply.tool_calls:
                if not last:
                    return reply.text or ""   # 앞 역할: 최종 글이 다음 역할의 입력
                final = reply.text
                return finish()
            if len({c.id for c in reply.tool_calls}) != len(reply.tool_calls):
                return finish("agent_invalid_tool_call")
            # 제출과 다른 호출이 섞이면 어느 것도 실행하지 않습니다 (호출 순서로 쓰기 여부가 갈리지 않게, Codex 12/02 B안).
            # 이번 요청에 안 보인 제출이 섞여도 같음 (Codex 12/18: 남은 단계가 하나면 순서로 쓰기 여부가 갈림).
            if answer_tool and len(reply.tool_calls) > 1 and any(c.name == SUBMIT for c in reply.tool_calls):
                return finish("agent_invalid_tool_call")
            # 이번 요청에 보인 제출 도구만 제출로 받습니다 (앞 역할·allowed_tools 로 숨긴 제출은 잘못된 호출, Codex 12/18).
            if SUBMIT in definitions and any(c.name == SUBMIT for c in reply.tool_calls):
                answer = submitted_answer(reply.tool_calls[0].arguments)
                remaining()  # 읽는 동안 시간이 지났거나 취소됐으면 완료로 치지 않습니다 (Codex I4)
                if answer is not None:
                    # 단계를 더 세지 않고, 도구 span 도 남기지 않습니다(판정기가 제출을 조회 근거로 보지 않게). 원문은 llm span 에.
                    final = answer
                    return finish()
            for call in reply.tool_calls:
                if steps >= runtime["max_steps"]:
                    return finish("agent_max_steps")
                seconds = remaining()
                steps += 1
                at, before = deps.now(), deps.clock()
                args, error, result, reason, attributes = {}, None, "", None, {}
                definition = definitions.get(call.name)
                try:
                    args = json.loads(call.arguments)
                    if answer_tool and call.name == SUBMIT:  # 여기까지 온 제출은 잘못된 제출. 오류를 돌려주고 다시 낼 기회를 줍니다
                        raise ValueError
                    # 저장할 수 없는 인자(NaN·Infinity, 너무 깊은 중첩)는 읽기 도구라도 실행하지 않습니다.
                    if not isinstance(args, dict) or definition is None or not storable_args(args):
                        raise ValueError
                    if list(Draft202012Validator(definition["parameters"]).iter_errors(proxy.without_nulls(call.name, args))):
                        raise ValueError
                    if proxy.handles(call.name):
                        args = proxy.normalize(call.name, args)
                except InvalidCall:
                    args, error = {}, "agent_invalid_tool_call"
                    result = json.dumps({"error": error}, ensure_ascii=False)
                except (ValueError, TypeError, RecursionError):
                    if not isinstance(args, dict):
                        args = {}
                    error = "agent_invalid_tool_call"
                    result = json.dumps({"error": error}, ensure_ascii=False)
                if error == "agent_invalid_tool_call" and runtime.get("clarify_invalid_calls"):
                    result = invalid_call_feedback(definition and definition["parameters"], definitions)
                storage_text(args)
                key = canonical_json([call.name, args]) if error is None else None  # 잘못된 인자는 직렬화하지 않음
                if key is not None and failed[key] >= MAX_SAME_FAILURES:
                    # 실행 전에 엔진이 거절한 호출로 기록합니다 (채점·재생이 agent_invalid_tool_call 을 미실행으로 봄).
                    error = "agent_invalid_tool_call"
                    result = json.dumps({"error": error, "reason": "repeated_failed_call",
                                         "message": f"같은 도구를 같은 인자로 {MAX_SAME_FAILURES}번 호출해 모두 실패했습니다. "
                                                    "다시 실행하지 않습니다. 다른 도구나 인자를 쓰거나 지금까지의 결과로 답하세요."},
                                        ensure_ascii=False)
                if error is None:
                    if search is not None and call.name == SEARCH:
                        answer, attributes = search.run(args)
                        result = json.dumps(answer, ensure_ascii=False)
                    elif fixed_tools.is_fixed_read(definition) and not proxy.handles(call.name):
                        attributes = {"origin": "custom", "fixed_response": True}
                        result = fixed_tools.match(definition, fill_defaults(definition["parameters"], args))
                        if result is None:
                            error, result = "tool_error", fixed_tools.no_match()
                    else:
                        try:
                            if proxy.handles(call.name):   # 보낸 쓰기(test_space·dry_run)의 환경 오류도 여기서 받음
                                result, attributes = proxy.run(call.name, args, record.plan(at), record.spans, seconds)
                                if attributes.get("sent") and attributes["write_status"] == "failed":
                                    error = "tool_error"
                            else:
                                result = deps.call_tool(call.name, args, seconds)
                            if not isinstance(result, str):
                                raise TypeError("도구는 모델에 전달할 문자열을 반환해야 합니다.")
                        except ToolExecutionError as exc:
                            error, result = "tool_error", exc.text
                        except ToolEnvironmentError as exc:
                            error = reason = exc.reason
                            result = json.dumps({"error": error}, ensure_ascii=False)
                            attributes = getattr(exc, "write_attributes", attributes)   # 보낸 쓰기면 상태 unknown
                        except TimeoutError as exc:
                            error = reason = "timeout_wall_clock"
                            result = json.dumps({"error": error}, ensure_ascii=False)
                            attributes = getattr(exc, "write_attributes", attributes)
                storage_text(result)
                if error == "tool_error":
                    failed[key] += 1
                record.add(
                    "tool",
                    call.name,
                    at,
                    deps.clock() - before,
                    tool_args=args,
                    tool_result=result,
                    **({"error": error} if error else {}),
                    **({"attributes": attributes} if attributes else {}),
                )
                if reason:
                    return finish(reason)
                remaining()
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
        return finish("agent_max_steps")

    try:
        if not roles:
            return run_role([{"role": "system", "content": snap["instructions"]}, {"role": "user", "content": task_prompt}],
                            every, True)
        # 역할이 있으면 sequence: 적힌 순서로 한 번씩. 다음 역할은 문항과 앞 역할의 최종 글을 받습니다 (P-18, 12/18).
        builtin = {tool["name"] for tool in proxy.tools}
        previous, text = None, None
        for index, role in enumerate(roles):
            last = index == len(roles) - 1
            names = set(role["tools"]) | (builtin if last or set(role["tools"]) & set(snap["write_tools"]) else set()) | ({SUBMIT} if last else set())
            if search is not None:
                names.add(SEARCH)
            user = task_prompt if previous is None else f"{task_prompt}\n\n[{previous} 결과]\n{text}"
            system = "\n\n".join(part for part in (snap["instructions"], role["instructions"]) if part)
            record.tag({"agent.role": role["name"], "agent.call": 1},
                       {**({"agent.parent": f"{previous}#1"} if previous else {}), "agent.input": user.encode()[:16384].decode(errors="ignore"),
                        "agent.input_sha": hashlib.sha256(user.encode()).hexdigest()})
            done = run_role([{"role": "system", "content": system}, {"role": "user", "content": user}],
                            [tool for tool in every if tool["name"] in names], last)
            if isinstance(done, RunResult):
                return done
            previous, text = role["name"], done
        raise AssertionError("마지막 역할은 RunResult 를 돌려줍니다")
    except TimeoutError:
        return finish("timeout_wall_clock")
