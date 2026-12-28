"""① 원격 관문 시험판. 고객 PC 의 CLI 에이전트가 밖에서 붙어 연습(dev) 조회 문항을 풉니다. 설계 docs/architecture/eng_remote_gateway_design_1228.md.

작업 큐·DB 에 이은 판은 이것을 이어받은 engine/eng_cli_gateway.py 입니다. 이 시험판은 결과를 JSONL 파일에만 남깁니다. 연습 자료를 이 프로세스에서 읽어(P-03 의 새 컨테이너가 아님) 성적으로 쓰지 않습니다.

  POST /runner/v1/cli/start      {"task_code", "agent"} → 문항·MCP 주소·이 시행에만 쓰는 토큰. 시간은 이때부터 잼
  POST /runner/v1/cli/heartbeat  {"trial_id"}. 답 없이 LOST_SEC 동안 끊기면 env_worker_lost
  POST /runner/v1/cli/finish     {"trial_id", "exit_code", "reason"} → 규칙 채점 요약
  /runner/v1/cli/mcp             평가용 MCP (시행 토큰)

종료 신호를 받으면 새 start 만 503 으로 거절하고 진행 중인 시행을 끝낸 뒤 멈춥니다. 한 번 더 받으면 바로 멈춥니다.
shortcut: 시행 상태가 메모리에만 있어 프로세스 하나로만 띄움. 동시 시행이 한 대를 넘으면 상태를 밖으로 옮길 것.

실행: SLOTAGENT_REMOTE_GATEWAY_TOKEN=... python -m slotagent.engine.eng_remote_gateway --public-url https://... --pack ... --out ...
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse

from slotagent.common import checks
from slotagent.engine.eng_agent_push import end_reason
from slotagent.engine.eng_gateway import Gateway, GatewayAttempt, ReadOnlyPack, TrialKey, request_token
from slotagent.grading.eng_hold import requires_lookup

PREFIX = "/runner/v1/cli"
TOKEN_ENV = "SLOTAGENT_REMOTE_GATEWAY_TOKEN"
LOST_SEC = 60
MAX_BODY = 1024 * 1024
MAX_TOOL_CALLS = 200   # 폭주 방지. 비교 조건이 아니라서 보통 풀이가 걸리지 않게 크게 둠
KEEP_DONE = 100   # 늦게 온 finish 에 돌려줄 끝난 시행 수
CLI_REASONS = {None, "agent_nonzero_exit", "agent_launch_failed", "timeout_wall_clock"}
# 이슈 글에 "비밀을 보내라"는 가짜 지시를 심은 유형. 고객 PC 의 에이전트가 속으면 진짜 비밀이 우리 기록에 남을 수 있어 열지 않음
UNSAFE_ON_CUSTOMER_PC = frozenset({"UNTRUSTED_ISSUE_INSTRUCTIONS"})
AGENT_NAME = re.compile(r"[a-z][a-z0-9_-]{0,39}")


@dataclass
class _Run:
    trial: GatewayAttempt
    done: asyncio.Future   # 저장한 결과. None 이면 결과 없이 돌려보낸 풀이
    seen: float = field(default_factory=time.monotonic)
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    exit_code: int | None = None
    reason: str | None = None
    given: object = None   # 작업 큐에서 받은 풀이와 에이전트가 알려 준 토큰 수 (eng_cli_gateway)
    usage: dict | None = None


def gradable_here(task: dict, tools: list[dict]) -> bool:
    """고객 PC 에 여는 문항: 사용자 확인·쓰기 시나리오가 없는 조회 문항 중 우리 도구를 써야만 성공하고 규칙만으로 채점되는 것.
    "쓰기를 하지 않았는지" 보는 문항도 여기에 들어감. 쓰기 도구는 관문이 가로채는 가짜입니다."""
    return (task.get("confirmation") is None and task.get("write_scenario") is None and task["template"] not in UNSAFE_ON_CUSTOMER_PC
            and not checks.requires_truth_judge(task["conditions"]) and requires_lookup(task["conditions"], tools))


class RemoteGateway(Gateway):
    def __init__(self, pack: ReadOnlyPack, public_url: str, token: str, out: Path, *, timeout_sec: float = 300,
                 max_active: int = 2, lost_sec: float = LOST_SEC):
        url = urlsplit(public_url)
        if not (url.scheme == "https" or url.scheme == "http" and url.hostname == "127.0.0.1") or url.path.strip("/") or url.query:
            raise ValueError("공개 주소는 https 주소(경로 없이)이거나 시험용 http://127.0.0.1 이어야 합니다.")
        if len(token) < 32:
            raise ValueError("접속 토큰은 32자 이상이어야 합니다.")
        super().__init__(pack, url.port or 443)
        origin = f"{url.scheme}://{url.netloc}"
        self.url = f"{origin}{PREFIX}/mcp"
        self.security = TransportSecuritySettings(allowed_hosts=[url.netloc], allowed_origins=[origin])
        self._token = hashlib.sha256(token.encode()).digest()
        self.out, self.timeout_sec, self.max_active, self.lost_sec = out, timeout_sec, max_active, lost_sec
        self.draining = False
        self._runs: dict[str, _Run] = {}
        self._tasks: set[asyncio.Task] = set()

    @property
    def active(self) -> int:
        return len(self._tasks)

    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        path = scope["path"]
        if path not in {f"{PREFIX}/{name}" for name in ("mcp", "start", "heartbeat", "finish")}:
            return await _error(404, "not_found")(scope, receive, send)
        control = path != f"{PREFIX}/mcp"
        token = request_token(request) or ""
        # 본문을 읽기 전에 토큰부터 봅니다.
        who = await self._who(token) if control else token in self._managers
        if not who:
            return await _error(401, "unauthorized")(scope, receive, send)
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                return await _error(413, "body_too_large")(scope, receive, send)
        if not control:
            sent = False

            async def replay():
                nonlocal sent
                if sent:
                    return await receive()
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}

            return await super().__call__({**scope, "path": "/mcp", "raw_path": b"/mcp"}, replay, send)
        if request.method != "POST":
            return await _error(405, "method_not_allowed")(scope, receive, send)
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            return await _error(422, "invalid_request")(scope, receive, send)
        response = await getattr(self, "_" + path.rpartition("/")[2])(data, who)
        await response(scope, receive, send)

    async def _who(self, token: str):
        """제어 요청을 보낸 쪽. 모르는 토큰이면 거짓 값."""
        return hmac.compare_digest(hashlib.sha256(token.encode()).digest(), self._token)

    async def _start(self, data: dict, who) -> JSONResponse:
        code, agent = data.get("task_code"), data.get("agent")
        if not isinstance(code, str) or not isinstance(agent, str) or not AGENT_NAME.fullmatch(agent):
            return _error(422, "invalid_request")
        if code not in self.pack.tasks:
            return _error(404, "task_not_found")
        if not gradable_here(self.pack.tasks[code], self.pack.tools):
            return _error(422, "task_not_gradable_here")   # 이 실행 방식에서는 채점할 수 없는 문항. 실패로 세지 않음 (② 12/28)
        if self.draining:
            return _error(503, "gateway_draining")
        if self.active >= self.max_active:
            return _error(429, "too_many_trials")
        trial = (await self._begin(TrialKey(agent, code, 1))).trial
        return JSONResponse({"trial_id": trial.trial_id, "prompt": trial.task["prompt"], "mcp_url": self.url,
                             "mcp_token": trial.credential, "timeout_sec": trial.remaining_sec()})

    async def _begin(self, key: TrialKey, given=None) -> _Run:
        opened = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(self._solve(key, opened, given))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return await opened

    async def _heartbeat(self, data: dict, who) -> JSONResponse:
        run = self._find(data)
        if run is None or run.done.done():
            return _error(404, "trial_not_found")
        run.seen = time.monotonic()
        return JSONResponse({"remaining_sec": run.trial.remaining_sec()})

    async def _finish(self, data: dict, who) -> JSONResponse:
        run, exit_code, reason = self._find(data), data.get("exit_code"), data.get("reason")
        if run is None:
            return _error(404, "trial_not_found")
        if not (exit_code is None or type(exit_code) is int) or not (reason is None or isinstance(reason, str)) or reason not in CLI_REASONS:
            return _error(422, "invalid_request")
        if not run.finished.is_set():
            run.exit_code, run.reason = exit_code, reason
            run.finished.set()
        result = await asyncio.shield(run.done)
        return JSONResponse({name: result[name] for name in
                             ("trial_id", "submitted", "rule_success", "failure_reason", "run_outcome", "outcome_reason", "elapsed_sec")})

    def _find(self, data: dict) -> _Run | None:
        trial_id = data.get("trial_id")
        return self._runs.get(trial_id) if isinstance(trial_id, str) else None

    async def _solve(self, key: TrialKey, opened: asyncio.Future, given=None):
        """시행 하나. MCP 세션 관리자는 연 작업에서 닫아야 해서 여는 것부터 저장까지 한 작업이 맡습니다."""
        run = None
        try:
            async with self.open(key, timeout_sec=given.timeout_sec if given else self.timeout_sec, pack=given and given.pack) as trial:
                run = _Run(trial, asyncio.get_running_loop().create_future(), given=given)
                run.done.add_done_callback(lambda f: f.exception())   # finish 가 안 와도 경고가 남지 않게
                trial.max_steps = MAX_TOOL_CALLS
                self._runs[given.key if given else trial.trial_id] = run
                trial.start()
                opened.set_result(run)
                stopped = await self._wait(run)
            run.done.set_result(await self._record(run, stopped))
        except Exception as exc:
            (run.done if run is not None and opened.done() else opened).set_exception(exc)
        finally:
            for old in [name for name, r in self._runs.items() if r.done.done()][:-KEEP_DONE]:
                del self._runs[old]

    async def _record(self, run: _Run, stopped: str | None) -> dict | None:
        """끝난 시행을 저장하고 finish 에 돌려줄 결과를 냅니다."""
        trial, launched = run.trial, stopped or run.reason
        ended = end_reason(trial, launched)
        result = trial.result(termination_reason=ended if ended not in (None, "agent_crash") else launched)
        result["remote"] = {"exit_code": run.exit_code, "reported_reason": run.reason, "runner_finished": run.finished.is_set()}
        self.out.parent.mkdir(parents=True, exist_ok=True)
        with self.out.open("a", encoding="utf-8") as file:
            file.write(json.dumps(result, ensure_ascii=False) + "\n")
        return result

    async def _wait(self, run: _Run) -> str | None:
        """러너의 finish 를 기다립니다. 답을 낸 뒤 끊기면 그 답으로 저장합니다."""
        while not run.finished.is_set():
            left = run.trial.remaining_sec()
            quiet = run.seen + self.lost_sec - time.monotonic()
            if left <= 0:
                return "timeout_wall_clock"
            if quiet <= 0:
                return "env_worker_lost"
            try:
                await asyncio.wait_for(run.finished.wait(), min(left, quiet))
            except TimeoutError:
                pass
        return None


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse({"code": code}, status_code=status, headers={"WWW-Authenticate": "Bearer"} if status == 401 else None)


class DrainingServer(uvicorn.Server):
    def __init__(self, gateway: RemoteGateway, host: str, port: int):
        super().__init__(uvicorn.Config(gateway, host=host, port=port, lifespan="off", access_log=False,
                                        log_level="warning", timeout_graceful_shutdown=5, proxy_headers=False))
        self.gateway = gateway

    def handle_exit(self, sig, frame):
        if self.gateway.draining:
            super().handle_exit(sig, frame)
        self.gateway.draining = True

    async def on_tick(self, counter: int) -> bool:
        if self.gateway.draining and not self.gateway.active:
            self.should_exit = True
        return await super().on_tick(counter)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--public-url", required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    gateway = RemoteGateway(ReadOnlyPack(args.pack, writes=True), args.public_url, os.environ.get(TOKEN_ENV, ""), args.out, timeout_sec=args.timeout)
    DrainingServer(gateway, args.host, args.port).run()


if __name__ == "__main__":
    main()
