"""① 기존 에이전트에 로컬 평가 MCP를 붙여 읽기 전용 dev 문항을 push합니다.

backend의 Python 환경으로 실행합니다.
  python ../scripts/eng_agent_connect.py --local-dev --candidate local --task DEPLOY_RELEASE_LINK-001
      --out <결과.jsonl> -- <실행 파일> <고정 인자> {mcp_url} {prompt}

로컬 팩 소스와 읽기 전용 dev 규칙 채점을 사용합니다. --pack <문항 파일.json>을 주면 고객이 지정한 MCP 서버와 문항을 씁니다
(파일 모양은 engine/eng_stdio_pack.py). CLI가 실패하거나 제출 없이 끝났을 때
출력 끝부분을 결과 파일에 기록하려면 --capture-cli-output을 추가합니다.

{prompt}는 한 argv 항목 전체를 차지하거나 생략해 stdin으로 받습니다.
어댑터는 SLOTAGENT_MCP_URL과 SLOTAGENT_MCP_TOKEN으로 서버 주소·Bearer 값을 받고
매번 새 대화로 실행해야 합니다. 토큰은 명령 인자나 결과 파일로 전달하지 않습니다.

모델 호출·비용까지 보려면 --model-upstream <업체 API 주소, 버전까지> --model <이름> --model-key-env <키 환경 변수 이름>을 더합니다.
에이전트의 모델 주소를 SLOTAGENT_MODEL_URL(Anthropic·Gemini 자체 방식은 버전을 뺀 SLOTAGENT_MODEL_ROOT), 키를 SLOTAGENT_MODEL_KEY 로 두면 중계가 기록합니다. 실제 키는 에이전트에 주지 않습니다.
에이전트가 정해 둔 환경 변수 이름이 따로 있으면 --agent-env OPENAI_API_BASE={model_url} 처럼 이름만 맞춥니다.
PC의 환경 변수는 실행에 필요한 것(_HOST_ENV)만 넘깁니다. 에이전트에 더 필요한 값은 --agent-env 로 직접 줍니다.
중계는 업체가 실행하는 도구(웹 검색 등)가 든 요청을 거절하므로 에이전트 설정에서 꺼야 합니다.
쓸 수 있는 값: {mcp_url} {mcp_token} {model_url} {model_root} {model_key}

역할이 여러 개인 에이전트는 --roles <역할.json> 을 더하면 역할마다 토큰을 하나씩 더 줍니다: SLOTAGENT_MCP_TOKEN_<역할>,
SLOTAGENT_MODEL_KEY_<역할> (이름은 대문자, 자리 표시는 {mcp_token_<역할>} {model_key_<역할>}). 역할별 MCP 연결에 그 토큰을 쓰면
관문이 그 역할 도구만 보여 주고 누가 불렀는지 기록합니다. 공용 토큰으로 온 호출은 "미확인"입니다.

--container-image <이미지> 를 주면 CLI 를 저장소·평가팩이 안 보이는 컨테이너에서 실행합니다(eng_agent_container.py).
설정 파일은 --container-file 로 넣고 명령에서는 /agent/<파일 이름> 으로 적습니다. 인터넷이 막히므로 모델 중계가 필요합니다.
안 주면 호스트에서 바로 실행해 CLI 가 팩의 정답을 읽을 수 있습니다. 결과의 isolation 이 none 이고 비교·순위에 쓰지 않습니다.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
from contextlib import asynccontextmanager, nullcontext, suppress
from decimal import Decimal
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx2
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]

from eng_agent_container import AgentContainer, ContainerError, reserved_env  # noqa: E402
from eng_image_check import check_image  # noqa: E402

from slotagent.common.llm import Price  # noqa: E402
from slotagent.engine.eng_gateway import _READ_INVENTORY, Gateway, ReadOnlyPack, TrialKey, check_handoff, check_roles  # noqa: E402
from slotagent.engine.eng_model_relay import ModelRelay  # noqa: E402
from slotagent.engine.eng_stdio import _WindowsJob  # noqa: E402
from slotagent.engine.eng_stdio_pack import StdioPack  # noqa: E402
from slotagent.engine.loop import Dependencies, ToolEnvironmentError, run_agent  # noqa: E402
from slotagent.engine.write_proxy import SUBMIT, ToolExecutionError  # noqa: E402
from slotagent.grading.eng_rules import submitted_seq  # noqa: E402

PACK = ROOT / "packs/it_ops/v0.4-rebuild-dev8-review4"
_SHELLS = {"cmd", "command", "powershell", "pwsh", "sh", "dash", "bash", "zsh", "fish", "wsl", "busybox"}
_CLI_TAIL_BYTES = 4096
_SECRET_ENV_NAME = re.compile(r"API_KEY|ACCESS_KEY|PRIVATE_KEY|TOKEN|PASSWORD|PASSWD|SECRET|AUTH|CREDENTIAL|COOKIE|DSN|DATABASE_URL")
# 프로그램을 띄우는 데 필요한 것만. 나머지(DB 주소·API 키 등)는 이름을 몰라도 넘어가지 않습니다.
_HOST_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME", "HOMEDRIVE",
             "HOMEPATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "LANG", "LC_ALL",
             "CODEX_HOME", "CLAUDE_CONFIG_DIR"}   # 뒤 둘은 CLI 설정 폴더 위치


def push_args(template: list[str], prompt: str, url: str, *, container: bool = False) -> tuple[list[str], bytes | None]:
    if not template or "{" in template[0] or "}" in template[0]:
        raise ValueError("고정된 실행 파일을 지정해야 합니다.")
    # 컨테이너 안의 실행 파일은 여기서 찾을 수 없어 이름만 봅니다.
    exe = template[0] if container else shutil.which(template[0])
    if exe is None:
        raise ValueError("실행 파일을 찾을 수 없습니다.")
    path = PurePosixPath(exe) if container else Path(exe).resolve()
    if path.stem.lower() in _SHELLS or (not container and os.name == "nt" and path.suffix.lower() != ".exe"):
        raise ValueError("셸이나 배치 파일 대신 실행 파일을 직접 지정해야 합니다.")
    if template.count("{prompt}") > 1 or any("{prompt}" in arg and arg != "{prompt}" for arg in template):
        raise ValueError("{prompt}는 한 argv 항목 전체로 한 번만 사용할 수 있습니다.")
    stdin = None if "{prompt}" in template else (prompt + "\n").encode("utf-8")
    return [str(path), *(prompt if arg == "{prompt}" else arg.replace("{mcp_url}", url) for arg in template[1:])], stdin


@asynccontextmanager
async def local_gateway(pack: ReadOnlyPack, relay: ModelRelay | None = None, *, strict_tools: bool = False):
    # 포트를 먼저 묶어 할당과 실제 실행 사이에 다른 프로세스가 가져가지 못하게 합니다.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        gateway = Gateway(pack, port, relay, strict_tools=strict_tools)
        server = uvicorn.Server(uvicorn.Config(
            gateway, host="127.0.0.1", port=port, lifespan="off", access_log=False, log_level="error",
            timeout_graceful_shutdown=3, proxy_headers=False,
        ))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(5):
                while not server.started and not task.done():
                    await asyncio.sleep(0.01)
            if not server.started:
                await task
                raise RuntimeError("로컬 MCP 게이트웨이를 시작하지 못했습니다.")
            yield gateway
        finally:
            server.should_exit = True
            await task


async def _read_tail(stream, tail: bytearray, limit: int):
    while chunk := await stream.read(_CLI_TAIL_BYTES):
        tail.extend(chunk)
        del tail[:-limit]


def _redact_tail(data: bytes, secrets: set[bytes]) -> str:
    # 출력 경계는 원본 바이트 위치로 고정합니다. 앞쪽 여유분은 경계를 걸친 인증값을 찾는 데만 씁니다.
    start = max(0, len(data) - _CLI_TAIL_BYTES)
    matches = []
    for secret in secrets:
        offset = max(0, start - len(secret) + 1)
        while (found := data.find(secret, offset)) != -1:
            matches.append((max(start, found), found + len(secret)))
            offset = found + 1

    tail = bytearray()
    cursor = start
    for left, right in sorted(matches):
        if left >= cursor:
            tail.extend(data[cursor:left])
            tail.extend(b"[REDACTED]")
        cursor = max(cursor, right)
    tail.extend(data[cursor:])
    return tail[-_CLI_TAIL_BYTES:].decode("utf-8", errors="replace")


async def _wait_cli(process, stdin: bytes | None):
    if process.stdin is not None:
        try:
            process.stdin.write(stdin)
            await process.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            process.stdin.close()
    await process.wait()


async def _push(trial, command, stdin, url, *, capture_cli_output: bool, model_url: str | None = None,
                hide_env: str | None = None, agent_env: dict[str, str] | None = None,
                container: AgentContainer | None = None) -> tuple[str | None, dict]:
    # DOCKER_* 는 docker CLI 자신이 씁니다. 컨테이너 안으로는 아래 names 만 들어갑니다.
    env = {**{name: value for name, value in os.environ.items()
              if name.upper() in _HOST_ENV or container is not None and name.upper().startswith("DOCKER_")},
           "SLOTAGENT_MCP_URL": url, "SLOTAGENT_MCP_TOKEN": trial.credential,
           **{f"SLOTAGENT_MCP_TOKEN_{role.upper()}": token for role, token in trial.role_credentials.items()}}
    for name in [n for n in env if hide_env and n.upper() == hide_env.upper()]:   # 윈도우는 이름의 대소문자를 안 가림
        del env[name]
    if model_url is not None:
        env.update(SLOTAGENT_MODEL_URL=model_url, SLOTAGENT_MODEL_ROOT=model_url.removesuffix("/v1"),
                   SLOTAGENT_MODEL_KEY=trial.credential,
                   **{f"SLOTAGENT_MODEL_KEY_{role.upper()}": token for role, token in trial.role_credentials.items()})
    values = {f"{{{name.removeprefix('SLOTAGENT_').lower()}}}": value for name, value in env.items()
              if name.startswith(("SLOTAGENT_MCP_", "SLOTAGENT_MODEL_"))}
    for name, value in (agent_env or {}).items():
        for mark, actual in values.items():
            value = value.replace(mark, actual)
        env[name] = value
    container_name = None
    if container is not None:
        given = {name.upper() for name in (agent_env or {})}
        names = [name for name in env if name.startswith(("SLOTAGENT_MCP_", "SLOTAGENT_MODEL_")) or name.upper() in given]
        command, container_name = container.wrap(command, names, stdin=stdin is not None)
    secrets = {value.encode() for name, value in (*os.environ.items(), *env.items())
               if value and (_SECRET_ENV_NAME.search(name.upper()) or hide_env and name.upper() == hide_env.upper())} if capture_cli_output else set()
    tail_limit = _CLI_TAIL_BYTES + max(map(len, secrets), default=0)
    tails = {"stdout_tail": bytearray(), "stderr_tail": bytearray()}
    readers = []
    redirect = subprocess.PIPE if capture_cli_output else subprocess.DEVNULL
    windows = os.name == "nt"
    job = None
    process = None
    launch_error = None
    trial.start()
    try:
        if windows:
            job = _WindowsJob()
        process = await asyncio.create_subprocess_exec(
            *command, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=redirect, stderr=redirect, env=env,
            creationflags=(subprocess.CREATE_NO_WINDOW | 0x4) if windows else 0,
            start_new_session=not windows,
        )
        if job is not None:
            # stdio 실행과 같은 Job에, 새 프로세스가 자식을 만들기 전에 등록합니다.
            native = process._transport.get_extra_info("subprocess")
            job.assign(native)
            job.resume(native)
        if capture_cli_output:
            readers = [asyncio.create_task(_read_tail(stream, tail, tail_limit))
                       for stream, tail in zip((process.stdout, process.stderr), tails.values(), strict=True)]
        await asyncio.wait_for(_wait_cli(process, stdin), timeout=trial.remaining_sec())
        reason = None if process.returncode == 0 else "agent_nonzero_exit"
        if container is not None and process.returncode in (125, 126, 127):   # docker 가 실행 파일을 못 띄움
            reason = "agent_launch_failed"
    except TimeoutError:
        reason = "timeout_wall_clock"
    except OSError as exc:
        reason = "agent_launch_failed"
        launch_error = {"errno": exc.errno, "winerror": getattr(exc, "winerror", None)}
    finally:
        trial.close()
        if job is not None:
            job.close()
        if process is not None:
            if windows and process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            if not windows:
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
            if readers:
                try:
                    async with asyncio.timeout(1):
                        await asyncio.gather(*readers)
                except TimeoutError:
                    # 분리된 자식이 출력 파이프를 계속 열고 있어도 시행을 끝냅니다.
                    for fd in (1, 2):
                        pipe = process._transport.get_pipe_transport(fd)
                        if pipe is not None:
                            pipe.close()
            await process.wait()
        if container_name is not None:
            await asyncio.to_thread(container.remove, container_name)

    diagnostics = {"exit_code": process.returncode if process is not None else None}
    if launch_error is not None:
        diagnostics["launch_error"] = launch_error
    if capture_cli_output and (reason is not None or trial.answer is None):
        for name, tail in tails.items():
            diagnostics[name] = _redact_tail(bytes(tail), secrets)
    return reason, diagnostics


async def run_push(gateway: Gateway, key: TrialKey, template: list[str], timeout_sec: float,
                   *, capture_cli_output: bool = False, hide_env: str | None = None,
                   agent_env: dict[str, str] | None = None, roles: list[dict] | None = None,
                   container: AgentContainer | None = None, handoff: dict | None = None) -> dict:
    task = gateway.pack.task(key.task_code)
    command, stdin = push_args(template, task["prompt"], gateway.url, container=container is not None)
    if container is not None and (bad := [name for name in (agent_env or {}) if reserved_env(name)]):
        raise ValueError(f"컨테이너 실행에서 쓸 수 없는 환경 변수 이름입니다: {', '.join(bad)}")
    if gateway.relay is None and any("{model_" in value for value in (agent_env or {}).values()):
        raise ValueError("{model_*} 값은 모델 중계를 켰을 때만 쓸 수 있습니다.")
    async with gateway.open(key, timeout_sec=timeout_sec, roles=roles, handoff=handoff) as trial:
        reason, diagnostics = await _push(trial, command, stdin, gateway.url, capture_cli_output=capture_cli_output,
                                          model_url=gateway.model_url if gateway.relay else None, hide_env=hide_env,
                                          agent_env=agent_env, container=container)
        return {**trial.result(termination_reason=reason, relay=gateway.relay,
                               sealed=container is not None and gateway.relay is not None), "cli_diagnostics": diagnostics,
                "isolation": container.evidence if container is not None else {"kind": "none"}}


class _GatewayModel:
    def __init__(self, model, names):
        self.model, self.names, self.is_fake = model, names, model.is_fake

    def chat(self, **request):
        request["tools"] = [tool for tool in request["tools"] if tool["function"]["name"] in self.names]
        return self.model.chat(**request)


async def run_baseline(gateway: Gateway, key: TrialKey, snapshot: dict, seed: int, model, prereg: dict) -> dict:
    """기준형 A의 루프를 로컬 읽기·제출 도구 구성으로 실행합니다."""
    if any(tool["access"] == "write" for tool in gateway.pack.tools):
        raise ValueError("기준형 비교는 조회 구성만 지원합니다.")
    if gateway.strict_tools:
        raise ValueError("기준형은 원래 도구 모양으로만 실행합니다.")
    timeout = snapshot["runtime"]["timeout_sec"]
    async with gateway.open(key, timeout_sec=timeout) as trial:
        async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {trial.credential}"},
                                     trust_env=False) as http:
            async with streamable_http_client(gateway.url, http_client=http) as streams:
                async with ClientSession(*streams) as client:
                    await client.initialize()
                    advertised = {tool.name for tool in (await client.list_tools()).tools}
                    if advertised != set(trial.allowed) | {SUBMIT}:
                        raise RuntimeError("기준형과 게이트웨이의 도구 목록이 다릅니다.")
                    loop = asyncio.get_running_loop()

                    def call(name, arguments, seconds=None):
                        remaining = trial.remaining_sec()
                        if seconds is not None:
                            remaining = min(remaining, seconds)
                        if remaining <= 0:
                            raise TimeoutError
                        future = asyncio.run_coroutine_threadsafe(client.call_tool(name, arguments), loop)
                        try:
                            return future.result(timeout=remaining)
                        except TimeoutError:
                            future.cancel()
                            raise

                    def read_via_gateway(name, arguments, seconds):
                        result = call(name, arguments, seconds)
                        if result.is_error:
                            raise ToolExecutionError(result.content[0].text)
                        return result.content[0].text

                    def solve():
                        snap = copy.deepcopy(snapshot)
                        snap["tools"] = list(trial.allowed.values())
                        snap["write_tools"] = []
                        deps = Dependencies(_GatewayModel(model, advertised), read_via_gateway)
                        trace = run_agent(snap, trial.task["prompt"], seed, deps, prereg=prereg).trace
                        # 루프 내장 도구나 정의 없는 호출도 게이트웨이와 같은 실행 진단에 남깁니다.
                        trial.rejected_calls.extend(
                            {"name": span["name"], "reason": "tool_not_allowed"}
                            for span in trace["spans"]
                            if span["kind"] == "tool" and span["name"] not in advertised
                            and trial.credential not in span["name"]
                        )
                        if trace["run_outcome"] != "completed":
                            return trace["outcome_reason"]
                        if trace["final_answer"] and submitted_seq(trace, trace["final_answer"]):
                            result = call(SUBMIT, {"answer": json.loads(trace["final_answer"])})
                            if result.is_error:
                                if json.loads(result.content[0].text).get("error") == "attempt_expired":
                                    return "timeout_wall_clock"
                                raise ToolEnvironmentError()
                        return None

                    trial.start()
                    try:
                        reason = await asyncio.to_thread(solve)
                    except TimeoutError:
                        reason = "timeout_wall_clock"
                    except ToolEnvironmentError as exc:
                        reason = exc.reason
                    finally:
                        trial.close()
        result = trial.result(termination_reason=reason, sealed=True)   # 우리 루프는 관문 도구만 부름
        # 외부 CLI의 프로세스 기동 시간과 달리 기준형은 연결 준비 뒤 실행을 잽니다.
        result["time_basis"] = "baseline_start_to_submission" if result["submitted"] else "baseline_start_to_end"
        return result


async def _main(args):
    # 한 결과 파일은 같은 비교입니다. 도구 모양이 다른 시행이 섞이면 차이가 에이전트 탓인지 알 수 없습니다.
    if args.out.exists() and any(json.loads(line).get("strict_tools", False) != args.strict_tools
                                 for line in args.out.read_text(encoding="utf-8").splitlines() if line.strip()):
        raise ValueError("--strict-tools 설정이 다른 시행이 든 결과 파일입니다. 비교할 에이전트는 모두 켜거나 모두 끄세요.")
    pack = StdioPack(args.pack) if args.pack else ReadOnlyPack(PACK.with_name(args.pack_version), writes=args.writes)
    codes = list(dict.fromkeys(args.task))
    if pending := [code for code in codes if code in getattr(pack, "always_pending", ())]:
        print(f"경고: 주소 서버라 정확한 값 조건을 판정하지 않아 맞게 풀어도 보류(data_not_frozen)되는 문항. 성공률을 내지 마세요: {', '.join(pending)}",
              file=sys.stderr)
    for code in codes:
        push_args(args.command, pack.task(code)["prompt"], "http://127.0.0.1/mcp",
                  container=args.container_image is not None)
    roles = json.loads(args.roles.read_text(encoding="utf-8")) if args.roles else None
    check_roles(roles, {tool["name"] for tool in pack.tools})   # 시행을 시작하기 전에 거절
    handoff = json.loads(args.handoff_tools.read_text(encoding="utf-8")) if args.handoff_tools else None
    check_handoff(handoff, {tool["name"] for tool in pack.tools})
    relay = None
    if args.model_upstream:
        price = Price(*args.price_krw_per_1k) if args.price_krw_per_1k else None
        relay = ModelRelay(args.model_upstream, os.environ[args.model_key_env], args.model, price=price)
    if args.container_image is None:
        print("경고: 격리 없이 실행합니다. CLI 가 평가팩의 정답을 읽을 수 있어 연결 확인용으로만 쓰세요(--container-image).",
              file=sys.stderr)
    leak = await asyncio.to_thread(check_image, args.container_image, args.container_file) if args.container_image else None
    if leak and not leak["clean"]:
        print(f"경고: 이미지나 설정 파일에서 평가팩 흔적 {leak['found_files']}개, 못 읽은 압축 파일 {leak['unread_files']}개를 찾았습니다. "
              "이 시행은 순위에 넣지 마세요(결과의 isolation.leak_check).", file=sys.stderr)
    async with local_gateway(pack, relay, strict_tools=args.strict_tools) as gateway:
        with (AgentContainer(args.container_image, urlsplit(gateway.url).port, args.container_file) if args.container_image
              else nullcontext()) as container, args.out.open("a", encoding="utf-8") as out:
            if container is not None:
                if container.image_id != leak["image_id"]:
                    raise ValueError("검사한 이미지와 실행할 이미지가 다릅니다.")
                container.evidence["leak_check"] = leak
            for code in codes:
                for rep in range(1, args.reps + 1):
                    row = await run_push(gateway, TrialKey(args.candidate, code, rep), args.command, args.timeout,
                                         capture_cli_output=args.capture_cli_output, hide_env=args.model_key_env,
                                         agent_env=dict(item.split("=", 1) for item in args.agent_env), roles=roles,
                                         container=container, handoff=handoff)
                    out.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                    out.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-dev", action="store_true", required=True, help="로컬 소스 기반 dev 점검을 실행")
    parser.add_argument("--capture-cli-output", action="store_true", help="실패·미제출 시 stdout·stderr 끝부분을 JSONL에 기록")
    parser.add_argument("--candidate", required=True)
    parser.add_argument("--task", action="append", required=True, help="문항 code. 여러 번 지정 가능")
    parser.add_argument("--pack", type=Path, help="고객 문항 파일. 없으면 우리 조회 문항")
    parser.add_argument("--pack-version", choices=list(_READ_INVENTORY), default=PACK.name,
                        help="우리 평가팩 버전. 기본 팩은 대부분 쓰기 문항이라 --writes 와 같이 씀. v0.3 은 held 와 자료가 겹쳐 내부 재확인용")
    parser.add_argument("--writes", action="store_true", help="우리 dev 쓰기 문항도 엶. 쓰기는 가로채고 보내지 않음")
    parser.add_argument("--reps", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model-upstream", help="모델 호출을 중계할 업체 주소 (예: https://api.openai.com/v1)")
    parser.add_argument("--model", help="중계가 허용할 모델 이름")
    parser.add_argument("--model-key-env", help="실제 모델 키가 든 환경 변수 이름. 에이전트에는 전달하지 않음")
    parser.add_argument("--price-krw-per-1k", type=Decimal, nargs=2, metavar=("IN", "OUT"))
    parser.add_argument("--agent-env", action="append", default=[], metavar="이름=값", help="에이전트가 쓰는 환경 변수 이름에 연결 값을 넣음")
    parser.add_argument("--roles", type=Path, help="역할 목록 JSON(agent_spec.roles 와 같은 칸, name·tools·final 만 봄). 역할마다 다른 토큰을 줌")
    parser.add_argument("--handoff-tools", type=Path, help="사람이 확인한 넘기기 도구 JSON {agent_version, confirmed_by, "
                        "tools: [{name, description, parameters}]}. 이름이 정확히 같은 것만 우리 밖 도구 실패에서 뺌")
    parser.add_argument("--strict-tools", action="store_true", help="도구를 OpenAI strict 형식으로 보내는 에이전트용. "
                        "strict 로 못 적는 칸은 JSON 글로 받음. 비교할 에이전트는 모두 켜거나 모두 끌 것")
    parser.add_argument("--container-image", help="CLI 를 이 이미지의 격리 컨테이너에서 실행 (미리 받아 둔 이미지)")
    parser.add_argument("--container-file", type=Path, action="append", default=[], metavar="파일",
                        help="컨테이너의 /agent/<파일 이름> 에 읽기 전용으로 넣을 설정 파일. 저장소 안의 파일은 거절")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.command[:1] == ["--"]:
        args.command.pop(0)
    if args.model_upstream and (not args.model or not os.environ.get(args.model_key_env or "")):
        parser.error("--model-upstream 에는 --model 과 값이 있는 --model-key-env 가 필요합니다.")
    if any(not item.partition("=")[0] or "=" not in item for item in args.agent_env):
        parser.error("--agent-env 는 이름=값 모양이어야 합니다.")
    if args.handoff_tools and not args.model_upstream:
        parser.error("--handoff-tools 는 --model-upstream(모델 중계)과 같이 씁니다.")
    if args.container_file and not args.container_image:
        parser.error("--container-file 은 --container-image 와 같이 씁니다.")
    if args.container_image and not args.model_upstream:
        parser.error("--container-image 는 인터넷을 막으므로 --model-upstream(모델 중계)이 필요합니다.")
    if args.reps < 1:
        parser.error("--reps는 양수여야 합니다.")
    try:
        asyncio.run(_main(args))
    except ToolEnvironmentError as exc:
        parser.exit(1, f"자료 서버를 시작하지 못했습니다: {exc.detail or exc.reason}\n")
    except ContainerError as exc:
        parser.exit(1, f"격리 컨테이너를 준비하지 못했습니다: {exc}\n")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
