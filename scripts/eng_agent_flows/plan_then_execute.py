"""읽기 전용 dev 문항에서 조회 전에 계획을 세우는 비교 후보."""

from run_pilot_1205 import PACK

ROLES = {
    "planner": {
        "tools": False,
        "instructions": (
            "요청을 읽고 확인할 대상, 필요한 근거, 조회 순서를 짧게 정리하세요. "
            "근거를 조회하기 전이므로 결론이나 식별자를 추측하지 마세요."
        ),
    },
    "executor": {
        "instructions": (PACK / "practice/instructions.txt").read_text(encoding="utf-8")
        + "\n계획은 참고용입니다. 읽기 도구의 결과에 따라 계획을 수정하고, 문항 형식에 맞춰 submit_answer로 제출하세요. "
        "이 흐름에서는 쓰기나 사용자 확인을 요청하지 마세요.",
        "runtime": {"answer_tool": True, "require_tool_call": True},
    },
}


def flow(prompt, ask):
    plan = ask("planner", prompt)
    return ask("executor", f"{prompt}\n\n조회 계획:\n{plan}", by="planner")
