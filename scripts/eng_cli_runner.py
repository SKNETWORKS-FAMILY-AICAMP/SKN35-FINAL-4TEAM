"""① 내 PC 의 에이전트로 웹에서 시작한 실험을 풉니다 (계약 api cli_*). 시험용 러너이고 정식 러너는 ④ 가 만듭니다.

웹에서 이름만 등록하고 받은 연결 코드로 접속합니다. 실행 명령과 모델 키는 이 PC 에만 있고, 서버에는 이름·버전·설정 해시·모델 이름만 보냅니다.
에이전트는 문항을 표준 입력으로 받고, {mcp_url} 자리와 SLOTAGENT_MCP_TOKEN 환경 변수로 연습 도구에 붙습니다.
문항마다 새 빈 폴더와 빈 홈 폴더에서 실행하고, 인터넷은 연습 도구와 모델 회사 주소로만 나가게 합니다. 완전한 격리는 아닙니다(eng_outbound).

  uv run python ../scripts/eng_cli_runner.py --url https://... --code <연결 코드> --name my-agent --agent-version 0.1.0 \
      --model openai:gpt-5.4-mini --pass-env OPENAI_API_KEY -- python my_agent.py {mcp_url}

Codex 는 명령을 codex 로만 적으면 됩니다. 고객의 모델 설정과 AGENTS.md 만 쓰고, 연결해 둔 MCP·플러그인·훅은 꺼집니다.
  ... --pass-env OPENAI_API_KEY -- codex          (옵션을 더하려면 -- codex -m gpt-5.4-mini)
PowerShell 스크립트는 -File 로 적습니다.  ... -- powershell -NoProfile -File my_agent.ps1 {mcp_url}

두 버전을 비교할 때는 --agent-version 을 두 번 적고 명령을 --vs 로 나눕니다. 문항을 번갈아 받아 풉니다.
  ... --agent-version 1 --agent-version 2 ... -- python old.py {mcp_url} --vs python new.py {mcp_url}
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import re
import subprocess
import time
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from eng_outbound import MODEL_HOSTS, Outbound, address, agent_env
from eng_remote_agent import run_command

from slotagent.common.hashing import canonical_hash
from slotagent.engine.eng_agent_push import push_args
from slotagent.engine.eng_remote_gateway import PREFIX
from slotagent.runner_cli import resolve_codex, usage_event
from slotagent.runner_signing import validate_server_origin

PROTOCOL = 1
POLL_SEC = 3


def codex(command: list[str]) -> tuple[list[str], dict, bytes | None]:
    """'codex [옵션]' → (문항을 푸는 전체 명령, 설정 해시에 넣을 것, AGENTS.md 내용).
    문항마다 빈 CODEX_HOME 에서 돌리므로 고객의 MCP·플러그인·훅·로그인은 아예 안 읽힙니다 (④ runner_cli 는 하나씩 껐음)."""
    exe = str(resolve_codex(command[0]))
    version = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20, check=True).stdout.strip()
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config, rules = home / "config.toml", home / "AGENTS.md"
    saved = tomllib.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
    kept = [f"{key}={json.dumps(saved[key])}" for key in ("model", "model_reasoning_effort") if isinstance(saved.get(key), str)]
    ours = ['mcp_servers.slotagent_eval.url="{mcp_url}"', 'mcp_servers.slotagent_eval.bearer_token_env_var="SLOTAGENT_MCP_TOKEN"',
            'mcp_servers.slotagent_eval.default_tools_approval_mode="approve"']   # 물어볼 사람이 없음. 쓰기는 관문이 가로챔
    text = rules.read_bytes() if rules.is_file() else None
    return ([exe, "-a", "never", "exec", "--json", "--ephemeral", "--sandbox", "read-only", "--skip-git-repo-check", "--color", "never",
             *(part for item in (*kept, *ours) for part in ("-c", item)), *command[1:], "-"],
            {"codex": version, "agents_md": hashlib.sha256(text).hexdigest() if text else None}, text)


def reported_usage(output: str) -> dict | None:
    """Codex 가 마지막에 출력하는 토큰 수. 다른 에이전트는 모름(None)."""
    return next(filter(None, map(usage_event, reversed(output.splitlines()))), None)


def prepare(command: list[str], env_names: list[str], allow: list[str] | None = None, more: dict | None = None) -> tuple[list[str], str]:
    """(다른 폴더에서도 도는 명령, 설정 해시). 명령에 적은 파일은 내용으로 해시해 코드가 바뀌면 새 버전이 됩니다.
    shortcut: 그 파일이 불러오는 다른 파일이 바뀐 것은 모름. 정식 러너에서 폴더 단위로 볼 때 넓힘."""
    fixed, parts = command[:1], [Path(command[0]).stem.lower()] if command else []
    for arg in command[1:]:
        file = Path(arg)
        if file.is_file():
            fixed.append(str(file.resolve()))
            parts.append({"file": file.name, "sha256": hashlib.sha256(file.read_bytes()).hexdigest()})
        else:
            fixed.append(arg)
            parts.append(arg)
    return fixed, canonical_hash({"command": parts, "env": sorted(env_names), **({"allow": sorted(allow)} if allow else {}), **(more or {})})


def _name(command: list[str]) -> str:
    """명령에 적은 첫 파일, 없으면 실행 프로그램 이름."""
    stem = next((Path(arg).stem for arg in command[1:] if Path(arg).is_file()), Path(command[0]).stem if command else "")
    clean = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    return (clean if clean[:1].isalpha() else f"agent-{clean}".rstrip("-"))[:40]


def _model(text: str) -> dict:
    provider, _, name = text.partition(":")
    if not provider or not name:
        raise argparse.ArgumentTypeError("openai:gpt-5.4-mini 처럼 회사와 이름을 적으세요.")
    return {"provider": provider, "name": name}


def _checked(response: httpx.Response, what: str) -> dict:
    if response.status_code != 200:
        raise SystemExit(f"{what} 실패: {response.status_code} {response.text[:200]}")
    return response.json()


async def main(argv: list[str] | None = None) -> list[dict]:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--gateway-url", help="로컬 시험에서 관문이 다른 포트일 때만")
    parser.add_argument("--code", required=True, help="웹에서 받은 연결 코드 (10분, 한 번)")
    parser.add_argument("--name", help="에이전트 이름 (영어 소문자). 비우면 명령에 적은 파일 이름")
    parser.add_argument("--agent-version", action="append", required=True, help="명령마다 하나씩, 같은 순서로")
    parser.add_argument("--model", action="append", default=[], type=_model, metavar="회사:이름",
                        help="에이전트가 쓰는 모델 (anthropic·openai·google·deepseek). 기록용이고 모르면 비움")
    parser.add_argument("--pass-env", action="append", default=[], help="에이전트에 넘길 환경 변수 이름. 나머지 키는 안 넘김")
    parser.add_argument("--allow-host", action="append", default=[], metavar="이름[:포트]",
                        help="모델 회사 4곳 말고 더 열 주소. 회사 안 모델 서버 등. 진짜 업무 도구의 주소는 넣지 마세요")
    parser.add_argument("--wait", type=float, default=600, help="웹에서 실험을 시작할 때까지 기다리는 시간(초)")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if missing := [n for n in args.pass_env if n not in os.environ]:
        raise SystemExit(f"환경 변수가 없습니다: {', '.join(missing)}")
    if taken := [n for n in args.pass_env if n.upper() in {name.upper() for name in agent_env("", Path.cwd(), make=False)}]:
        raise SystemExit(f"러너가 정하는 환경 변수라 넘길 수 없습니다: {', '.join(taken)}")
    given, commands = args.command[1:] if args.command[:1] == ["--"] else args.command, [[]]
    for arg in given:
        if arg == "--vs":
            commands.append([])
        else:
            commands[-1].append(arg)
    if len(commands) != len(args.agent_version):
        raise SystemExit("--agent-version 을 실행 명령 수만큼 적어 주세요.")
    agents, rules = [], {}
    for command in commands:
        more = None
        if command and Path(command[0]).stem.lower() == "codex" and "exec" not in command:
            try:
                command, more, text = codex(command)
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
                raise SystemExit(f"Codex 를 준비하지 못했습니다: {exc}") from None
        agents.append(prepare(command, args.pass_env, args.allow_host, more))
        if more and text:
            rules[agents[-1][1]] = text
    if len({setup for _, setup in agents}) != len(agents):
        raise SystemExit("비교할 두 명령과 파일 내용이 같습니다.")
    name = args.name or _name(agents[0][0])
    api = validate_server_origin(args.url)
    gateway = validate_server_origin(args.gateway_url or args.url).copy_with(path=PREFIX + "/")
    try:
        allowed = {address(host) for host in (*MODEL_HOSTS, *args.allow_host)}
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    for command, _ in agents:
        push_args(command, "", str(gateway))   # 잘못된 명령은 연결 코드를 쓰기 전에 거절
    results = []
    async with httpx.AsyncClient(timeout=30, trust_env=False, follow_redirects=False) as http:
        # shortcut: 서명은 안 쓰고 토큰도 저장하지 않아 켤 때마다 새 코드가 필요함. 정식 러너는 runner_login 을 씀
        key = base64.b64encode(Ed25519PrivateKey.generate().public_key().public_bytes_raw()).decode()
        login = _checked(await http.post(api.join("/runner/v1/login"), json={"connection_code": args.code, "public_key_base64": key}), "연결")
        http.headers["Authorization"] = f"Bearer {login['runner_token']}"
        told = [_checked(await http.post(api.join("/runner/v1/cli/agent"), json={
            "protocol": PROTOCOL, "agent": {"name": name, "version": version}, "setup_hash": setup, "models": args.model}), "에이전트 등록")["version_no"]
            for version, (_, setup) in zip(args.agent_version, agents, strict=True)]
        print(f"연결됐습니다(버전 {', '.join(map(str, told))}). 웹에서 실험을 시작하세요.", flush=True)
        http.base_url = gateway
        until, turn, idle = time.monotonic() + args.wait, 0, 0
        while True:
            command, setup = agents[turn % len(agents)]
            turn += 1
            response = await http.post("start", json={"protocol": PROTOCOL, "setup_hash": setup})
            other = response.status_code == 409 and response.json() == {"code": "setup_changed"}   # 남은 풀이가 다른 버전의 것
            if response.status_code == 204 or other and len(agents) > 1:
                idle += 1
                if idle < len(agents):   # 다른 명령의 풀이가 남았는지 먼저 봄
                    continue
            if other and idle >= len(agents) or other and len(agents) == 1:
                raise SystemExit("웹에서 시작한 실험이 이 터미널에 없는 버전을 기다립니다. 그 버전의 명령으로 다시 연결하거나, "
                                 "두 버전 비교면 --vs 로 두 명령을 함께 적어 주세요.")
            if response.status_code in (204, 429, 503):
                idle = 0
                if response.status_code == 204 and results or time.monotonic() > until:
                    return results   # 다 풀었거나 기다리는 시간이 끝남
                await asyncio.sleep(POLL_SEC)
                continue
            idle = 0
            started = _checked(response, "풀이 받기")
            mark = {"trial_id": started["trial_id"], "attempt": started["attempt"]}
            print(f"{len(results) + 1}번째 문항을 푸는 중입니다.", flush=True)
            tools = httpx.URL(started["mcp_url"])
            with TemporaryDirectory(prefix="slotagent-home-", ignore_cleanup_errors=True) as home:
                env = {n: os.environ[n] for n in args.pass_env}
                if "OPENAI_API_KEY" in env:
                    env.setdefault("CODEX_API_KEY", env["OPENAI_API_KEY"])   # codex exec 는 이 이름만 읽음
                async with Outbound(allowed | {(tools.host, tools.port or (443 if tools.scheme == "https" else 80))}).open() as out:
                    env |= agent_env(out.url, Path(home))
                    if setup in rules:
                        (Path(env["CODEX_HOME"]) / "AGENTS.md").write_bytes(rules[setup])
                    reason, diagnostics = await run_command(http, started, mark, command, env)
            if out.blocked:
                print("막은 주소: " + ", ".join(f"{host}:{port}" for host, port in sorted(out.blocked))
                      + ". 진짜 도구가 켜져 있는지 확인하세요. 모델 서버라면 --allow-host 로 여세요.", flush=True)
            code = diagnostics["exit_code"]
            done = await http.post("finish", json={**mark, "exit_code": code, "usage": reported_usage(diagnostics.get("stdout_tail", "")),
                                                   "reason": reason if reason in (None, "timeout_wall_clock") else "agent_crash"})
            if done.status_code == 404:
                print("서버가 이미 닫은 풀이입니다(실험을 멈췄거나 연결이 오래 끊김).", flush=True)
                continue
            results.append(_checked(done, "결과 보내기"))
            print(json.dumps(results[-1], ensure_ascii=False), flush=True)
            if not results[-1]["submitted"]:   # 에이전트 출력은 이 PC 화면에만 보임
                print(json.dumps(diagnostics, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
