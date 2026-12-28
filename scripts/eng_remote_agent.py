"""① 내 PC 의 CLI 에이전트를 원격 관문(engine/eng_remote_gateway.py)에 붙여 연습 문항을 풉니다. 시험판.

실행 명령과 모델 키는 이 PC 에만 있고 서버에는 안 보냅니다. CLI 에는 {mcp_url} 자리와 SLOTAGENT_MCP_TOKEN 환경 변수로 접속 값을 줍니다.
문항마다 새 빈 폴더에서 실행하지만 다른 폴더 접근을 막지는 못합니다.

  SLOTAGENT_REMOTE_GATEWAY_TOKEN=... uv run python ../scripts/eng_remote_agent.py --url https://... --name codex --task <코드> \
      -- codex exec --ephemeral --skip-git-repo-check -c mcp_servers.slotagent.url={mcp_url} \
         -c mcp_servers.slotagent.bearer_token_env_var=SLOTAGENT_MCP_TOKEN
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend/src"))

from slotagent.engine.eng_agent_push import launch, push_args  # noqa: E402
from slotagent.engine.eng_remote_gateway import PREFIX, TOKEN_ENV  # noqa: E402
from slotagent.engine.loop import RunCancelled  # noqa: E402
from slotagent.runner_signing import validate_server_origin  # noqa: E402

HEARTBEAT_SEC = 15
BUSY_WAIT_SEC, BUSY_TRIES = 15, 40   # 관문 교체(최대 7분쯤)를 기다림


class RemoteTrial:
    """launch 가 쓰는 시행 모양. 답과 채점은 서버에만 있습니다."""

    answer = None
    role_credentials: dict = {}

    def __init__(self, started: dict):
        self.trial_id, self.credential, self.timeout_sec = started["trial_id"], started["mcp_token"], started["timeout_sec"]
        self.task = {"prompt": started["prompt"]}
        self.begun = time.monotonic()

    def start(self):
        pass   # 시간은 서버가 start 에 답한 때부터

    def close(self):
        pass

    def remaining_sec(self) -> float:
        return max(0.0, self.timeout_sec - (time.monotonic() - self.begun))


async def _begin(http: httpx.AsyncClient, body: dict) -> dict:
    for _ in range(BUSY_TRIES):
        response = await http.post("start", json=body)
        if response.status_code not in (429, 503):
            break
        print(f"관문이 바쁩니다({response.json()['code']}). {BUSY_WAIT_SEC}초 뒤 다시 요청합니다.", flush=True)
        await asyncio.sleep(BUSY_WAIT_SEC)
    if response.status_code != 200:
        raise SystemExit(f"시행을 시작하지 못했습니다: {response.status_code} {response.text[:200]}")
    return response.json()


async def solve(http: httpx.AsyncClient, name: str, task: str, command: list[str], agent_env: dict[str, str]) -> dict:
    started = await _begin(http, {"task_code": task, "agent": name})
    reason, diagnostics = await run_command(http, started, {"trial_id": started["trial_id"]}, command, agent_env)
    response = await http.post("finish", json={"trial_id": started["trial_id"], "exit_code": diagnostics["exit_code"], "reason": reason})
    response.raise_for_status()
    result = {"task": task, **response.json()}
    # CLI 출력은 이 PC 화면에만 보입니다.
    return result if result["submitted"] else {**result, "cli": diagnostics}


async def run_command(http: httpx.AsyncClient, started: dict, mark: dict, command: list[str], agent_env: dict[str, str]) -> tuple[str | None, dict]:
    """받은 시행 하나에 CLI 를 붙여 끝까지 돌리며 신호를 보냅니다. mark = 서버가 시행을 알아보는 값. (끝난 사유, 진단)."""
    trial, lost = RemoteTrial(started), []

    async def beat():
        while True:
            await asyncio.sleep(HEARTBEAT_SEC)
            try:
                if (await http.post("heartbeat", json=mark)).status_code == 404:
                    lost.append(True)
                    return
            except httpx.HTTPError:
                pass   # 잠깐 끊긴 것. 오래 끊기면 서버가 시행을 닫음

    beating = asyncio.create_task(beat())
    gateway = SimpleNamespace(url=started["mcp_url"], relay=None)
    home = Path.cwd()
    try:
        with TemporaryDirectory(prefix="slotagent-remote-", ignore_cleanup_errors=True) as folder:
            os.chdir(folder)
            try:
                return await launch(gateway, trial, command, agent_env=agent_env, capture_cli_output=True, cancelled=lambda: bool(lost))
            except RunCancelled:
                return "agent_nonzero_exit", {"exit_code": None}   # 서버가 이미 닫아 이 값은 안 쓰임
            finally:
                os.chdir(home)
    finally:
        beating.cancel()


async def main(argv: list[str] | None = None) -> list[dict]:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--name", required=True, help="결과에 남길 에이전트 이름 (영어 소문자)")
    parser.add_argument("--task", action="append", required=True)
    parser.add_argument("--pass-env", action="append", default=[], help="CLI 에 넘길 환경 변수 이름. 나머지 키는 안 넘김")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    token = os.environ.get(TOKEN_ENV)
    if not token:
        raise SystemExit(f"{TOKEN_ENV} 가 없습니다.")
    if missing := [n for n in args.pass_env if n not in os.environ]:
        raise SystemExit(f"환경 변수가 없습니다: {', '.join(missing)}")
    base = validate_server_origin(args.url).copy_with(path=PREFIX + "/")
    push_args(command, "", str(base))   # 잘못된 명령은 시행을 열기 전에 거절
    results = []
    async with httpx.AsyncClient(base_url=base, headers={"Authorization": f"Bearer {token}"}, timeout=30,
                                 trust_env=False, follow_redirects=False) as http:
        for task in args.task:
            results.append(await solve(http, args.name, task, command, {n: os.environ[n] for n in args.pass_env}))
            print(json.dumps(results[-1], ensure_ascii=False), flush=True)
    return results


if __name__ == "__main__":
    asyncio.run(main())
