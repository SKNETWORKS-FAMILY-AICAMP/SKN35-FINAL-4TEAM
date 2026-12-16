"""기준형 A: 팩 지시문 + 도구 50개를 쓰는 단일 에이전트. 실험 7~16 의 A 와 같은 실행 설정 (submit_answer·도구 호출 강제)."""

from run_pilot_1205 import PACK

ROLES = {"agent": {"instructions": (PACK / "practice/instructions.txt").read_text(encoding="utf-8"),
                   "runtime": {"answer_tool": True, "require_tool_call": True}}}


def flow(prompt, ask):
    return ask("agent", prompt)
