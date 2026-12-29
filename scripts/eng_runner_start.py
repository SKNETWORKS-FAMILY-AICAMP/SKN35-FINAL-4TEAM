"""러너를 명령 하나로 켭니다 (①). 연결 → 모델 키 → 점검 → 풀이를 차례로 하고, 필요한 것만 물어봅니다.

  slotagent-runner start --base-url https://... --profile agent-10 --provider anthropic --mcp-server github

처음이면 연결 코드를 묻고 이 PC 에 저장합니다. 모델 키는 이 창에서만 쓰고 저장하지 않으며 서버로 보내지 않습니다.
비교를 시작하기 전에 켜도 됩니다. 켜 두면 새 비교도 이어서 풀고, 끝내려면 Ctrl+C 를 누릅니다.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import shutil
import subprocess
import sys
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import eng_cli_runner
import eng_find_mcp
from eng_cli_runner import OUTAGE_SEC, SAY, connect

from slotagent.common.llm import KEY_NAMES
from slotagent.runner_diagnostics import RunnerDiagnosticError, diagnostic_message
from slotagent.runner_doctor import diagnose
from slotagent.runner_profiles import load_profile
from slotagent.runner_run import main as run
from slotagent.runner_signing import RunnerServerURLPolicyError

COMPANY = {"openai": "OpenAI", "anthropic": "Anthropic", "google": "Google", "deepseek": "DeepSeek"}
POLL_SEC = 5
OUTAGE = ("[SERVER_UNREACHABLE]", "[SERVER_TIMEOUT]", "[SERVER_UNAVAILABLE]")   # 서버를 교체하는 동안에도 나옴


def ask(what: str) -> str:
    """붙여 넣은 글자는 화면에 안 보임."""
    if not sys.stdin.isatty():
        raise SystemExit(f"{what}을(를) 물어볼 수 없는 창입니다. PowerShell 창에서 실행해 주세요.")
    while True:
        if value := getpass.getpass(f"{what}을(를) 붙여 넣고 Enter (글자는 안 보입니다): ").strip():
            print("받았습니다.")
            return value


def link(url: str, profile: str) -> None:
    try:
        load_profile(profile, url)
    except RunnerServerURLPolicyError:
        raise SystemExit("--base-url 에는 https:// 로 시작하는 사이트 주소를 적어 주세요.") from None
    except RunnerDiagnosticError as exc:
        if exc.code not in ("PROFILE_NOT_FOUND", "PROFILE_INVALID"):
            raise SystemExit(SAY.get(exc.code) or diagnostic_message(exc.code)) from None
        connect(url, profile, ask("웹에서 받은 연결 코드"))


def choose() -> list[str]:
    """화면이 회사를 안 알려 준 때. 키가 이미 있으면 안 물음."""
    if any(os.environ.get(name, "").strip() for name in KEY_NAMES.values()):
        return []
    if not sys.stdin.isatty():
        raise SystemExit("--provider 뒤에 모델 회사를 적어 주세요: " + ", ".join(KEY_NAMES))
    names = list(KEY_NAMES)
    print("이 에이전트는 어느 회사 모델을 쓰나요?")
    for no, name in enumerate(names, 1):
        print(f"  {no}. {COMPANY[name]}")
    while True:
        answer = input("번호를 적고 Enter: ").strip()
        if answer in map(str, range(1, len(names) + 1)):
            return [names[int(answer) - 1]]


class Screen:
    """run 이 쉴 때마다 찍는 줄은 감추고 보낸 풀이만 셈. 나머지는 그대로 보여 줌."""

    def __init__(self, stream, count: list[int]):
        self.stream, self.count, self.seen, self.hid = stream, count, "", False

    def write(self, text: str) -> int:
        self.seen += text
        if text.startswith("Submitted trial"):
            self.count[0] += 1
            text = f"{self.count[0]}번째 풀이를 보냈습니다."
        elif text.startswith(("No work available", "Run complete", *OUTAGE)):
            self.hid = True
            return 0
        elif text == "\n" and self.hid:   # 감춘 줄의 줄바꿈
            self.hid = False
            return 0
        self.hid = False
        return self.stream.write(text)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def solve(argv: list[str]) -> None:
    """Ctrl+C 까지 풀이를 받음. 서버가 잠깐 끊긴 것은 기다렸다 다시 함(보내지 못한 풀이는 run 이 이어서 보냄)."""
    count, down = [0], None
    while True:
        before, err = count[0], Screen(sys.stderr, count)
        try:
            with redirect_stdout(Screen(sys.stdout, count)), redirect_stderr(err):
                run(argv)
            down = None
        except SystemExit as exc:
            if exc.code == 130:
                raise KeyboardInterrupt from None
            if not err.seen.startswith(OUTAGE):
                raise
            if down is None:
                down = time.monotonic()
                print("서버에 연결이 안 됩니다. 다시 연결하고 있습니다.", flush=True)
            elif time.monotonic() - down > OUTAGE_SEC:
                raise SystemExit("서버에 연결하지 못했습니다. 인터넷을 확인하고 같은 명령을 다시 실행해 주세요.") from None
        if count[0] > before:
            print("받은 문제를 다 풀었습니다. 결과는 웹에서 보세요. 새 비교를 기다립니다. 끝내려면 Ctrl+C 를 누르세요.", flush=True)
        time.sleep(POLL_SEC)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="slotagent-runner start", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--profile", required=True, help="이 PC 에 저장할 연결 이름. 에이전트마다 달라야 함")
    parser.add_argument("--provider", action="append", choices=sorted(KEY_NAMES), help="에이전트가 쓰는 모델 회사. 여러 곳이면 여러 번. 비우면 물어봄")
    parser.add_argument("--mcp-server", action="append", default=[], help="필요한 도구 서버 이름. 이 이름으로 설정 파일을 찾음")
    parser.add_argument("--mcp-config", type=Path, help="MCP 설정 파일. 비우면 찾아봄")
    args = parser.parse_args(argv)
    try:
        link(args.base_url, args.profile)
        for provider in args.provider or choose():
            if not os.environ.get(KEY_NAMES[provider], "").strip():
                os.environ[KEY_NAMES[provider]] = ask(f"{COMPANY[provider]} 모델 키")
        rest = ["--base-url", args.base_url, "--profile", args.profile]
        if args.mcp_config:
            rest += ["--mcp-config", str(args.mcp_config)]
        elif args.mcp_server:
            rest = eng_find_mcp.fill([*rest, *(part for name in args.mcp_server for part in ("--mcp-server", name))])
        config = Path(rest[rest.index("--mcp-config") + 1]) if "--mcp-config" in rest else None

        def failed():
            return [c for c in diagnose(args.base_url, None, config, None, profile=args.profile) if c.status == "FAIL"]

        bad = failed()
        if any("[RUNNER_UNAUTHORIZED]" in c.message for c in bad):
            print("저장한 연결이 끊겼습니다(다른 곳에서 다시 연결했거나 해제함). 웹에서 새 연결 코드를 받아 주세요.")
            connect(args.base_url, args.profile, ask("새 연결 코드"))
            bad = failed()
        if bad:
            raise SystemExit("\n".join(["준비가 덜 됐습니다. 아래를 고치고 같은 명령을 다시 실행해 주세요.", *(f"- {c.name}: {c.message}" for c in bad)]))
        print("준비됐습니다. 웹에서 비교를 시작하면 저절로 풉니다. 이 창을 켜 두세요. 끝내려면 Ctrl+C 를 누르세요.", flush=True)
        solve(rest)
    except (KeyboardInterrupt, EOFError):
        print("\n러너를 껐습니다. 같은 명령으로 다시 켤 수 있습니다.")
    return 0


def python_for(path: Path) -> str:
    """에이전트 옆(위로 두 폴더까지)의 가상환경, 없으면 이 PC 의 파이썬. 윈도우의 python 은 스토어로 보내는 빈 껍데기일 수 있어 돌려 봄."""
    for folder in path.parents[:3]:
        for name in (".venv", "venv"):
            if (exe := folder / name / "Scripts/python.exe").is_file():
                return str(exe)
    for name in ("python", "py"):
        if (exe := shutil.which(name)) and subprocess.run([exe, "--version"], capture_output=True, stdin=subprocess.DEVNULL).returncode == 0:
            return name
    raise ValueError("이 PC 에서 파이썬을 찾지 못했습니다. 에이전트를 돌리는 가상환경(.venv)을 파일 옆에 두거나 파이썬을 설치해 주세요.")


def command_for(answer: str) -> list[str]:
    """끌어다 놓은 파일 → 실행 명령. 못 쓰면 ValueError(까닭)."""
    text = answer.strip().removeprefix("& ").strip("\"' ")   # PowerShell 은 끌어다 놓으면 & '경로' 로 넣기도 함
    if text.lower() == "codex":
        return ["codex"]
    path = Path(text).expanduser()
    if not text or not path.is_file():
        raise ValueError("파일을 찾지 못했습니다.")
    path, kind = path.absolute(), path.suffix.lower()
    if kind == ".exe":
        return [str(path), "{mcp_url}"]
    if kind == ".py":
        return [python_for(path), str(path), "{mcp_url}"]
    if kind == ".ps1":
        return ["powershell", "-NoProfile", "-File", str(path), "{mcp_url}"]
    if kind in (".js", ".mjs"):
        if shutil.which("node") is None:
            raise ValueError("이 PC 에서 node 를 찾지 못했습니다. Node.js 를 설치하고 창을 새로 열어 주세요.")
        return ["node", str(path), "{mcp_url}"]
    raise ValueError(".py, .js, .mjs, .ps1, .exe 파일만 됩니다. 다르게 실행하는 에이전트는 웹의 '직접 설정하기'를 쓰세요.")


def ask_command() -> list[str]:
    while True:
        try:
            return command_for(input("에이전트 실행 파일을 이 창에 끌어다 놓고 Enter (Codex 면 codex 라고 적기): "))
        except ValueError as exc:
            print(exc)


def ask_companies() -> list[str]:
    names = list(KEY_NAMES)
    print("이 에이전트는 어느 회사 모델을 쓰나요?")
    for no, name in enumerate(names, 1):
        print(f"  {no}. {COMPANY[name]}")
    print(f"  {len(names) + 1}. 키가 필요 없음")
    while True:
        picked = set(input("번호를 적고 Enter (여러 개면 1,2): ").replace(",", " ").split())
        if picked == {str(len(names) + 1)}:
            return []
        if picked and picked <= set(map(str, range(1, len(names) + 1))):
            return [names[int(no) - 1] for no in sorted(picked)]


def link_again(url: str, profile: str, code: str) -> None:
    """이미 쓴 코드여도 이 PC 에 저장한 연결이 있으면 그대로 켬. 그래서 웹의 같은 명령을 다시 쳐도 됨."""
    try:
        connect(url, profile, code)
    except SystemExit as exc:
        if str(exc) != SAY["LINK_CODE_INVALID"]:
            raise
        try:
            connect(url, profile, None)
        except SystemExit:
            raise exc from None


def agent(argv: list[str]) -> int:
    """--agent-version 없이 켠 agent. 실행 파일·모델 회사·키를 물어 나머지 옵션을 채움."""
    parser = argparse.ArgumentParser(prog="slotagent-runner agent", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--code")
    args, rest = parser.parse_known_args(eng_cli_runner.join_code(argv))
    if not sys.stdin.isatty():
        raise SystemExit("물어볼 수 없는 창입니다. PowerShell 창에서 실행하거나 --agent-version 과 실행 명령을 적어 주세요.")
    try:
        command = ask_command()
        companies = ["openai"] if command == ["codex"] else ask_companies()
        for name in companies:
            if not os.environ.get(KEY_NAMES[name], "").strip():
                os.environ[KEY_NAMES[name]] = ask(f"{COMPANY[name]} 모델 키")
        keys = [KEY_NAMES[name] for name in companies]
        if args.code:
            link_again(args.url, args.profile, args.code)
        version = eng_cli_runner.prepare(command, keys)[1].removeprefix("sha256:")[:7]   # 파일이 바뀌면 이름도 바뀜
        asyncio.run(eng_cli_runner.main(["--url", args.url, "--profile", args.profile, "--wait", "inf", *rest, "--agent-version", version,
                                         *(part for key in keys for part in ("--pass-env", key)), "--", *command]))
    except (KeyboardInterrupt, EOFError):
        print("\n러너를 껐습니다. 같은 명령으로 다시 켤 수 있습니다.")
    return 0
