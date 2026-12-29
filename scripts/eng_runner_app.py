"""SlotAgent 러너. 내 PC 에서 에이전트를 돌려 시험합니다.

  slotagent-runner agent ...               내 에이전트(실행 프로그램)를 그대로 시험. 내 실제 도구는 --own-tasks
  slotagent-runner tools|draft|compare ... 내 도구 읽기, 문제 만들기, 설정으로 비교
  slotagent-runner start ...               설정 파일로 등록한 에이전트. 연결·키·점검·풀이를 한 번에
  slotagent-runner login|doctor|run ...    start 가 하는 일을 하나씩

명령마다 뒤에 --help 를 붙이면 자세한 설명이 나옵니다.
"""

from __future__ import annotations

import asyncio
import sys


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):   # 결과를 파일로 보낼 때 윈도우 기본 글자표로 못 적는 글자가 있어도 멈추지 않게
        stream.reconfigure(errors="replace")
    command = argv[0] if argv else ""
    if command == "agent":
        if not any(arg in ("-h", "--") or arg.startswith(("--help", "--agent-version")) for arg in argv):
            import eng_runner_start

            return eng_runner_start.agent(argv[1:])
        import eng_cli_runner

        asyncio.run(eng_cli_runner.main(argv[1:]))
        return 0
    if command in ("tools", "draft", "compare"):
        import eng_customer_eval

        return eng_customer_eval.main(argv)
    if command == "start":
        import eng_runner_start

        return eng_runner_start.main(argv[1:])
    if command in ("login", "doctor", "run"):
        from slotagent.runner import main as runner

        if command != "login":
            import eng_find_mcp

            argv = [command, *eng_find_mcp.fill(argv[1:])]
        return runner(argv) or 0
    print(__doc__, file=sys.stdout if command in ("-h", "--help") else sys.stderr)
    return 0 if command in ("-h", "--help") else 2


if __name__ == "__main__":
    raise SystemExit(main())
