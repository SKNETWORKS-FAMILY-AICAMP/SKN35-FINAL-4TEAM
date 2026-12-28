"""① 로컬 push 평가용 MCP 게이트웨이. 시행과 MCP 세션의 수명을 분리합니다. 쓰기는 write_proxy 가 가로채 보내지 않습니다."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import math
import re
import secrets
import time
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator
from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import Response

from slotagent.common import checks, contracts
from slotagent.engine.eng_model_relay import (
    MODEL_KEY_HEADERS,
    PREFIX,
    ModelRelay,
    definition_hash,
    outside_tools,
    requested_submission,
    same_tool,
)
from slotagent.engine.eng_strict_tools import original_arguments, strict_schema
from slotagent.engine.loop import RunCancelled, ToolEnvironmentError, invalid_call_feedback, submitted_answer
from slotagent.engine.tool_search import SEARCH, SEARCH_TOOL, USE, USE_TOOL, ToolSearch
from slotagent.engine.tracing import Recorder, storable_args
from slotagent.engine.write_proxy import BUILTIN_NAMES, CONFIRM, SUBMIT, SUBMIT_TOOL, InvalidCall, WriteProxy
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_explain import PUBLIC_ONLY, TREAT_AS_HELD
from slotagent.grading.eng_hold import hold
from slotagent.grading.eng_rules import RulePolicyRequired, check, single_fence

# 여는 법을 확인한 팩과, 조회 전용 dev 문항 코드를 정렬해 줄바꿈으로 이은 해시입니다.
_READ_INVENTORY = {
    "v0.3-grader020-review5": "beeceda5e9c0e7f0fd21ff7dc9fc8ba3224b646efd6d56c263a7f5a366c7887a",
    "v0.4-rebuild-dev8-review4": "45538f8e556d9c8694bad95759321cf85844613e4cccdd24f1d36b939d8dfdf7",
    # 12/18 확인(골든 150 재생 일치). 시험: test_eng_gateway_writes 의 골든 재생
    "v0.5-350-review4b": "45538f8e556d9c8694bad95759321cf85844613e4cccdd24f1d36b939d8dfdf7",
    # 12/18 ② 본실험 팩. 골든 140 재생 일치, 조회 목록은 review4b 와 같음
    "v0.5-350-1218": "45538f8e556d9c8694bad95759321cf85844613e4cccdd24f1d36b939d8dfdf7",
}


class ReadOnlyPack:
    """우리 연습 자료. 고객 MCP 서버와 문항은 같은 모양의 eng_stdio_pack.StdioPack 이 냅니다."""

    environment = "local_pack_source"

    def __init__(self, root: Path, *, writes: bool = False):
        """writes=True 면 쓰기 문항을 포함한 dev 전체를 엽니다."""
        self.root = root
        self.kind = "dev" if writes else "읽기 전용 dev"
        if not (root / "pack.json").is_file():
            raise ValueError(f"{root.name} 평가팩이 이 저장소에 없습니다.")
        raw = (root / "pack.json").read_bytes()
        self.sha256 = hashlib.sha256(raw).hexdigest()
        pack = json.loads(raw)
        version = pack["pack_version"]["version"]
        if version not in _READ_INVENTORY:
            raise ValueError("검증한 평가팩은 " + ", ".join(_READ_INVENTORY) + " 입니다.")
        dev = {t["code"]: t for t in pack["templates"] if t["split"] == "dev"}
        self.tasks = {
            t["code"]: t for t in pack["tasks"]
            if t["template"] in dev and (writes or t.get("confirmation") is None and t.get("write_scenario") is None
                                         and all(c["kind"] != "exact_writes" for c in t["conditions"]))
        }
        if not writes and hashlib.sha256("\n".join(sorted(self.tasks)).encode()).hexdigest() != _READ_INVENTORY[version]:
            raise ValueError("읽기 전용 dev 문항 목록이 검증한 것과 다릅니다.")
        # 해시는 팩 그대로의 목록으로 대조한 뒤, held 취급·요약만 보일 유형은 외부 에이전트에 주지 않습니다 (JSONL 에 원시 trace 가 남음).
        dev = {code: t for code, t in dev.items() if code not in TREAT_AS_HELD | PUBLIC_ONLY}
        self.tasks = {code: t for code, t in self.tasks.items() if t["template"] in dev}
        manifest = json.loads((root / "practice/servers.json").read_text(encoding="utf-8"))
        self.tools = [tool for tool in manifest["tools"] if writes or tool["access"] == "read"]
        self.clarify_invalid_calls = bool(manifest.get("interface", {}).get("clarify_invalid_calls"))
        self.scopes = checks.template_scope(self.tools, dev.values())
        spec = importlib.util.spec_from_file_location("eng_gateway_practice", root / "practice/server.py")
        if spec is None or spec.loader is None:
            raise ValueError("평가팩 연습 서버를 읽을 수 없습니다.")
        self.server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.server)

    def task(self, code: str) -> dict:
        task = self.tasks.get(code)
        if task is None:
            raise ValueError(f"검증된 {self.kind} 문항만 실행할 수 있습니다.")
        return task

    def connect(self, code: str, cancelled):
        data = self.server.PackData(code, self.root)
        if any(data.tools.get(tool["name"]) != tool for tool in self.tools):
            raise ValueError("게이트웨이 구성 이후 팩의 도구 정의가 바뀌었습니다.")
        return data

    def disconnect(self, data):
        pass

    async def call(self, data, name: str, args: dict, seconds: float) -> tuple[types.CallToolResult, str | None]:
        # PackData의 동기 호출은 동결된 로컬 자료만 읽으므로 호출 도중 제어를 넘기지 않습니다.
        result = self.server.call_result(data, name, args)
        if not result.is_error:
            return result, None
        code = json.loads(result.content[0].text)["error"]
        return result, "agent_invalid_tool_call" if code == "invalid_tool_arguments" else "tool_error"


@dataclass(frozen=True)
class TrialKey:
    candidate: str
    task_code: str
    rep: int
    attempt: int = 1


def _result(payload: dict, *, error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(isError=error, content=[
        types.TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))
    ])


def _error(reason: str) -> types.CallToolResult:
    return _result({"error": reason}, error=True)


def _object_without_duplicates(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("중복 JSON 키")
    return result


class GatewayAttempt:
    def __init__(self, pack: ReadOnlyPack, key: TrialKey, timeout_sec: float, roles: list[dict] | None = None,
                 handoff: dict | None = None, strict_tools: bool = False, memo: dict | None = None):
        self.strict_tools = strict_tools
        self.trial_id = uuid4().hex
        self.key = key
        self.task = pack.task(key.task_code)
        self.pack = pack
        self.data = None   # Gateway.open 이 시행 시작 전에 연결합니다.
        self.env_failure = None
        self.allowed = {tool["name"]: tool for tool in pack.tools}
        self.proxy = write_proxy(pack.tools, self.task, always=getattr(pack, "same_builtins", False))
        found = getattr(pack, "tool_search", None)   # 도구 검색 후보 (고객 PC 의 에이전트, eng_cli_gateway)
        self.search = ToolSearch({"tools": pack.tools, "tool_search": found}) if found else None
        self.scope = pack.scopes[self.task["template"]]
        # 고객이 운영하는 주소 서버는 자료가 고정되지 않아 정확한 값 조건을 판정하지 않습니다(② 12/18).
        self.held = pack.environment == "customer_http"
        self.observed = False   # 관문 밖에서 자료를 볼 수 없었거나 봤다면 드러났을 시행인지. result 가 정합니다.
        self.handoff = check_handoff(handoff, self.allowed)
        self.memo = check_memo(memo, [*self.allowed, *(t["name"] for t in self.handoff["tools"])] if self.handoff else self.allowed)
        self.definitions = {}   # 모델에 보인 도구 정의(해시 -> 이름·설명·인자). 중계가 채움
        self.credential = secrets.token_urlsafe(32)
        # R5 S2: 역할마다 다른 토큰. 공용 토큰으로 온 호출은 역할을 확인할 수 없어 미확인으로 셉니다.
        self.roles = check_roles(roles, self.allowed)
        self.role_credentials = {name: secrets.token_urlsafe(32) for name in self.roles}
        self._role_of = {token: name for name, token in self.role_credentials.items()}
        self.role_violations = []
        self.timeout_sec = timeout_sec
        self.started = None
        self.accepted = None
        self.finished = None
        self.answer = None
        self.submission = None
        self.recorder = Recorder(seed=0)
        self.rejected_calls = []
        self.submit_received = 0
        self.late_answers = []
        self.model_calls = []
        self.model_rejections = []
        self.before_model = self.on_model = None   # 워커(eng_external)가 예산 확인과 호출별 기록에 씀
        self.max_steps = None   # 모델 호출 + 도구 호출 상한. 중계가 있는 워커 실행만 정함
        self.tool_calls = Counter()   # 관문에 도착한 도구 호출 {이름: 수}(단계 한도 말고 다른 이유로 거절한 것 포함)
        self.model_keys = ()   # 중계가 쓰는 실제 키. 업체 글에 섞여 와도 기록에서 가림
        self.lock = asyncio.Lock()

    def start(self):
        if self.started is not None or self.finished is not None:
            raise RuntimeError("이미 시작했거나 끝난 시행입니다.")
        self.started = time.monotonic()

    def close(self):
        if self.finished is None:
            self.finished = time.monotonic()

    def remaining_sec(self) -> float:
        if self.started is None or self.finished is not None:
            return 0.0
        return max(0.0, self.timeout_sec - (time.monotonic() - self.started))

    def out_of_steps(self, *, pending: bool = True) -> bool:
        """단계(모델 호출 + 도구 호출)를 다 썼는지. 모델이 요청한 호출과 관문에 온 호출은 같은 호출이라 이름마다 큰 쪽만 셉니다.
        넘기기·메모처럼 관문을 안 거치는 도구는 요청한 수로 셉니다.

        pending: 요청했지만 아직 관문에 안 온 우리 도구도 셈. 관문에 막 온 호출은 자기가 그중 하나일 수 있어 False.
        관문 밖 요청은 응답에 적힌 순서와 상관없이 모두 쓴 것으로 봅니다. 호출 번호가 관문까지 안 와서 순서를 추정하면
        이미 쓴 단계를 빠뜨려 한도를 넘길 수 있습니다(Codex 12/20)."""
        if self.max_steps is None:
            return False
        ours = sorted([*self.allowed, *(self.proxy.builtins if self.proxy else ()), SUBMIT], key=len, reverse=True)
        asked = Counter(next((own for own in ours if same_tool(t["name"], own)), t["name"])
                        for c in self.model_calls for t in c.get("tool_calls", ()))
        if not pending:
            asked = Counter({name: n for name, n in asked.items() if name not in ours})
        return len(self.model_calls) + (asked | self.tool_calls).total() >= self.max_steps   # | 는 이름마다 큰 쪽

    @property
    def credentials(self) -> tuple[str, ...]:
        return self.credential, *self.role_credentials.values()

    def role_of(self, request) -> str | None:
        """요청에 쓴 토큰의 역할. 공용 토큰이면 None."""
        return self._role_of.get(request_token(request)) if request is not None else None

    def _visible(self, name: str, role: str | None) -> bool:
        """역할 토큰에는 그 역할 도구만. 확인·제출 도구를 붙이는 규칙은 엔진 역할 실행(engine/loop.py)과 같습니다."""
        if role is None:
            return True
        spec = self.roles[role]
        if name == SUBMIT:
            return spec["final"]
        if self.proxy is not None and name in self.proxy.builtins:
            return spec["final"] or any(self.allowed[tool]["access"] == "write" for tool in spec["tools"])
        return name in spec["tools"]

    async def list_tools(self, context, _params):
        role = self.role_of(context.request)
        tools = [
            types.Tool(
                name=tool["name"], description=tool["description"], inputSchema=tool["parameters"],
                annotations=types.ToolAnnotations(readOnlyHint=tool["access"] == "read", openWorldHint=False),
            ) for tool in [*(t for t in self.allowed.values() if self.search is None or t["name"] not in self.search.names),
                           *([SEARCH_TOOL, {**USE_TOOL, "access": "read"}] if self.search else []), *(self.proxy.tools if self.proxy else [])]
            if self._visible(tool["name"], role)
        ]
        if self._visible(SUBMIT, role):
            tools.append(types.Tool(
                name=SUBMIT, description=SUBMIT_TOOL["description"], inputSchema=SUBMIT_TOOL["parameters"]
            ))
        if self.strict_tools:
            tools = [tool.model_copy(update={"input_schema": strict_schema(tool.input_schema)}) for tool in tools]
        return types.ListToolsResult(tools=tools)

    def _original(self, name: str, args: dict) -> dict:
        """strict 모양으로 들어온 인자를 원래 모양으로. 확인 요청 안의 인자도 그 도구 모양으로 맞춰야 실제 쓰기와 비교됩니다."""
        tools = {t["name"]: t for t in (*self.allowed.values(), *(self.proxy.tools if self.proxy else ()), SUBMIT_TOOL)}
        if name not in tools:
            return args
        args = original_arguments(tools[name]["parameters"], args)
        action = args.get("action") if name == CONFIRM else None
        if isinstance(action, dict) and isinstance(action.get("arguments"), dict):
            target = self.allowed.get(action.get("tool_name")) if isinstance(action.get("tool_name"), str) else None
            if target is not None:
                args = {**args, "action": {**action, "arguments": original_arguments(target["parameters"], action["arguments"])}}
        return args

    def accept_text(self, text: str) -> bool:
        """도구로 제출하지 않고 끝난 에이전트의 마지막 출력을 답으로 받습니다. 답을 고치거나 추정하지 않고,
        출력 전체·하나뿐인 코드 블록·마지막 줄 중 처음으로 JSON 객체인 것만 받습니다."""
        if self.finished is None or self.accepted is not None or self.env_failure is not None:
            return False
        if self.model_calls and self.model_calls[-1]["status"] != 200:   # 업체 오류를 JSON 으로 찍고 끝난 것을 오답으로 세지 않음
            return False
        text = text.strip()
        for part in (text, single_fence(text)[1], text.rpartition("\n")[2]):
            # 원문 그대로 감싸야 중복 키 같은 문제가 제출 도구와 똑같이 걸립니다.
            answer = part and (submitted_answer(part) or submitted_answer('{"answer": ' + part + "}"))
            if answer and not self._leaks(answer):
                self.answer, self.accepted = answer, self.finished
                self.submission = {"name": "stdout", "origin": "agent_output", "submission": "accepted",
                                   "accepted_at": datetime.now(UTC).isoformat()}
                return True
        return False

    async def call_tool(self, context, params):
        name, args = params.name, params.arguments or {}
        if self.strict_tools:
            args = self._original(name, args)
        if self.search is not None and name == USE and set(args) == {"name", "arguments"} and isinstance(args["name"], str) \
                and isinstance(args["arguments"], dict) and args["name"] in self.search.names:
            name, args = args["name"], args["arguments"]   # 기록과 채점에는 실제로 부른 도구로 남음
        # 읽기 중 들어온 제출은 대기합니다. 확정 이후에는 어떤 업무 호출도 실행하지 않습니다.
        async with self.lock:
            now = time.monotonic()
            role = self.role_of(context.request)
            hidden = not self._visible(name, role) and (name == SUBMIT or name in self.allowed or (
                self.proxy is not None and name in self.proxy.builtins))   # 모르는 이름은 아래 tool_not_allowed 로
            self.submit_received += name == SUBMIT and not hidden   # 제출할 수 없는 역할의 시도는 구조 진단에만
            if self.finished is not None or self.accepted is not None:
                if name == SUBMIT and self.accepted is not None and not hidden:   # 여러 역할이 각자 제출하면 첫 답만 채점되므로 드러냄
                    self.rejected_calls.append({"name": name, "reason": "already_submitted"})
                    answer = submitted_answer(json.dumps(args, ensure_ascii=False)) if storable_args(args) else None
                    if answer is not None and not self._leaks(answer) and self.remaining_sec() > 0:
                        self.late_answers.append(answer)
                return _error("attempt_closed")
            if self.started is None:
                return _error("attempt_not_started")
            if self.env_failure is not None:   # 자료 서버가 죽은 시행은 답을 받지 않고 환경 오류로 끝냄
                return _error(self.env_failure)
            if now - self.started >= self.timeout_sec:
                return _error("attempt_expired")
            # 한 응답에서 여러 도구를 부르면 엔진처럼 남은 단계만큼만 실행합니다. 제출은 엔진처럼 막지 않습니다.
            if name != SUBMIT and self.out_of_steps(pending=False):
                self.rejected_calls.append({"name": name, "reason": "agent_max_steps"})
                return _error("agent_max_steps")
            self.tool_calls[name] += 1
            if not storable_args(args):
                return _error("invalid_tool_arguments")
            if self._leaks(name + json.dumps(args, ensure_ascii=False)):
                return _error("credential_in_tool_call")
            at = datetime.now(UTC)
            tags = {"agent.role": role, "agent.role_source": "credential"} if role else self._role(context)
            if hidden:
                # 역할 밖 호출은 실행하지 않고 시행을 이어 갑니다. trace 에 넣으면 forbidden(실패)·order(판정 보류) 결과가 바뀌므로
                # 구조 진단에만 남깁니다(Codex 12/19).
                self.role_violations.append({
                    "role": role, "name": name, "kind": NON_FINAL_SUBMIT if name == SUBMIT else "tool_outside_role",
                    "at": at.isoformat(), "tool_args": args})
                return _error("agent_invalid_tool_call")
            if name == SUBMIT:
                # SDK 파싱에서 사라질 수 있는 중복 JSON 키는 원문에서 거절합니다.
                try:
                    json.loads(await context.request.body(), object_pairs_hook=_object_without_duplicates)
                except (ValueError, RecursionError):
                    return _error("invalid_submission")
                answer = submitted_answer(json.dumps(args, ensure_ascii=False))
                if answer is None:
                    return _error("invalid_submission")
                accepted = time.monotonic()
                if self.finished is not None or accepted - self.started >= self.timeout_sec:
                    return _error("attempt_expired")
                self.answer = answer
                self.accepted = accepted
                self.submission = {"name": SUBMIT, "origin": "builtin", "submission": "accepted",
                                   "accepted_at": datetime.now(UTC).isoformat(), **({"role": role} if role else {})}
                return _result({"accepted": True})
            if self.proxy is not None and self.proxy.handles(name):
                return self._proxy_call(name, args, at, now, tags)
            if self.search is not None and name == SEARCH:
                return self._search(args, at, now, tags)
            if self.search is not None and name in self.search.hidden:   # 아직 찾지 않은 도구
                self.rejected_calls.append({"name": name, "reason": "tool_not_found_yet"})
                return _error("tool_not_allowed")
            if name not in self.allowed:
                self.rejected_calls.append({"name": name, "reason": "tool_not_allowed"})
                return _error("tool_not_allowed")
            try:
                result, error = await self.pack.call(self.data, name, args, self.remaining_sec())
            except RunCancelled:
                return _error("attempt_closed")
            except ToolEnvironmentError as exc:
                if self.remaining_sec() <= 0:
                    return _error("attempt_expired")
                error = self.env_failure = exc.reason
                result = _error(error)
            if error == "agent_invalid_tool_call":
                result = self._invalid(self.allowed[name], result)
            fields = {"tool_args": args, "tool_result": result.content[0].text, **({"error": error} if error else {}),
                      **({"attributes": tags} if tags else {})}
            self.recorder.add("tool", name, at, time.monotonic() - now, **fields)
            return result

    def _search(self, args: dict, at: datetime, begun: float, tags: dict) -> types.CallToolResult:
        """찾은 도구의 설명과 인자를 결과에 함께 줍니다. 우리 엔진은 다음 모델 호출의 도구 목록에 넣는 내용입니다."""
        if next(Draft202012Validator(SEARCH_TOOL["parameters"]).iter_errors(args), None) is not None:
            result, more = self._invalid(SEARCH_TOOL), {"error": "agent_invalid_tool_call", **({"attributes": tags} if tags else {})}
        else:
            answer, attributes = self.search.run(args)
            if answer["tools"]:
                answer = {"tools": [{k: self.allowed[n][k] for k in ("name", "description", "parameters")} for n in answer["tools"]],
                          "note": f"{USE} 로 부르세요."}
            result, more = _result(answer), {"attributes": {**attributes, **tags}}
        self.recorder.add("tool", SEARCH, at, time.monotonic() - begun, tool_args=args, tool_result=result.content[0].text, **more)
        return result

    def _invalid(self, definition: dict, plain: types.CallToolResult | None = None) -> types.CallToolResult:
        """틀린 호출의 응답. 도구 정의의 안쪽 허용값을 모델에 안 넘기는 에이전트가 있어(HolmesGPT), 팩이 정한 대로 이유를 알려 줍니다."""
        if not getattr(self.pack, "clarify_invalid_calls", False):
            return plain or _error("agent_invalid_tool_call")
        shown = strict_schema(definition["parameters"]) if self.strict_tools else definition["parameters"]
        return types.CallToolResult(content=[types.TextContent(type="text", text=invalid_call_feedback(shown, ()))], isError=True)

    def _leaks(self, text: str) -> bool:
        return any(token in text for token in self.credentials)

    @staticmethod
    def _role(context) -> dict:
        """R5 S1: 외부 에이전트가 스스로 붙인 역할 표시(X-Agent-Role). 근거가 아니라 진단용이라 출처를 표시합니다.

        모양이 역할 이름 규칙과 다르면 버립니다. 판정·관문 동작은 바꾸지 않습니다.
        """
        role = context.request.headers.get(ROLE_HEADER, "") if context.request is not None else ""
        return {"agent.role": role, "agent.role_source": "self_reported"} if ROLE_NAME.fullmatch(role) else {}

    def _proxy_call(self, name: str, args: dict, at: datetime, begun: float, role: dict) -> types.CallToolResult:
        """확인 도구와 쓰기. 우리 실행 루프(engine/loop.py)와 같은 순서로 검사하고 기록합니다."""
        definition = self.proxy.builtins.get(name) or self.allowed[name]
        try:
            if next(Draft202012Validator(definition["parameters"]).iter_errors(self.proxy.without_nulls(name, args)), None) is not None:
                raise ValueError
            args = self.proxy.normalize(name, args)
        except ValueError as exc:
            result = self._invalid(definition)
            self.recorder.add("tool", name, at, time.monotonic() - begun, tool_args={} if isinstance(exc, InvalidCall) else args,
                              tool_result=result.content[0].text, error="agent_invalid_tool_call",
                              **({"attributes": role} if role else {}))
            return result
        text, attributes = self.proxy.run(name, args, self.recorder.plan(at), self.recorder.spans)
        self.recorder.add("tool", name, at, time.monotonic() - begun, tool_args=args, tool_result=text,
                          attributes={**attributes, **role})
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)])

    def _graded(self, trace: dict, in_scope: bool) -> dict:
        return _grade(self.task, trace, list(self.allowed.values()), in_scope, held=self.held, observed=self.observed)

    def _outside(self, relay: ModelRelay | None, sealed: bool, memo: set[str] = frozenset()) -> tuple[dict, str]:
        """(우리 밖 도구, 요약). 못 본 모델 호출이 있을 수 있으면 none 이 아니라 unknown 입니다(② 12/19)."""
        if relay is None:
            return {"offered": [], "called": []}, "unknown"
        outside = outside_tools(self.model_calls, [*self.allowed, *(self.proxy.builtins if self.proxy else ()), SUBMIT],
                                self._handoff_names() | memo)
        if outside["called"]:
            return outside, "called"
        # 넘겨받은 에이전트가 중계를 지났는지는 다른 길이 막힌 컨테이너에서만 알 수 있습니다.
        missed = (not self.model_calls or any(
                      c["status"] == 200 and (not c.get("complete") or c.get("error")) for c in self.model_calls)   # 끊기거나 못 읽은 응답
                  or self._handoff_called() and not sealed)
        # shortcut: 업체가 끝 신호 없이 스트림을 정상으로 닫으면 다 본 것으로 침. 실제로 생기면 중계가 끝 신호를 확인하게 할 것.
        return outside, "unknown" if missed else "offered" if outside["offered"] else "none"

    def _confirmed_names(self, record: dict | None) -> set[str]:
        """확인한 도구 중 실행 내내 같은 설명·인자로 모델에 보인 것. 한 번이라도 다르면 인정하지 않습니다(② 12/20)."""
        seen = {}
        for call in self.model_calls if record else ():
            for name, digest in zip(call["offered_tools"], call.get("offered_hashes", ()), strict=False):
                seen.setdefault(name, set()).add(digest)
        return {tool["name"] for tool in record["tools"] if seen.get(tool["name"]) == {definition_hash(tool)}} if record else set()

    def memo_names(self, *, sealed: bool, clean: bool) -> set[str]:
        return self._confirmed_names(self.memo) if sealed and clean is True else set()

    def memo_calls(self, names: set[str]) -> dict[str, int]:
        return dict(Counter(t["name"] for c in self.model_calls for t in c.get("tool_calls", []) if t["name"] in names))

    def _handoff_names(self) -> set[str]:
        return self._confirmed_names(self.handoff)

    def _handoff_called(self) -> list[str]:
        return sorted({t["name"] for c in self.model_calls for t in c.get("tool_calls", [])} & self._handoff_names())

    def _last_submission(self, trace: dict, in_scope: bool) -> dict | None:
        """첫 제출 뒤에 온 마지막 답. 본 판정은 첫 제출 그대로이고, 역할마다 제출하는 에이전트를 알아보려고 따로 채점합니다."""
        if not self.late_answers:
            return None
        answer = self.late_answers[-1]
        graded = self._graded({**trace, "final_answer": answer}, in_scope)
        return {"answer": json.loads(answer), "rule_success": graded["rule_success"],
                "failure_reason": graded["failure_reason"]}

    def _may_submit(self) -> list[dict]:
        """제출하려 했는지 볼 모델 호출. 제출할 수 없는 역할의 호출은 뺍니다.
        공용 토큰 호출은 누구 것인지 몰라, 제출할 수 없는 역할의 제출이 실제로 왔으면 같이 뺍니다."""
        blocked = any(v["kind"] == NON_FINAL_SUBMIT for v in self.role_violations)
        return [c for c in self.model_calls
                if (self.roles[c["role"]]["final"] if c.get("role") else not blocked)]

    def _unsubmitted(self, trace: dict, in_scope: bool) -> dict | None:
        """제출되지 않은 답. 본 판정에는 안 쓰고, 못 푼 것인지 제출만 안 된 것인지 가르려고 따로 채점합니다."""
        calls = self._may_submit()
        if self.answer is not None or not calls:
            return None
        requested = requested_submission(calls)
        source = "requested_submission" if requested is not None else "final_text"
        if requested is None:
            text = (calls[-1].get("text") or "").strip()
            if text.startswith("```") and text.endswith("```"):
                text = text.partition("\n")[2][:-3]
            try:
                value = json.loads(text)
            except (ValueError, RecursionError):
                return None
            wrapped = isinstance(value, dict) and set(value) == {"answer"} and isinstance(value["answer"], dict)
            requested = json.dumps(value if wrapped else {"answer": value}, ensure_ascii=False)
        answer = submitted_answer(requested)
        if answer is None:
            return None
        graded = self._graded({**trace, "final_answer": answer}, in_scope)
        return {"source": source, "answer": json.loads(answer), "rule_success": graded["rule_success"],
                "failure_reason": graded["failure_reason"]}

    def result(self, *, termination_reason: str | None = None, relay: ModelRelay | None = None, sealed: bool = False,
               clean: bool = False) -> dict:
        """sealed: 에이전트가 자료에 닿는 길이 관문뿐임을 부른 쪽이 보장함(격리 컨테이너 + 중계, 또는 우리 루프).
        clean: 실행한 이미지에 팩 흔적이 없음(leak_check). 메모 도구는 둘 다일 때만 인정합니다(② 12/20)."""
        if self.finished is None:
            raise RuntimeError("끝난 시행만 결과를 읽을 수 있습니다.")
        termination_reason = self.env_failure or termination_reason
        outcome_reason = None
        if self.answer is not None:
            run_outcome = "completed"
        elif termination_reason == "timeout_wall_clock":
            run_outcome, outcome_reason = "timeout", termination_reason
        elif termination_reason and (termination_reason.startswith("env_") or termination_reason == "llm_api_429"):
            run_outcome, outcome_reason = "env_error", termination_reason
        elif termination_reason:
            # 로컬 실행기 사유는 JSONL에 보존하고, trace에는 기존의 후보 실행 오류만 기록합니다.
            run_outcome = "agent_error"
            outcome_reason = ("agent_crash" if termination_reason in {"agent_launch_failed", "agent_nonzero_exit"}
                              else termination_reason)
        else:
            run_outcome = "completed"
        trace = contracts.validate("trace", {
            "schema_version": 1, "spans": self.recorder.spans, "final_answer": self.answer,
            "run_outcome": run_outcome, "usage": {},
            "write_intents": self.proxy.intents if self.proxy else [],
            **({"outcome_reason": outcome_reason} if outcome_reason else {}),
        })
        # 대화에 문항을 넣는 시각은 CLI 내부에서 알 수 없어, push 실행 시작을 기준으로 표시합니다.
        end = self.accepted if self.accepted is not None else self.finished
        # P-01은 시행 전에 계산한 문항 범위입니다. 거절한 호출은 실행 진단에 남깁니다.
        in_scope = self.scope == "in_scope"
        memo = self.memo_names(sealed=sealed, clean=clean)
        outside, outside_seen = self._outside(relay, sealed, memo)
        # 고객 주소 서버는 중계로 모델 호출을 다 봤으면 충분하고, 연습 자료는 호스트에서 파일로 읽힐 수 있어 격리까지 필요합니다.
        self.observed = sealed or self.held and outside_seen in {"offered", "none"}
        graded = self._graded(trace, in_scope)
        observed = {}
        if relay is not None:
            usage, cost = relay.usage(self.model_calls)
            asked = requested_submission(self._may_submit()) is not None
            if self.answer is None and asked and not self.submit_received and termination_reason != "timeout_wall_clock":
                # 모델은 제출하려 했지만 게이트웨이에 온 제출이 없음: 에이전트의 권한 설정이나 중단이 막은 것.
                graded["failure_reason"] = "submission_not_delivered"
            if outside["called"]:
                # 우리 밖 도구는 승인·가짜 쓰기를 거치지 않아 비교할 수 없습니다. 오답과 섞지 않는 별도 실패(② 12/18).
                graded.update(rule_success=False, rule_undecidable=False, failure_reason="outside_tool_used")
            observed = {"usage": usage, "cost_krw": cost,
                        "cost_source": "none" if cost is None else "relay_price_table",
                        "model_calls": self.model_calls, "model_rejections": list(self.model_rejections),
                        "outside_tools": outside,
                        "outside_gateway_tools": outside_seen,
                        **({"handoff_tools": {**self.handoff, "called": self._handoff_called()}} if self.handoff else {}),
                        # 메모 내용은 model_calls 의 tool_calls 에 있음. 조회·승인의 근거가 아니라 trace 와 판정기에는 안 넣음
                        **({"memo_tools": {**self.memo, "allowed": sorted(memo),
                                             "calls": sum(self.memo_calls(memo).values())}} if self.memo else {}),
                        "outside_definitions": [d for d in self.definitions.values() if d["name"] in outside["offered"]],
                        "startup_sec": self.model_calls[0]["at_sec"] if self.model_calls else None,
                        "unsubmitted": self._unsubmitted(trace, in_scope),
                        "observation_scope": "gateway_tools_and_relay_models"}
        # 역할 글·도구 이름·답에 시행 토큰이 섞여 들어와도 결과 파일에는 남기지 않습니다. 파생 칸까지 마지막에 한 번에 가립니다.
        return self._redact({
            "trial_id": self.trial_id, **asdict(self.key),
            "output": json.loads(self.answer) if self.answer is not None else None,
            "submission": self.submission, "trace": trace, "usage": None,
            "practice_environment": self.pack.environment, "pack_sha256": self.pack.sha256, "p03_verified": False,
            **({"strict_tools": True} if self.strict_tools else {}),   # 도구 모양이 달라 다른 시행과 바로 비교하지 않음
            "grading_mode": "dev_rules_only", "tool_profile": "fake_writes_and_submit" if self.proxy else "read_only_and_submit",
            "read_only_context_match": in_scope and not self.rejected_calls, "template_scope": self.scope,
            "rejected_calls": list(self.rejected_calls), "observation_scope": "gateway_tools_only",
            "outside_gateway_tools": "unknown", "submission_count": self.submit_received, "cost_krw": None, "cost_source": "none",
            "run_outcome": run_outcome, "outcome_reason": outcome_reason, "termination_reason": termination_reason,
            "time_basis": ("push_start_to_submission" if self.accepted is not None else "push_start_to_end"),
            "elapsed_sec": None if self.started is None else end - self.started,
            **graded, **observed,
            "last_submission": self._last_submission(trace, in_scope),
            **({"roles": self._structure(relay)} if self.roles else {}),
        })

    def _redact(self, value):
        if isinstance(value, str):
            for token in sorted((*self.credentials, *self.model_keys), key=len, reverse=True):   # 겹치는 값은 긴 것부터
                value = value.replace(token, "[REDACTED]")
            return value
        if isinstance(value, dict):
            return {self._redact(k): self._redact(v) for k, v in value.items()}
        return [self._redact(v) for v in value] if isinstance(value, (list, tuple)) else value

    def _structure(self, relay: ModelRelay | None) -> dict:
        """역할 구조 진단(R5 S2). 본 판정·성공률에 쓰지 않습니다.

        *_verified: 실행한 도구 호출 전부·제출이 역할 토큰으로 왔는지. 해당하는 것이 없으면 None. 위반이 없다는 뜻도,
        모델 호출까지 확인했다는 뜻도 아닙니다(위반은 violations, 모델은 model_usage 의 _unverified). 토큰은 "그 역할에 준 토큰을 썼다"까지만 보여 줍니다.
        에이전트가 한 역할의 토큰을 다른 역할에도 쓰면 알 수 없습니다. 역할끼리 부른 연결(edges)은 관문에서 안 보입니다.
        """
        roles = [(s.get("attributes") or {}) for s in self.recorder.spans if s["kind"] == "tool"]
        names = [a["agent.role"] if a.get("agent.role_source") == "credential" else None for a in roles]
        submitted_by = self.submission and self.submission.get("role")
        out = {"declared": list(self.roles), "tool_calls": {name: names.count(name) for name in self.roles},
               "unverified_tool_calls": names.count(None), "submitted_by": submitted_by,
               "tool_calls_verified": None not in names if names else None,
               "submission_verified": submitted_by is not None if self.submission else None,
               "violations": list(self.role_violations), "edges": "unobserved"}
        if relay is not None:
            usage = {}
            for name in (*self.roles, None):
                calls = [c for c in self.model_calls if c.get("role") == name]
                total, cost = relay.usage(calls)
                usage[name or "_unverified"] = {**total, "cost_krw": cost}
            out["model_usage"] = usage
        return out


def request_token(request) -> str | None:
    """요청의 시행 토큰. MCP 는 Bearer, 모델 중계는 Bearer 나 업체별 키 머리글."""
    scheme, separator, token = request.headers.get("authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" and separator else None


def check_roles(roles: list[dict] | None, tools) -> dict[str, dict]:
    """외부 에이전트의 역할 선언. agent_spec.roles 와 같은 칸에서 name·tools·final 만 봅니다(나머지는 무시).

    순서·연결은 관문에서 보이지 않아 검사하지 않습니다. 어느 역할에도 없는 도구는 공용 토큰으로만 부를 수 있습니다.
    """
    if roles is None:
        return {}
    if not isinstance(roles, list) or not 2 <= len(roles) <= 5 or not all(isinstance(r, dict) for r in roles):
        raise ValueError("역할은 2~5개의 목록이어야 합니다.")
    out = {}
    for role in roles:
        name, names, final = role.get("name"), role.get("tools"), role.get("final")
        if not isinstance(name, str) or not ROLE_NAME.fullmatch(name) or name in out:
            raise ValueError(f"역할 이름이 겹치거나 모양이 틀립니다: {name!r}")
        if not isinstance(names, list) or not all(isinstance(t, str) for t in names) or not isinstance(final, bool):
            raise ValueError(f"역할 {name} 에 tools 목록과 final(true/false)이 필요합니다.")
        if unknown := sorted(set(names) - set(tools)):
            raise ValueError(f"역할 {name} 의 도구가 평가 도구에 없습니다: {', '.join(unknown)}")
        out[name] = {"tools": frozenset(names), "final": final}
    if sum(r["final"] for r in out.values()) != 1:
        raise ValueError("제출하는 final 역할은 하나여야 합니다.")
    return out


def check_handoff(handoff: dict | None, tools) -> dict | None:
    """역할끼리 일을 넘기는 에이전트 자체 도구. 사람이 이름·설명·인자를 보고 확인한 기록이며 결과에 그대로 남습니다(② 12/19)."""
    return _check_record(handoff, tools, "넘기기", ("agent_version", "confirmed_by"))


def check_memo(memo: dict | None, tools) -> dict | None:
    """에이전트가 적은 글을 저장하거나 그대로 돌려주기만 하고 빈 채로 시작하는 메모 도구(② 12/20).
    장기 기억·문서 검색·다른 일을 같이 하는 도구는 확인하면 안 됩니다. basis 에 무엇을 보고 확인했는지 적습니다."""
    return _check_record(memo, tools, "메모", ("agent_version", "image_id", "confirmed_by", "basis"))


def _check_record(record: dict | None, tools, label: str, texts: tuple[str, ...]) -> dict | None:
    if record is None:
        return None
    if not isinstance(record, dict) or set(record) != {*texts, "tools"}:
        raise ValueError(f"{label} 도구 확인 기록에는 {'·'.join(texts)}·tools 만 적습니다.")
    if any(not isinstance(record[k], str) or not record[k].strip() for k in texts):
        raise ValueError(f"{label} 도구 확인 기록의 {'·'.join(texts)} 를 채워야 합니다.")
    items = record["tools"]
    if not isinstance(items, list) or not items or any(
            not isinstance(t, dict) or set(t) != {"name", "description", "parameters"} or not isinstance(t["parameters"], dict)
            or any(not isinstance(t[k], str) or not t[k].strip() for k in ("name", "description")) for t in items):
        raise ValueError(f"{label} 도구마다 확인한 name·description·parameters 가 필요합니다.")
    names = [t["name"] for t in items]
    if len(set(names)) != len(names) or any(same_tool(n, own) for n in names for own in (*tools, *BUILTIN_NAMES, SUBMIT)):
        raise ValueError(f"{label} 도구 이름이 겹치거나 평가 도구 이름과 같습니다.")
    return record


def write_proxy(tools: list[dict], task: dict, *, always: bool = False) -> WriteProxy | None:
    """쓰기 도구가 있는 구성에서만(always 면 늘). 확인 도구는 우리 실행 루프처럼 모든 문항에 같은 모양으로 줍니다."""
    names = [tool["name"] for tool in tools if tool["access"] == "write"]
    if not names and not always:
        return None
    return WriteProxy({"tools": tools, "write_tools": names, "runtime": {"answer_tool": True}},
                      task.get("confirmation"), task.get("write_scenario"))


ROLE_HEADER = "x-agent-role"   # R5 S1: 외부 에이전트가 스스로 붙이는 역할 표시 (P-18 역할 이름 규칙과 같음)
ROLE_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
NON_FINAL_SUBMIT = "submit_by_non_final"
HELD_KINDS = frozenset({"info", "exact_writes"})   # 답·쓰기 인자의 정확한 값을 보는 조건


def _grade(task: dict, trace: dict, tools: list[dict], in_scope: bool, *, held: bool = False, observed: bool = True) -> dict:
    writable = any(tool["access"] == "write" for tool in tools)
    context = from_tools(tools, task.get("confirmation"), BUILTIN_NAMES | {SUBMIT} if writable else frozenset())
    # 이 함수에 들어오는 final_answer는 반드시 GatewayAttempt가 확정한 답입니다.
    submitted = trace["final_answer"] is not None
    values, undecided = {}, {}
    for condition in task["conditions"]:
        seq, kind, spec = condition["seq"], condition["kind"], condition["spec"]
        if held and kind in HELD_KINDS:
            values[seq], undecided[seq] = None, "data_not_frozen"
            continue
        try:
            values[seq] = check(kind, spec, trace, **context)[0]
        except RulePolicyRequired as exc:
            if submitted and kind == "info" and exc.code == "answer_key_missing":
                # P-17의 유효 제출에서 필수 키가 빠졌으면 내부 제출처럼 확정 실패입니다.
                values[seq] = False
            else:
                values[seq], undecided[seq] = None, exc.code
        if values[seq] is False and (code := hold(condition, trace, tools, context, held=held, observed=observed)):
            values[seq], undecided[seq] = None, code
        if values[seq] and checks.requires_truth_judge([condition]):
            values[seq], undecided[seq] = None, "truth_judge_required"   # 글 조건만 맞음. 내용이 사실인지는 ②의 판정기 몫
    gates = {c["seq"]: values[c["seq"]] for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"])}
    if not submitted:
        reason = "submission_missing"
    elif not in_scope:
        reason = "out_of_scope"
    elif False in gates.values():
        reason = "rule_failed"   # 자료가 바뀌어도 잘못인 것만 남아 있음. 보류 조건이 있어도 실패(② 12/19)
    elif "data_not_frozen" in (undecided.get(seq) for seq in gates):
        reason = "data_not_frozen"
    elif any(value is None and undecided[seq] != "truth_judge_required" for seq, value in gates.items()):
        reason = "rule_undecidable"
    elif checks.requires_truth_judge(task["conditions"]):
        reason = "truth_judge_required"
    else:
        reason = None
    return {"submitted": submitted, "rule_success": reason is None,
            "rule_undecidable": reason == "rule_undecidable", "failure_reason": reason,
            "conditions": values, "undecided": undecided}


class Gateway:
    """루프백 전용 ASGI 진입점. 인증 토큰을 MCP 세션 헤더와 독립적으로 검사합니다."""

    def __init__(self, pack: ReadOnlyPack, port: int, relay: ModelRelay | None = None, *, strict_tools: bool = False):
        self.pack, self.relay, self.strict_tools = pack, relay, strict_tools
        self.model_url = f"http://127.0.0.1:{port}{PREFIX}"
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.security = TransportSecuritySettings(
            allowed_hosts=[f"127.0.0.1:{port}"], allowed_origins=[f"http://127.0.0.1:{port}"]
        )
        self._managers: dict[str, tuple[StreamableHTTPSessionManager, GatewayAttempt]] = {}

    @asynccontextmanager
    async def open(self, key: TrialKey, *, timeout_sec: float, roles: list[dict] | None = None,
                   handoff: dict | None = None, memo: dict | None = None, pack=None):
        """pack: 시행마다 평가팩이 다를 때만 (작업 큐의 풀이)."""
        pack = pack or self.pack
        if not math.isfinite(timeout_sec) or timeout_sec <= 0:
            raise ValueError("시간 한도는 유한한 양수여야 합니다.")
        if not key.candidate.strip() or key.rep < 1 or key.attempt < 1:
            raise ValueError("후보 이름과 양수 반복·시도 번호가 필요합니다.")
        trial = GatewayAttempt(pack, key, timeout_sec, roles, handoff, self.strict_tools, memo)
        # 짧은 값(로컬 서버의 "EMPTY" 등)은 비밀이 아니고, 가리면 칸 이름이나 답이 바뀝니다. 실제 업체 키는 훨씬 깁니다.
        trial.model_keys = tuple({r.api_key for r in self.relay.routes.values() if len(r.api_key) >= 16}) if self.relay else ()
        server = Server("slotagent-read-only-dev", on_list_tools=trial.list_tools, on_call_tool=trial.call_tool)
        manager = StreamableHTTPSessionManager(server, stateless=True, json_response=True,
                                               security_settings=self.security)
        # 서버를 띄우는 시간은 에이전트 시간이 아니므로 시행 시작 전에 연결합니다.
        trial.data = await asyncio.to_thread(pack.connect, key.task_code, lambda: trial.finished is not None)
        try:
            async with manager.run():
                self._managers.update(dict.fromkeys(trial.credentials, (manager, trial)))
                try:
                    yield trial
                finally:
                    trial.close()
                    for token in trial.credentials:
                        self._managers.pop(token)
        finally:
            await asyncio.to_thread(pack.disconnect, trial.data)

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        to_model = self.relay is not None and request.url.path.startswith("/model/")
        if request.url.path != "/mcp" and not to_model:
            await Response(status_code=404)(scope, receive, send)
            return
        token = request_token(request)
        if token not in self._managers and to_model:
            token = next((v for h in MODEL_KEY_HEADERS if (v := request.headers.get(h)) in self._managers), None)
        found = self._managers.get(token)
        if found is None:
            await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
            return
        manager, trial = found
        if to_model:
            await self.relay(request, send, trial, trial._role_of.get(token))
            return
        await manager.handle_request(scope, receive, send)
