"""내 PC 의 에이전트로 웹에서 시작한 실험을 풉니다. (① 계약 api cli_*)

보통은 화면이 준 짧은 명령만 붙여 넣으면 됩니다. 에이전트 파일과 모델 키를 물어봅니다(eng_runner_start.agent).
  slotagent-runner agent --url https://... --code <연결 코드> --profile agent-10
아래는 --agent-version 을 적어 묻지 않고 돌리는 방법입니다.

웹에서 이름만 등록하고 받은 연결 코드로 접속합니다. 한 번 연결하면 이 PC 에 저장되어 다음부터는 --code 없이 켭니다.
--check 를 붙이면 문항을 받지 않고 실행 명령·저장한 연결·서버만 점검합니다. 실행 명령과 모델 키는 이 PC 에만 있고, 서버에는 이름·버전·설정 해시·모델 이름만 보냅니다.
에이전트는 문항을 표준 입력으로 받고, {mcp_url} 자리와 SLOTAGENT_MCP_TOKEN 환경 변수로 연습 도구에 붙습니다.
문항마다 새 빈 폴더와 빈 홈 폴더에서 실행하고, 인터넷은 연습 도구와 모델 회사 주소로만 나가게 합니다. 완전한 격리는 아닙니다.

  slotagent-runner agent --url https://... --code <연결 코드> --name my-agent --agent-version 0.1.0 \
      --model openai:gpt-5.4-mini --pass-env OPENAI_API_KEY -- python my_agent.py {mcp_url}

Codex 는 명령을 codex 로만 적으면 됩니다. 고객의 모델 설정과 AGENTS.md 만 쓰고, 연결해 둔 MCP·플러그인·훅은 꺼집니다.
  ... --pass-env OPENAI_API_KEY -- codex          (옵션을 더하려면 -- codex -m gpt-5.4-mini)
PowerShell 스크립트는 -File 로 적습니다.  ... -- powershell -NoProfile -File my_agent.ps1 {mcp_url}

내 실제 도구로 시험하려면 확인한 문제 파일을 --own-tasks 로 줍니다. 문제 파일은 slotagent-runner tools·draft 로 만들고 사람이 approved 를 켭니다.
러너가 그 MCP 서버를 대신 불러 주고 쓰기 도구는 보내지 않습니다. 문제·답·결과는 이 PC 에만 남고 웹 리포트와 교체 판단에는 안 들어갑니다.
  ... --own-tasks eval.json --reps 2 --out result.json -- python my_agent.py {mcp_url}
도구 구성을 비교하려면 --own-setups setups.json ([{"label": "전부"}, {"label": "검색", "search": true}, {"label": "줄임", "tools": ["이름"]}]) 을 더합니다.

두 버전을 비교할 때는 --agent-version 을 두 번 적고 명령을 --vs 로 나눕니다. 문항을 번갈아 받아 풉니다.
  ... --agent-version 1 --agent-version 2 ... -- python old.py {mcp_url} --vs python new.py {mcp_url}
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import random
import re
import subprocess
import sys
import time
import tomllib
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from eng_outbound import MODEL_HOSTS, Outbound, address, agent_env
from eng_remote_agent import run_command

from slotagent.common.hashing import canonical_hash
from slotagent.engine.eng_agent_push import local_gateway, push_args, run_push
from slotagent.engine.eng_gateway import TrialKey
from slotagent.engine.eng_remote_gateway import PREFIX
from slotagent.engine.loop import ToolEnvironmentError
from slotagent.engine.tool_search import SEARCH, USE
from slotagent.orchestrator import customer_tasks as ct
from slotagent.runner_cli import resolve_codex, usage_event
from slotagent.runner_diagnostics import RunnerDiagnosticError, diagnostic_message
from slotagent.runner_login import exchange
from slotagent.runner_profiles import Profile, load_profile, profile_slot, save_profile
from slotagent.runner_signing import validate_server_origin

PROTOCOL = 1
POLL_SEC = 3
OUTAGE_SEC = 300   # 서버가 끊기거나 교체되는 동안 다시 보내는 시간
RECONNECT = "웹에서 새 연결 코드를 받아 --code 로 다시 연결하세요."
SAY = {   # 나머지는 ④ 의 문구 그대로
    "PROFILE_NOT_FOUND": f"이 PC 에 저장한 연결이 없습니다. {RECONNECT}",
    "PROFILE_INVALID": f"저장한 연결을 읽을 수 없습니다. {RECONNECT}",
    "PROFILE_ORIGIN_MISMATCH": "저장한 연결이 다른 서버의 것입니다. --url 을 확인하거나 다른 --profile 이름을 쓰세요.",
    "LINK_CODE_INVALID": "연결 코드가 틀렸거나 만료됐거나 이미 쓴 코드입니다. 웹에서 새 코드를 받으세요.",
}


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


def connect(url: str, profile: str, code: str | None) -> Profile:
    """코드가 있으면 새로 연결해 저장하고, 없으면 저장한 연결을 읽음. 저장할 수 없는 PC 면 코드를 쓰기 전에 거절."""
    try:
        if not code:
            return load_profile(profile, url)
        with profile_slot(profile, replace=True) as path:
            found = exchange(url, code, Ed25519PrivateKey.generate())
            save_profile(path, found)
            return found
    except RunnerDiagnosticError as exc:
        raise SystemExit(SAY.get(exc.code) or diagnostic_message(exc.code)) from None
    except OSError as exc:
        raise SystemExit(f"연결을 이 PC 에 저장하지 못했습니다({type(exc).__name__}). {RECONNECT}") from None


async def _post(http: httpx.AsyncClient, path: str, body: dict) -> httpx.Response:
    """잠깐 끊기거나 서버를 교체하는 동안은 다시 보냄. finish 를 두 번 보내도 서버는 한 번만 저장함."""
    until = time.monotonic() + OUTAGE_SEC
    while True:
        try:
            response = await http.post(path, json=body)
        except httpx.TransportError:
            response = None
        if response is not None and response.status_code not in (502, 504):
            return response
        if time.monotonic() > until:
            raise SystemExit("서버에 연결하지 못했습니다. 인터넷과 서버 주소를 확인한 뒤 --code 없이 다시 실행하세요.")
        await asyncio.sleep(POLL_SEC)


async def check(http: httpx.AsyncClient, api: httpx.URL, gateway: httpx.URL, agent_id: int) -> None:
    """문항을 받지 않는 점검. 빈 start 는 관문이 토큰을 본 뒤 모양에서 거절하므로(422) 풀이를 빌리지 않음."""
    try:
        status = await http.get(api.join("/runner/v1/status"))
        opened = await http.post(gateway.join("start"), json={})
    except httpx.TransportError as exc:
        raise SystemExit(f"서버에 연결하지 못했습니다({type(exc).__name__}). 인터넷과 --url 을 확인하세요.") from None
    if 401 in (status.status_code, opened.status_code):
        raise SystemExit(f"저장한 연결이 끊겼습니다(다른 곳에서 다시 연결했거나 해제함). {RECONNECT}")
    if status.status_code != 200 or status.json().get("agent_id") != agent_id:
        raise SystemExit(f"서버가 이 연결을 확인하지 못했습니다({status.status_code}).")
    if opened.status_code != 422:
        raise SystemExit(f"문항을 주는 관문이 응답하지 않습니다({opened.status_code}). 잠시 뒤 다시 점검하세요.")


async def plus_only(http: httpx.AsyncClient, api: httpx.URL) -> None:
    """이 PC 에서만 하는 시험은 서버가 실험을 시작하지 않으므로 여기서 요금제를 물어봄."""
    plan = await http.get(api.join("/runner/v1/plan"))
    if plan.status_code != 200 or plan.json().get("plus") is not True:
        raise SystemExit("내 도구로 시험하기는 Plus 요금제에서 쓸 수 있습니다. 구독을 확인해 주세요.")


@asynccontextmanager
async def workplace(names: list[str], allowed: set[tuple[str, int]], tools: httpx.URL, rules: bytes | None):
    """문항 하나를 풀 빈 홈 폴더와 좁힌 인터넷. 에이전트에 넣을 환경 변수를 줌."""
    with TemporaryDirectory(prefix="slotagent-home-", ignore_cleanup_errors=True) as home:
        env = {n: os.environ[n] for n in names}
        if "OPENAI_API_KEY" in env:
            env.setdefault("CODEX_API_KEY", env["OPENAI_API_KEY"])   # codex exec 는 이 이름만 읽음
        async with Outbound(allowed | {(tools.host, tools.port or (443 if tools.scheme == "https" else 80))}).open() as out:
            env |= agent_env(out.url, Path(home))
            if rules is not None:
                (Path(env["CODEX_HOME"]) / "AGENTS.md").write_bytes(rules)
            yield env
    if out.blocked:
        print("막은 주소: " + ", ".join(f"{host}:{port}" for host, port in sorted(out.blocked))
              + ". 진짜 도구가 켜져 있는지 확인하세요. 모델 서버라면 --allow-host 로 여세요.", flush=True)


def _json(path: Path, what: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{what} 파일을 읽지 못했습니다: {exc}") from None


def own_packs(data, setups) -> dict[str, tuple[dict, list[str]]]:
    """도구 구성 이름 → (그 구성의 자료, 숨기고 검색할 도구). 구성을 안 주면 전부 하나."""
    if not isinstance(data, dict) or not all(isinstance(data.get(k), kind) for k, kind in (("servers", dict), ("tools", list), ("tasks", list))):
        raise ct.TaskError("문제 파일에는 servers·tools·tasks 가 필요합니다.")
    names, out = {t["name"] for t in data["tools"]}, {}
    if not isinstance(setups, list) or not setups:
        raise ct.TaskError("도구 구성은 하나 이상의 목록이어야 합니다.")
    for setup in setups:
        if not isinstance(setup, dict) or not setup.keys() <= {"label", "tools", "search"} or not isinstance(setup.get("label"), str) \
                or not setup["label"].strip() or setup["label"] in out:
            raise ct.TaskError("도구 구성에는 서로 다른 label 과 tools·search 만 적습니다.")
        keep = set(setup.get("tools") or names)
        if missing := keep - names:
            raise ct.TaskError(f"없는 도구: {', '.join(sorted(missing))}")
        if setup.get("search") and {SEARCH, USE} & keep:
            raise ct.TaskError(f"도구 이름이 검색 도구와 겹칩니다: {SEARCH}, {USE}")
        out[setup["label"]] = {**data, "tools": [t for t in data["tools"] if t["name"] in keep]}, sorted(keep) if setup.get("search") else []
    return out


async def own_tasks(args, agents: list[tuple[list[str], str]], rules: dict[str, bytes], allowed: set[tuple[str, int]]) -> dict:
    """내 도구와 확인한 문제로 풉니다. 이 PC 의 관문이 고객 서버를 중계하고 쓰기는 가로챕니다. 첫 버전의 첫 구성이 기준.
    shortcut: 에이전트가 전체 경로로 문제 파일을 읽는 것은 못 막음. 교체 판단까지 내려면 격리가 필요함."""
    data = _json(args.own_tasks, "문제")
    setups = _json(args.own_setups, "도구 구성") if args.own_setups else [{"label": "내 도구"}]
    packs = own_packs(data, setups)
    chosen = await asyncio.to_thread(ct.ready, data)
    opened = {}
    for label, (mine, hidden) in packs.items():
        pack = opened[label] = ct.open_pack(mine, chosen)
        if hidden:
            pack.tool_search = {"method": "bm25", "top_k": 5, "deferred": hidden}
    named = {f"{version} · {label}" if len(packs) > 1 else version: (command, setup, label)
             for version, (command, setup) in zip(args.agent_version, agents, strict=True) for label in packs}
    if len(named) != len(agents) * len(packs):
        raise ct.TaskError("버전과 도구 구성을 합친 이름이 겹칩니다.")
    jobs = [(name, task["code"], rep) for task in chosen for rep in range(1, args.reps + 1) for name in named]
    random.Random(0).shuffle(jobs)   # 앞뒤 순서가 한 구성에 몰리지 않게
    rows, home = [], Path.cwd()
    async with local_gateway(next(iter(opened.values()))) as gateway:
        for number, (name, code, rep) in enumerate(jobs, 1):
            print(f"{number}/{len(jobs)} {code} · {name}", flush=True)
            command, setup, label = named[name]
            gateway.pack = pack = opened[label]
            row = {"label": name, "task": code, "rep": rep, "cost_krw": None}   # 비용은 이 PC 에서 알 수 없음
            async with workplace(args.pass_env, allowed, httpx.URL(gateway.url), rules.get(setup)) as env:
                with TemporaryDirectory(prefix="slotagent-own-", ignore_cleanup_errors=True) as folder:
                    os.chdir(folder)
                    try:
                        found = await run_push(gateway, TrialKey(name, code, rep), command, args.own_timeout, agent_env=env, capture_cli_output=True)
                    except ToolEnvironmentError as exc:
                        found = None
                        print(f"도구 서버를 열지 못했습니다({exc.reason}).", flush=True)
                    finally:
                        os.chdir(home)
            if found is None or found["run_outcome"] == "env_error":
                rows.append({**row, "status": "env_error"})
                continue
            said = found["cli_diagnostics"]
            rows.append({**row, **ct.judge(pack.task(code), found["trace"], pack.tools, found), "elapsed_sec": round(found["elapsed_sec"], 1),
                         "termination_reason": found["termination_reason"], "trace": found["trace"]})
            if not found["submitted"]:   # 에이전트 출력은 이 PC 화면에만 보임
                print(json.dumps(said, ensure_ascii=False), flush=True)
    moved = await asyncio.to_thread(ct.changed, data, chosen)
    summary = ct.summarize(rows, list(named), moved)
    for name, found in summary["setups"].items():
        times = [r["elapsed_sec"] for r in rows if r["label"] == name and "elapsed_sec" in r]
        found["avg_elapsed_sec"] = round(sum(times) / len(times), 1) if times else None
    return {"rows": rows, "data_changed": sorted(moved), "live_data": pack.environment == "customer_http", "summary": summary}


def show(result: dict, out: Path) -> None:
    summary = result["summary"]
    print(f"\n비교한 문제 {summary['tasks_compared']}개. 참고용이고 바꿀지 판단은 하지 않습니다.")
    for name, found in summary["setups"].items():
        print(f"- {name}: 정답과 같음 {found['passed']}/{found['tried']}, 평균 {found['avg_elapsed_sec']}초")
    if summary["tasks_left_out"]:
        print("결과가 다 나오지 않아 뺀 문제: " + ", ".join(summary["tasks_left_out"]))
    if result["data_changed"]:
        print("푸는 동안 자료가 바뀌어 뺀 문제: " + ", ".join(result["data_changed"]))
    if result["live_data"]:
        print("주소로 접속한 서버는 자료가 그대로였다는 보장이 없어 문제별 판정은 보류(pending)로 남깁니다.")
    print(f"자세한 기록: {out}", flush=True)


def join_code(argv: list[str]) -> list[str]:
    """연결 코드는 - 로 시작할 수 있어 옵션으로 읽히지 않게 붙임."""
    own = argv.index("--") if "--" in argv else len(argv)
    if "--code" not in argv[:own - 1]:
        return argv
    at = argv.index("--code")
    return [*argv[:at], f"--code={argv[at + 1]}", *argv[at + 2:]]


async def main(argv: list[str] | None = None) -> list[dict]:
    parser = argparse.ArgumentParser(prog="slotagent-runner agent", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--gateway-url", help="로컬 시험에서 관문이 다른 포트일 때만")
    parser.add_argument("--code", help="웹에서 받은 연결 코드 (10분, 한 번). 이 PC 에서 한 번 연결했으면 비움")
    parser.add_argument("--profile", help="이 PC 에 저장할 연결 이름. 비우면 cli-<에이전트 이름>. 에이전트마다 달라야 함")
    parser.add_argument("--check", action="store_true", help="문항을 받지 않고 실행 명령·연결·서버만 점검")
    parser.add_argument("--name", help="에이전트 이름 (영어 소문자). 비우면 명령에 적은 파일 이름")
    parser.add_argument("--agent-version", action="append", required=True, help="명령마다 하나씩, 같은 순서로")
    parser.add_argument("--model", action="append", default=[], type=_model, metavar="회사:이름",
                        help="에이전트가 쓰는 모델 (anthropic·openai·google·deepseek). 기록용이고 모르면 비움")
    parser.add_argument("--pass-env", action="append", default=[], help="에이전트에 넘길 환경 변수 이름. 나머지 키는 안 넘김")
    parser.add_argument("--allow-host", action="append", default=[], metavar="이름[:포트]",
                        help="모델 회사 4곳 말고 더 열 주소. 회사 안 모델 서버 등. 진짜 업무 도구의 주소는 넣지 마세요")
    parser.add_argument("--wait", type=float, default=600, help="웹에서 실험을 시작할 때까지 기다리는 시간(초). inf 면 Ctrl+C 까지")
    parser.add_argument("--own-tasks", type=Path, metavar="파일", help="내 실제 도구와 확인한 문제로 시험. 결과는 이 PC 에만 남음")
    parser.add_argument("--own-setups", type=Path, metavar="파일", help="--own-tasks 에서 비교할 도구 구성 목록. 비우면 도구 전부")
    parser.add_argument("--own-timeout", type=float, default=300, help="--own-tasks 의 문제 하나 제한 시간(초)")
    parser.add_argument("--reps", type=int, default=1, help="--own-tasks 의 문제마다 푸는 횟수")
    parser.add_argument("--out", type=Path, help="--own-tasks 결과를 저장할 새 파일")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(join_code(list(sys.argv[1:] if argv is None else argv)))
    stay = args.wait == math.inf   # 다 풀어도 끝내지 않고 다음 실험을 기다림
    if args.own_tasks is None and (args.own_setups or args.out):
        raise SystemExit("--own-setups 와 --out 은 --own-tasks 와 함께 씁니다.")
    if args.own_tasks and (args.out is None or args.out.exists() or not args.out.absolute().parent.is_dir() or args.reps < 1):
        raise SystemExit("--out 에 아직 없는 결과 파일을, --reps 에 1 이상을 적어 주세요.")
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
        saved = await asyncio.to_thread(connect, args.url, args.profile or f"cli-{name}", args.code)
        http.headers["Authorization"] = f"Bearer {saved.token}"
        if args.check:
            await check(http, api, gateway, saved.agent_id)
            print("점검을 마쳤습니다. 실행 명령, 저장한 연결, 서버가 모두 정상입니다. 에이전트는 실행하지 않았습니다.", flush=True)
            return []
        if args.own_tasks:
            await check(http, api, gateway, saved.agent_id)
            await plus_only(http, api)   # 문제와 결과는 서버로 안 보냄
            try:
                result = await own_tasks(args, agents, rules, allowed)
            except (ct.TaskError, ToolEnvironmentError, ValueError) as exc:
                raise SystemExit(str(exc)) from None
            args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            show(result, args.out)
            return result["rows"]
        told = []
        for version, (_, setup) in zip(args.agent_version, agents, strict=True):
            response = await _post(http, str(api.join("/runner/v1/cli/agent")), {
                "protocol": PROTOCOL, "agent": {"name": name, "version": version}, "setup_hash": setup, "models": args.model})
            if response.status_code == 401:
                raise SystemExit(f"저장한 연결이 끊겼습니다(다른 곳에서 다시 연결했거나 해제함). {RECONNECT}")
            told.append(_checked(response, "에이전트 등록")["version_no"])
        print(f"연결됐습니다(버전 {', '.join(map(str, told))}). 웹에서 실험을 시작하세요."
              + (" 이 창을 켜 두세요. 끝내려면 Ctrl+C 를 누르세요." if stay else ""), flush=True)
        http.base_url = gateway
        until, turn, idle, told_done = time.monotonic() + args.wait, 0, 0, 0
        while True:
            command, setup = agents[turn % len(agents)]
            turn += 1
            response = await _post(http, "start", {"protocol": PROTOCOL, "setup_hash": setup})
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
                if stay and response.status_code == 204 and len(results) > told_done:
                    told_done = len(results)
                    print("받은 문항을 다 풀었습니다. 결과는 웹에서 보세요. 다음 실험을 기다립니다.", flush=True)
                if response.status_code == 204 and results and not stay or time.monotonic() > until:
                    return results   # 다 풀었거나 기다리는 시간이 끝남
                await asyncio.sleep(POLL_SEC)
                continue
            idle = 0
            started = _checked(response, "풀이 받기")
            mark = {"trial_id": started["trial_id"], "attempt": started["attempt"]}
            print(f"{len(results) + 1}번째 문항을 푸는 중입니다.", flush=True)
            tools = httpx.URL(started["mcp_url"])
            async with workplace(args.pass_env, allowed, tools, rules.get(setup)) as env:
                reason, diagnostics = await run_command(http, started, mark, command, env)
            code = diagnostics["exit_code"]
            done = await _post(http, "finish", {**mark, "exit_code": code, "usage": reported_usage(diagnostics.get("stdout_tail", "")),
                                                "reason": reason if reason in (None, "timeout_wall_clock") else "agent_crash"})
            until = time.monotonic() + args.wait   # 오래 푼 뒤 관문이 교체 중(503)이어도 바로 끝내지 않게
            if done.status_code == 404:
                print("서버가 이미 닫은 풀이입니다(실험을 멈췄거나 연결이 오래 끊김).", flush=True)
                continue
            results.append(_checked(done, "결과 보내기"))
            print(json.dumps(results[-1], ensure_ascii=False), flush=True)
            if not results[-1]["submitted"]:   # 에이전트 출력은 이 PC 화면에만 보임
                print(json.dumps(diagnostics, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
