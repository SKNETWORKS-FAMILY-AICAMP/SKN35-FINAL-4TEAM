"""① 외부 에이전트 CLI 하나를 관문에 붙여 실행합니다. 명령(scripts/eng_agent_connect.py)과 워커(eng_external.py)가 같이 씁니다."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import signal
import socket
import subprocess
from collections.abc import Collection
from contextlib import asynccontextmanager, suppress
from pathlib import Path, PurePosixPath

import uvicorn

from slotagent.engine.eng_agent_container import AgentContainer, reserved_env
from slotagent.engine.eng_gateway import Gateway, ReadOnlyPack, TrialKey
from slotagent.engine.eng_model_relay import ModelRelay
from slotagent.engine.eng_stdio import _WindowsJob
from slotagent.engine.loop import RunCancelled

_CANCEL_POLL_SEC = 5.0   # 실행 중 취소·임대 상실을 보는 간격
_SHELLS = {"cmd", "command", "powershell", "pwsh", "sh", "dash", "bash", "zsh", "fish", "wsl", "busybox"}
_CLI_TAIL_BYTES = 4096
_ANSWER_BYTES = 64 * 1024   # 글로 답하는 에이전트의 표준 출력에서 볼 끝부분
TEXT_ANSWER_NOTE = "\n\n【제출 방법】\nsubmit_answer 도구를 쓸 수 없으면, 마지막에 답 JSON 객체 하나만 출력하세요."
_SECRET_ENV_NAME = re.compile(r"API_KEY|ACCESS_KEY|PRIVATE_KEY|TOKEN|PASSWORD|PASSWD|SECRET|AUTH|CREDENTIAL|COOKIE|DSN|DATABASE_URL")
# 프로그램을 띄우는 데 필요한 것만. 나머지(DB 주소·API 키 등)는 이름을 몰라도 넘어가지 않습니다.
_HOST_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME", "HOMEDRIVE",
             "HOMEPATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "LANG", "LC_ALL",
             "CODEX_HOME", "CLAUDE_CONFIG_DIR"}   # 뒤 둘은 CLI 설정 폴더 위치


def _ps_file(args: list[str]) -> bool:
    """[-NoProfile …] -File <있는 .ps1> … 모양인지."""
    names = [arg.lower() for arg in args]
    if "-file" not in names:
        return False
    at = names.index("-file")
    flags = {"-noprofile", "-noninteractive", "-nologo", "-executionpolicy", "bypass", "remotesigned"}
    return set(names[:at]) <= flags and len(args) > at + 1 and names[at + 1].endswith(".ps1") and Path(args[at + 1]).is_file()


def push_args(template: list[str], prompt: str, url: str, *, container: bool = False) -> tuple[list[str], bytes | None]:
    if not template or "{" in template[0] or "}" in template[0]:
        raise ValueError("고정된 실행 파일을 지정해야 합니다.")
    # 컨테이너 안의 실행 파일은 여기서 찾을 수 없어 이름만 봅니다.
    exe = template[0] if container else shutil.which(template[0])
    if exe is None:
        raise ValueError("실행 파일을 찾을 수 없습니다.")
    path = PurePosixPath(exe) if container else Path(exe).resolve()
    # 스크립트 파일 하나를 실행하는 PowerShell 은 받음. 문항이 명령줄에 들어가면 셸이 해석할 수 있어 그때는 막음
    script = path.stem.lower() in ("powershell", "pwsh") and "{prompt}" not in template and not container and _ps_file(template[1:])
    if path.stem.lower() in _SHELLS and not script or (not container and os.name == "nt" and path.suffix.lower() != ".exe"):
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


async def _until_done(process, stdin, cancelled):
    """CLI 가 끝날 때까지 기다리며 취소를 봅니다."""
    work = _wait_cli(process, stdin)   # 여기서 만들어야 시작 전에 시간이 다 돼도 안 쓴 코루틴이 안 남음
    if cancelled is None:
        return await work
    task = asyncio.ensure_future(work)
    try:
        while not (await asyncio.wait({task}, timeout=_CANCEL_POLL_SEC))[0]:
            if cancelled():
                raise RunCancelled("풀이가 취소됐거나 현재 시도의 소유권을 잃었습니다.")
        return await task
    finally:
        task.cancel()


async def _push(trial, command, stdin, url, *, capture_cli_output: bool, model_url: str | None = None,
                hide_env: Collection[str] = (), agent_env: dict[str, str] | None = None,
                container: AgentContainer | None = None, cancelled=None, text_answer: bool = False) -> tuple[str | None, dict]:
    # 이름 하나(글자열)나 None 도 받음. 윈도우는 이름의 대소문자를 안 가림
    hidden = {name.upper() for name in ([hide_env] if isinstance(hide_env, str) else hide_env or ())}
    # DOCKER_* 는 docker CLI 자신이 씁니다. 컨테이너 안으로는 아래 names 만 들어갑니다.
    env = {**{name: value for name, value in os.environ.items()
              if name.upper() in _HOST_ENV or container is not None and name.upper().startswith("DOCKER_")},
           "SLOTAGENT_MCP_URL": url, "SLOTAGENT_MCP_TOKEN": trial.credential,
           **{f"SLOTAGENT_MCP_TOKEN_{role.upper()}": token for role, token in trial.role_credentials.items()}}
    for name in [n for n in env if n.upper() in hidden]:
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
    # 짧은 값("1" 등)은 비밀이 아니고, 가리면 출력의 숫자가 지워짐
    secrets = {value.encode() for name, value in (*os.environ.items(), *env.items())
               if len(value) >= 8 and (_SECRET_ENV_NAME.search(name.upper()) or name.upper() in hidden)} if capture_cli_output else set()
    tail_limit = max(_CLI_TAIL_BYTES + max(map(len, secrets), default=0), _ANSWER_BYTES if text_answer else 0)
    tails = {"stdout_tail": bytearray(), "stderr_tail": bytearray()}
    readers = []
    redirect = subprocess.PIPE if capture_cli_output or text_answer else subprocess.DEVNULL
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
        if capture_cli_output or text_answer:
            readers = [asyncio.create_task(_read_tail(stream, tail, tail_limit))
                       for stream, tail in zip((process.stdout, process.stderr), tails.values(), strict=True)]
        await asyncio.wait_for(_until_done(process, stdin, cancelled), timeout=trial.remaining_sec())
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

    if text_answer and reason is None:   # 시간 안에 정상으로 끝난 실행만. 도구로 이미 제출했으면 그 답이 우선
        trial.accept_text(bytes(tails["stdout_tail"]).decode("utf-8", errors="replace"))
    diagnostics = {"exit_code": process.returncode if process is not None else None}
    if launch_error is not None:
        diagnostics["launch_error"] = launch_error
    if capture_cli_output and (reason is not None or trial.answer is None):
        for name, tail in tails.items():
            diagnostics[name] = _redact_tail(bytes(tail), secrets)
    return reason, diagnostics


def _command(gateway, template, prompt, agent_env, container) -> tuple[list[str], bytes | None]:
    command = push_args(template, prompt, gateway.url, container=container is not None)
    if container is not None and (bad := [name for name in (agent_env or {}) if reserved_env(name)]):
        raise ValueError(f"컨테이너 실행에서 쓸 수 없는 환경 변수 이름입니다: {', '.join(bad)}")
    if gateway.relay is None and any("{model_" in value for value in (agent_env or {}).values()):
        raise ValueError("{model_*} 값은 모델 중계를 켰을 때만 쓸 수 있습니다.")
    return command


async def launch(gateway: Gateway, trial, template: list[str], *, container: AgentContainer | None = None,
                 agent_env: dict[str, str] | None = None, hide_env: Collection[str] = (),
                 capture_cli_output: bool = False, cancelled=None, text_answer: bool = False) -> tuple[str | None, dict]:
    """열어 둔 시행에 CLI 를 붙여 끝까지 돌립니다. (끝난 사유, 진단)."""
    prompt = trial.task["prompt"] + (TEXT_ANSWER_NOTE if text_answer else "")
    command, stdin = _command(gateway, template, prompt, agent_env, container)
    return await _push(trial, command, stdin, gateway.url, capture_cli_output=capture_cli_output,
                       model_url=gateway.model_url if gateway.relay else None, hide_env=hide_env,
                       agent_env=agent_env, container=container, cancelled=cancelled, text_answer=text_answer)


def end_reason(trial, launched: str | None) -> str | None:
    """outcome_reason. 낸 답이 있으면 끝까지 푼 것입니다. 워커와 로컬 명령이 같이 씁니다."""
    if trial.answer is not None:
        return None
    if trial.env_failure or launched == "timeout_wall_clock":
        return trial.env_failure or launched
    # 여러 역할이 동시에 부르면 마지막에 시작한 호출만 봐서는 업체 오류를 놓치므로, 그 호출과 겹친 호출까지 봅니다.
    last = trial.model_calls[-1] if trial.model_calls else {}
    ends = {c["status"] for c in trial.model_calls if c is last or c["call"] in last.get("overlaps", ())}
    # 단계 한도에 걸렸으면, 마지막 호출과 겹친 호출이 모두 업체 오류일 때만 장애 탓입니다(다시 시도하다 단계를 다 쓴 것).
    # 하나라도 성공했으면 다른 역할의 장애였을 수 있어 에이전트의 단계 한도로 봅니다.
    out = {"max_model_calls", "agent_max_steps"} & {*trial.model_rejections, *(c["reason"] for c in trial.rejected_calls)}
    if out and not (ends and all(status is None or status == 429 or status >= 500 for status in ends)):
        return "agent_max_steps"
    if 429 in ends:
        return "llm_api_429"
    if any(status is None or status >= 500 for status in ends):
        return "env_llm_api_5xx"
    return "agent_crash" if launched else None


async def run_push(gateway: Gateway, key: TrialKey, template: list[str], timeout_sec: float,
                   *, capture_cli_output: bool = False, hide_env: Collection[str] = (),
                   agent_env: dict[str, str] | None = None, roles: list[dict] | None = None,
                   container: AgentContainer | None = None, handoff: dict | None = None, memo: dict | None = None,
                   max_steps: int | None = None, text_answer: bool = False) -> dict:
    """max_steps: 모델 호출 + 도구 호출 상한(우리 엔진과 같음). 모델 호출을 세야 해서 중계가 있을 때만 씁니다.
    text_answer: 제출 도구를 안 부르고 끝나면 표준 출력의 JSON 객체를 답으로 받음. 문항 끝에 TEXT_ANSWER_NOTE 를 붙입니다."""
    if max_steps is not None and gateway.relay is None:
        raise ValueError("단계 한도는 모델 중계를 켰을 때만 쓸 수 있습니다.")
    if memo is not None and container is not None and memo["image_id"] != container.image_id:
        raise ValueError("메모 도구를 확인한 이미지와 실행할 이미지가 다릅니다.")
    clean = container is not None and container.evidence.get("leak_check", {}).get("clean") is True
    _command(gateway, template, gateway.pack.task(key.task_code)["prompt"], agent_env, container)   # 잘못된 설정은 시행을 열기 전에 거절
    async with gateway.open(key, timeout_sec=timeout_sec, roles=roles, handoff=handoff, memo=memo) as trial:
        trial.max_steps = max_steps
        trial.before_model = lambda: "agent_max_steps" if trial.out_of_steps() else None
        reason, diagnostics = await launch(gateway, trial, template, container=container, agent_env=agent_env,
                                           hide_env=hide_env, capture_cli_output=capture_cli_output, text_answer=text_answer)
        ended = end_reason(trial, reason)
        if ended not in (None, "agent_crash"):   # 그 밖에는 더 자세한 실행 사유(agent_launch_failed 등)를 그대로 둠
            reason = ended
        return {**trial.result(termination_reason=reason, relay=gateway.relay,
                               sealed=container is not None and gateway.relay is not None, clean=clean), "cli_diagnostics": diagnostics,
                "max_steps": max_steps, **({"text_answer": True} if text_answer else {}), "isolation": container.evidence if container is not None else {"kind": "none"}}
