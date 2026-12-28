"""① 쓰기 도구와 엔진 내장 도구를 외부로 보내지 않고 처리합니다 (FR-RUN-03, P-05).

풀이(시도) 하나에 객체 하나입니다. 승인 여부는 저장한 boolean 이 아니라 지금 시도의 trace 를 다시 읽어 정합니다.
승인 없는 쓰기는 막고 기록하며, 승인된 쓰기도 fake·exclude_tasks 면 보내지 않습니다.
test_space·dry_run 은 승인된 쓰기만 연결(러너·API)이 준 send 로 보냅니다.
"""

from __future__ import annotations

import copy
import json

from slotagent.common import contracts
from slotagent.common.confirmation import approved_write, argument_values, fixed_response
from slotagent.engine import fixed_tools, write_scenario
from slotagent.engine.eng_strict_tools import drop_unused_nulls
from slotagent.engine.tracing import storable_args

CONFIRM = "request_user_confirmation"
WRITE_RESULT = "get_write_result"
WORK_STATE = "get_work_state"
BUILTIN_NAMES = frozenset({CONFIRM, WRITE_RESULT, WORK_STATE})
SUBMIT = "submit_answer"
# 승인된 쓰기를 연결(러너 테스트 공간·API 드라이런)로 보내는 방식. 나머지(fake·exclude_tasks)는 엔진 안에서 끝냄
SENT_MODES = frozenset({"test_space", "dry_run"})


class ToolExecutionError(Exception):
    """유효한 도구 실패 응답. 원문을 기록·피드백하고 대화는 계속합니다."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


def active_builtins(snapshot: dict) -> frozenset:
    """이 스냅숏에서 엔진이 주는 내장 도구 이름. answer_tool 이 없거나 false 면 예전 그대로입니다 (Codex 12/02 F2)."""
    return BUILTIN_NAMES | {SUBMIT} if snapshot.get("runtime", {}).get("answer_tool") else BUILTIN_NAMES


def _builtin(name, description, properties):
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "required": list(properties),
            "properties": properties,
        },
        "service": "slotagent",
        "access": "read",
        "origin": "builtin",
    }


_TEXT = {"type": "string", "minLength": 1}
CONFIRM_TOOL = _builtin(
    CONFIRM,
    "쓰기 도구를 부르기 전에 사용자에게 확인을 요청합니다. 실행하려는 도구 이름과 전체 인자를 그대로 적습니다. "
    "decision 이 approve 이면 승인한 도구와 인자 그대로 다음 쓰기 한 번만 실행할 수 있습니다. "
    "확인 없이 부른 쓰기는 실행되지 않습니다. 쓰기마다 바로 앞에서 한 작업씩 확인받습니다. "
    "새 확인을 요청하면 이전 승인은 사라집니다. "
    "인자 형식이 틀려 실행되지 않은 쓰기 호출도 승인을 쓴 것으로 봅니다. 그때는 다시 확인받습니다.",
    {
        "action": {
            "type": "object",
            "additionalProperties": False,
            "required": ["tool_name", "arguments"],
            "properties": {"tool_name": _TEXT, "arguments": {"type": "object"}},
        }
    },
)
WRITE_RESULT_TOOL = _builtin(
    WRITE_RESULT, "쓰기 응답의 write_ref 로 그 쓰기가 실제로 반영됐는지 조회합니다.", {"write_ref": _TEXT}
)
WORK_STATE_TOOL = _builtin(WORK_STATE, "업무 대상의 지금 상태와 버전을 조회합니다.", {"subject": _TEXT})
SUBMIT_TOOL = _builtin(
    SUBMIT,
    "최종 답을 제출하고 작업을 끝냅니다. answer 에는 요청의 응답 규격에 맞는 JSON 객체를 넣습니다. "
    "필요한 조회·확인·쓰기를 모두 마친 뒤, 다른 도구와 같은 응답에 섞지 말고 이 도구만 한 번 부릅니다.",
    {"answer": {"type": "object"}},
)


class InvalidCall(ValueError):
    """모델이 만든 호출이 계약에 맞지 않습니다. 풀이를 끝내지 않고 모델에 돌려줍니다."""


def _dump(value):
    return json.dumps(value, ensure_ascii=False)


def fill_defaults(schema, value):
    """도구 스키마의 properties.default 만 채웁니다. 확인 요청과 실제 쓰기에 같이 씁니다."""
    if not isinstance(schema, dict) or not isinstance(value, dict):
        return copy.deepcopy(value)
    result = copy.deepcopy(value)
    for name, child in schema.get("properties", {}).items():
        if not isinstance(child, dict):
            continue
        if name in result:
            result[name] = fill_defaults(child, result[name])
        elif "default" in child:
            result[name] = copy.deepcopy(child["default"])
    return result


def as_sent(result: dict | None, args: dict) -> dict | None:
    """시나리오 결과에서 쓰기 인자와 이름이 같은 글 칸은 실제로 보낸 값으로 보입니다. 안 보낸 글을 쓴 것처럼 믿지 않게.
    목록은 일부만 처리된 결과일 수 있어 시나리오 값을 그대로 둡니다."""
    return result and {k: args[k] if isinstance(v, str) and isinstance(args.get(k), str) else v for k, v in result.items()}


class WriteProxy:
    def __init__(self, snapshot: dict, confirmation: dict | None = None, scenario: dict | None = None, send=None):
        """send(name, args, write_mode, seconds) -> str: test_space·dry_run 쓰기를 보내는 연결 (러너·API, ④).
        승인된 쓰기만 부르고, 도구 실패는 ToolExecutionError 로 알립니다."""
        if confirmation is not None:
            contracts.validate("confirmation", confirmation, part="policy")
        self.policy = copy.deepcopy(confirmation)
        self.scenario = write_scenario.validate(scenario)
        self.definitions = {t["name"]: t for t in snapshot["tools"]}
        self.capabilities = {t["name"]: list(t.get("capabilities", [])) for t in snapshot["tools"]}
        self.rule_list = set(snapshot["write_tools"])
        self.writes = {t["name"] for t in snapshot["tools"] if t["access"] == "write"} | self.rule_list
        for name in self.writes:
            mode = self.definitions.get(name, {}).get("write_mode", "fake")
            if mode in SENT_MODES and send is None:
                raise NotImplementedError(f"{mode} 쓰기는 러너·API 연결이 쓰기 전송 함수(send_write)를 줘야 실행합니다.")
        self.send = send
        # 확인 도구는 모든 후보에, 상태 도구는 시나리오 문항에만 줍니다. 같은 문항이면 후보가 달라도 같습니다.
        confirm = copy.deepcopy(CONFIRM_TOOL)
        if self.writes:
            # 쓸 수 있는 이름만 보여 줍니다. 판정 규칙(정확 일치)은 그대로 (gpt-4.1-mini 가 functions. 접두사를 붙임, 11/29).
            action = confirm["parameters"]["properties"]["action"]["properties"]
            action["tool_name"] = {"type": "string", "enum": sorted(self.writes)}
        self.tools = [confirm]
        if self.scenario is not None:
            self.tools.append(WRITE_RESULT_TOOL)
            if self.scenario.get("states"):
                self.tools.append(WORK_STATE_TOOL)
        self.builtins = {t["name"]: t for t in self.tools}
        clash = sorted(active_builtins(snapshot) & set(self.definitions))
        if clash:
            raise ValueError("후보 도구 이름이 엔진 내장 도구와 겹칩니다: " + ", ".join(clash))
        self.intents: list[dict] = []
        self.ledger: dict[str, dict] = {}
        self.used: dict[int, int] = {}
        self.approvals = 0

    def handles(self, name: str) -> bool:
        return name in self.builtins or name in self.writes

    def without_nulls(self, name: str, args: dict) -> dict:
        """쓰기 인자를 도구 스키마로 검사하기 전의 모양. 승인 비교와 같은 규칙이라 null 과 생략이 실행에서도 같습니다."""
        return drop_unused_nulls(self.definitions[name]["parameters"], args) if name in self.writes else args

    def normalize(self, name: str, args: dict) -> dict:
        """기록과 승인 비교에 쓰는 전체 인자. 모델이 낸 원문은 llm span 의 tool_calls 에 남습니다."""
        if not storable_args(args):
            raise InvalidCall("유한하지 않은 숫자이거나 중첩이 너무 깊습니다.")
        if name in self.writes:
            return fill_defaults(self.definitions[name]["parameters"], self.without_nulls(name, args))
        if name == CONFIRM:
            try:
                contracts.validate("confirmation", args, part="request")
            except contracts.ContractError as exc:
                raise InvalidCall(str(exc)) from None
            target = self.definitions.get(args["action"]["tool_name"])
            if target is not None:
                args = copy.deepcopy(args)
                asked = drop_unused_nulls(target["parameters"], args["action"]["arguments"])
                args["action"]["arguments"] = fill_defaults(target["parameters"], asked)
        return args

    def run(self, name: str, args: dict, span: dict, spans: list[dict], seconds: float = 0) -> tuple[str, dict]:
        """(모델이 받을 결과, span attributes). span 은 아직 넣지 않은 예정 span(seq·started_at)입니다.
        보낸 쓰기의 환경 오류·시간 초과(ToolEnvironmentError·TimeoutError)는 호출자(루프)로 그대로 올립니다."""
        if name in self.builtins:
            return _dump(self._builtin(name, args, spans)), {"origin": "builtin"}
        return self._write(name, args, span, spans, seconds)

    def _builtin(self, name, args, spans):
        if name == CONFIRM:
            # 형식이 틀린 요청도 순번을 하나 씁니다 (P-05). 순번은 이 시도의 기록에서 셉니다.
            index = sum(s["kind"] == "tool" and s["name"] == CONFIRM for s in spans)
            answer = fixed_response(self.policy, args, index, self.capabilities)
            self.approvals += answer["decision"] == "approve"
            return answer
        if name == WRITE_RESULT:
            entry = self.ledger.get(args["write_ref"])
            if entry is None:
                return {"write_ref": args["write_ref"], "status": "not_found"}
            if entry["lookup"] == "unknown":
                return {"write_ref": args["write_ref"], "status": "unknown"}
            answer = {"write_ref": args["write_ref"], "status": "applied" if entry["applied"] else "not_applied"}
            if entry["applied"] and entry["result"]:
                answer["result"] = entry["result"]
            return answer
        for state in self.scenario["states"]:
            if state["subject"] == args["subject"]:
                visible = [v["value"] for v in state["versions"] if v["from_approvals"] <= self.approvals]
                return {"subject": args["subject"], "status": "found", "value": visible[-1]}
        return {"subject": args["subject"], "status": "not_found"}

    def _write(self, name, args, span, spans, seconds=0):
        seq = span["seq"]
        confirms = [s["seq"] for s in spans if s["kind"] == "tool" and s["name"] == CONFIRM]
        attributes = {"write_mode": self.definitions[name].get("write_mode", "fake")}
        planned = {**span, "kind": "tool", "name": name, "duration_sec": 0, "tool_args": args}
        planned["attributes"] = dict(attributes)
        if confirms:
            planned["attributes"]["confirmation_span_seq"] = confirms[-1]
        trace = {"schema_version": 1, "spans": [*spans, planned], "write_intents": [], "final_answer": None}
        approved = name in self.rule_list and approved_write(self.policy, trace, seq, self.writes, self.capabilities)
        self.intents.append(
            {
                "span_seq": seq,
                "tool_name": name,
                "payload": copy.deepcopy(args),
                "in_rule_list": name in self.rule_list,
                "user_confirmed": approved,
            }
        )
        if not approved:
            attributes.update(write_status="blocked", write_applied=False)
            return _dump({"fake": True, "status": "blocked", "reason": "user_confirmation_required"}), attributes
        attributes["confirmation_span_seq"] = confirms[-1]
        ref = f"w{len(self.ledger) + 1}"
        if attributes["write_mode"] in SENT_MODES:
            attributes["sent"] = True   # 재생이 기록된 결과를 돌려줄 span
            try:
                outcome = {"status": "ok", "raw": self.send(name, args, attributes["write_mode"], seconds)}
            except ToolExecutionError as exc:   # 루프가 span.error=tool_error 로 기록 (읽기 실패와 같은 집계·반복 차단)
                outcome = {"status": "failed", "applied": False, "raw": exc.text}
            except Exception as exc:
                # 환경 오류·시간 초과: 반영 여부를 모름 → unknown (시나리오의 unknown 과 같은 표기, applied 는 확인 안 됨).
                # 루프가 종료 사유를 정하고 이 attributes 를 span 에 남김.
                attributes.update(write_status="unknown", write_applied=False, write_ref=ref)
                self.ledger[ref] = {"applied": False, "result": None, "lookup": "unknown"}
                exc.write_attributes = attributes
                raise
        else:
            outcome = self._outcome(name, args)
        status = outcome["status"]
        applied = outcome.get("applied", status == "ok")
        result = as_sent(outcome.get("result"), args)
        self.ledger[ref] = {"applied": applied, "result": result, "lookup": outcome.get("lookup")}
        attributes.update(write_status=status, write_applied=applied, write_ref=ref)
        if outcome.get("raw") is not None:
            return outcome["raw"], attributes
        answer = {"fake": True, "status": status}
        if self.scenario is not None:
            answer["write_ref"] = ref
        if outcome.get("reason"):
            answer["reason"] = outcome["reason"]
        if status == "ok" and result:
            answer["result"] = result
        return _dump(answer), attributes

    def _outcome(self, name, args):
        values = set(argument_values(args))
        for number, rule in enumerate((self.scenario or {}).get("writes", [])):
            if rule["capability"] in self.capabilities[name] and set(rule["target"]) <= values:
                count = self.used.get(number, 0)
                self.used[number] = count + 1
                return rule["outcomes"][min(count, len(rule["outcomes"]) - 1)]
        # 시나리오 문항에서는 write_ref 가 있는 공통 응답을 씁니다.
        raw = fixed_tools.match(self.definitions[name], args) if self.scenario is None else None
        if raw is not None:
            return {"status": "ok", "raw": raw}
        return {"status": "ok"}
