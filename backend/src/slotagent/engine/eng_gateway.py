"""① 로컬 push 평가용 읽기 전용 MCP 게이트웨이. 시행과 MCP 세션의 수명을 분리합니다."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import math
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from mcp import types
from mcp.server import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import Response

from slotagent.common import checks, contracts
from slotagent.engine.loop import submitted_answer
from slotagent.engine.tracing import Recorder, storable_args
from slotagent.engine.write_proxy import SUBMIT, SUBMIT_TOOL
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import RulePolicyRequired, check

# agent_connect_1214/dev_inventory.json의 정렬한 53개 코드를 줄바꿈으로 이은 해시입니다.
_DEV_INVENTORY_SHA = "beeceda5e9c0e7f0fd21ff7dc9fc8ba3224b646efd6d56c263a7f5a366c7887a"


class ReadOnlyPack:
    def __init__(self, root: Path):
        self.root = root
        pack = json.loads((root / "pack.json").read_text(encoding="utf-8"))
        if pack["pack_version"]["version"] != "v0.3-grader020-review5":
            raise ValueError("검증한 평가팩은 v0.3-grader020-review5입니다.")
        dev = {t["code"]: t for t in pack["templates"] if t["split"] == "dev"}
        self.tasks = {
            t["code"]: t for t in pack["tasks"]
            if t["template"] in dev and t.get("confirmation") is None and t.get("write_scenario") is None
            and all(c["kind"] != "exact_writes" for c in t["conditions"])
        }
        if hashlib.sha256("\n".join(sorted(self.tasks)).encode()).hexdigest() != _DEV_INVENTORY_SHA:
            raise ValueError("읽기 전용 dev 문항 목록이 검증한 53개와 다릅니다.")
        manifest = json.loads((root / "practice/servers.json").read_text(encoding="utf-8"))
        self.tools = [tool for tool in manifest["tools"] if tool["access"] == "read"]
        self.scopes = checks.template_scope(self.tools, dev.values())
        spec = importlib.util.spec_from_file_location("eng_gateway_practice", root / "practice/server.py")
        if spec is None or spec.loader is None:
            raise ValueError("평가팩 연습 서버를 읽을 수 없습니다.")
        self.server = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.server)

    def task(self, code: str) -> dict:
        task = self.tasks.get(code)
        if task is None:
            raise ValueError("검증된 읽기 전용 dev 문항만 실행할 수 있습니다.")
        return task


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
    def __init__(self, pack: ReadOnlyPack, key: TrialKey, timeout_sec: float):
        self.trial_id = uuid4().hex
        self.key = key
        self.task = pack.task(key.task_code)
        self.data = pack.server.PackData(key.task_code, pack.root)
        self.call_result = pack.server.call_result
        self.allowed = {tool["name"]: tool for tool in pack.tools}
        if self.allowed != {name: tool for name, tool in self.data.tools.items() if tool["access"] == "read"}:
            raise ValueError("게이트웨이 구성 이후 팩의 조회 도구 정의가 바뀌었습니다.")
        self.scope = pack.scopes[self.task["template"]]
        self.credential = secrets.token_urlsafe(32)
        self.timeout_sec = timeout_sec
        self.started = None
        self.accepted = None
        self.finished = None
        self.answer = None
        self.submission = None
        self.recorder = Recorder(seed=0)
        self.rejected_calls = []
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

    async def list_tools(self, _context, _params):
        tools = [
            types.Tool(
                name=tool["name"], description=tool["description"], inputSchema=tool["parameters"],
                annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False),
            ) for tool in self.allowed.values()
        ]
        tools.append(types.Tool(
            name=SUBMIT, description=SUBMIT_TOOL["description"], inputSchema=SUBMIT_TOOL["parameters"]
        ))
        return types.ListToolsResult(tools=tools)

    async def call_tool(self, context, params):
        name, args = params.name, params.arguments or {}
        # 읽기 중 들어온 제출은 대기합니다. 확정 이후에는 어떤 업무 호출도 실행하지 않습니다.
        async with self.lock:
            now = time.monotonic()
            if self.finished is not None or self.accepted is not None:
                return _error("attempt_closed")
            if self.started is None:
                return _error("attempt_not_started")
            if now - self.started >= self.timeout_sec:
                return _error("attempt_expired")
            if not storable_args(args):
                return _error("invalid_tool_arguments")
            if self.credential in (name + json.dumps(args, ensure_ascii=False)):
                return _error("credential_in_tool_call")
            at = datetime.now(UTC)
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
                                   "accepted_at": datetime.now(UTC).isoformat()}
                return _result({"accepted": True})
            if name not in self.allowed:
                self.rejected_calls.append({"name": name, "reason": "tool_not_allowed"})
                return _error("tool_not_allowed")
            # PackData의 동기 호출은 동결된 로컬 자료만 읽으므로 호출 도중 제어를 넘기지 않습니다.
            result = self.call_result(self.data, name, args)
            tool_result = result.content[0].text
            fields = {"tool_args": args, "tool_result": tool_result}
            if result.is_error:
                code = json.loads(tool_result)["error"]
                fields["error"] = "agent_invalid_tool_call" if code == "invalid_tool_arguments" else "tool_error"
            self.recorder.add("tool", name, at, time.monotonic() - now, **fields)
            return result

    def result(self, *, termination_reason: str | None = None) -> dict:
        if self.finished is None:
            raise RuntimeError("끝난 시행만 결과를 읽을 수 있습니다.")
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
            "run_outcome": run_outcome, "usage": {}, "write_intents": [],
            **({"outcome_reason": outcome_reason} if outcome_reason else {}),
        })
        # 대화에 문항을 넣는 시각은 CLI 내부에서 알 수 없어, push 실행 시작을 기준으로 표시합니다.
        end = self.accepted if self.accepted is not None else self.finished
        # P-01은 시행 전에 계산한 문항 범위입니다. 거절한 호출은 실행 진단에 남깁니다.
        in_scope = self.scope == "in_scope"
        return {
            "trial_id": self.trial_id, **asdict(self.key),
            "output": json.loads(self.answer) if self.answer is not None else None,
            "submission": self.submission, "trace": trace, "usage": None,
            "practice_environment": "local_pack_source", "p03_verified": False,
            "grading_mode": "dev_rules_only", "tool_profile": "read_only_and_submit",
            "read_only_context_match": in_scope and not self.rejected_calls, "template_scope": self.scope,
            "rejected_calls": list(self.rejected_calls), "observation_scope": "gateway_tools_only",
            "outside_gateway_tools": "unknown", "cost_krw": None, "cost_source": "none",
            "run_outcome": run_outcome, "outcome_reason": outcome_reason, "termination_reason": termination_reason,
            "time_basis": ("push_start_to_submission" if self.accepted is not None else "push_start_to_end"),
            "elapsed_sec": None if self.started is None else end - self.started,
            **_grade(self.task, trace, list(self.allowed.values()), in_scope),
        }


def _grade(task: dict, trace: dict, tools: list[dict], in_scope: bool) -> dict:
    context = from_tools(tools, None, builtins=frozenset())
    # 이 함수에 들어오는 final_answer는 반드시 GatewayAttempt가 확정한 답입니다.
    submitted = trace["final_answer"] is not None
    values, undecided = {}, {}
    for condition in task["conditions"]:
        seq, kind, spec = condition["seq"], condition["kind"], condition["spec"]
        try:
            values[seq] = check(kind, spec, trace, **context)[0]
        except RulePolicyRequired as exc:
            if submitted and kind == "info" and exc.code == "answer_key_missing":
                # P-17의 유효 제출에서 필수 키가 빠졌으면 내부 제출처럼 확정 실패입니다.
                values[seq] = False
            else:
                values[seq], undecided[seq] = None, exc.code
    gates = [values[c["seq"]] for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"])]
    if not submitted:
        reason = "submission_missing"
    elif not in_scope:
        reason = "out_of_scope"
    elif False in gates:
        reason = "rule_failed"
    elif None in gates:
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

    def __init__(self, pack: ReadOnlyPack, port: int):
        self.pack = pack
        self.url = f"http://127.0.0.1:{port}/mcp"
        self.security = TransportSecuritySettings(
            allowed_hosts=[f"127.0.0.1:{port}"], allowed_origins=[f"http://127.0.0.1:{port}"]
        )
        self._managers: dict[str, StreamableHTTPSessionManager] = {}

    @asynccontextmanager
    async def open(self, key: TrialKey, *, timeout_sec: float):
        if not math.isfinite(timeout_sec) or timeout_sec <= 0:
            raise ValueError("시간 한도는 유한한 양수여야 합니다.")
        if not key.candidate.strip() or key.rep < 1 or key.attempt < 1:
            raise ValueError("후보 이름과 양수 반복·시도 번호가 필요합니다.")
        trial = GatewayAttempt(self.pack, key, timeout_sec)
        server = Server("slotagent-read-only-dev", on_list_tools=trial.list_tools, on_call_tool=trial.call_tool)
        manager = StreamableHTTPSessionManager(server, stateless=True, json_response=True,
                                               security_settings=self.security)
        async with manager.run():
            self._managers[trial.credential] = manager
            try:
                yield trial
            finally:
                trial.close()
                self._managers.pop(trial.credential)

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        if request.url.path != "/mcp":
            await Response(status_code=404)(scope, receive, send)
            return
        scheme, separator, credential = request.headers.get("authorization", "").partition(" ")
        manager = self._managers.get(credential) if scheme.lower() == "bearer" and separator else None
        if manager is None:
            await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(scope, receive, send)
            return
        await manager.handle_request(scope, receive, send)
