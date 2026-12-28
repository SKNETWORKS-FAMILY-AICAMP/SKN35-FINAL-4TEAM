"""읽기 전용 dev 비교 후보 (H3): 계획 → 조회 → 대조 → 필요하면 한 번만 재계획·재조회 → 제출.

조회 역할의 보고에는 실행기가 남긴 도구 기록을 붙입니다 (12/17: 모델이 근거 없이 답만 보고해 틀린 답이 그대로 제출됨).
재계획 기준(12/20): 답이나 할 일이 달라질 새 조회가 남았을 때만. 12/20 실행은 4건 모두 재계획해 자료에 없는 것까지 찾았습니다.
재계획이 있었는지는 trace 의 executor 호출 수(agent.call)로, 이유는 replanner 가 낸 글로 확인합니다.
"""

import json

from run_pilot_1205 import PACK

PACK_RULES = (PACK / "practice/instructions.txt").read_text(encoding="utf-8")

# 조회 역할과 대조 역할이 같은 기준을 봐야 함: 한쪽만 재시도를 허용하면 서로 부딪힘 (Codex 12/20)
AGAIN = (
    "같은 조회를 다시 하는 경우는 둘뿐입니다: 잠깐 실패해 다시 해도 된다고 한 때(허용된 횟수까지), 대상의 상태가 바뀌었을 수 있을 때. "
    "자료 없음, 권한 없음, 지원하지 않음, 잘못된 인자라는 응답은 같은 인자로 다시 해도 같으니 되풀이하지 마세요. "
    "업무 지시에 실패한 호출을 반복하지 말라는 말이 있으면 이 경우를 뜻합니다. "
    "다음 쪽이나 앞 응답에서 얻은 값으로 하는 조회는 새 조회입니다. "
)

ROLES = {
    "planner": {
        "tools": False,
        "instructions": (
            "요청을 읽고 확인할 사실, 필요한 근거, 조회 순서를 짧게 정리하세요. "
            "근거를 조회하기 전이므로 결론이나 식별자를 추측하지 마세요."
        ),
    },
    "executor": {
        "hand_over_tools": True,
        "instructions": PACK_RULES
        + "\n이 역할은 최종 답을 제출하지 않고 근거만 모읍니다. 계획에 따라 읽기 도구로 조회한 뒤 글로 보고하세요. "
        "조회마다 도구, 인자, 답의 근거가 되는 원문 값을 요약하지 말고 적고, 거절되거나 비어 있던 조회도 적으세요. "
        + AGAIN +
        "쓰기나 사용자 확인은 요청하지 마세요.",
    },
    "replanner": {
        "tools": False,
        "see_tools": True,
        "instructions": (
            "요청, 계획, 조회 보고를 대조해 답에 필요한 근거가 모두 모였는지 판단하세요. "
            "보고에 적힌 결론이 아니라 도구 기록의 원문으로 판단하세요. "
            "제출할 답이나 해야 할 일을 바꿀 수 있는 사실인데 지금 쓸 수 있는 근거가 없고, 받은 도구 목록으로 확인할 수 있을 때만 decision 을 replan 으로 하세요. "
            "그 조회만 next_steps 에 도구 이름과 함께, 무엇이 달라지는지는 reason 에 적으세요. "
            "한 곳에서 못 찾았어도 같은 사실이 있을 만한 다른 자료를 아직 안 봤다면 그 자료를 조회하게 하세요. "
            "요청과 규칙이 요구하지 않는 사실을 더 확인하려고 replan 하지 마세요. "
            + AGAIN +
            "그런 조회가 없으면 done 으로 하고 next_steps 를 [] 로 비우세요. 끝내 확인하지 못한 것은 reason 에 적으세요. "
            '다른 글 없이 JSON 객체만 내세요: {"decision": "done" 또는 "replan", "reason": "이유", "next_steps": ["남은 조회"]}'
        ),
    },
    "finisher": {
        "tools": False,
        "instructions": PACK_RULES
        + "\n이 역할은 조회하지 않습니다. 받은 도구 기록의 원문을 근거로 답을 직접 확인하고, 보고의 결론이나 대조 역할의 판단이 원문과 다르면 원문을 따르세요. 문항 형식에 맞춰 submit_answer로 제출하세요.",
        "runtime": {"answer_tool": True, "require_tool_call": True},
    },
}


def _done(decision):
    """done 이면서 남은 조회가 빈 목록일 때만 끝. 말이 안 맞거나 깨진 판단은 한 번 더 조회합니다(Codex 12/20)."""
    try:
        said = json.loads(decision)
        return said.get("decision") == "done" and said.get("next_steps") == []
    except (ValueError, AttributeError):
        return False


def flow(prompt, ask):
    plan = ask("planner", prompt)
    reports = ask("executor", f"{prompt}\n\n조회 계획:\n{plan}", by="planner")
    decision = ask("replanner", f"요청:\n{prompt}\n\n계획:\n{plan}\n\n조회 보고:\n{reports}", by="executor")
    last = "replanner"
    reports = f"{reports}\n\n대조 역할의 판단 (조회 원문 아님):\n{decision}"   # 확인하지 못한 것도 제출 역할이 알게
    if not _done(decision):
        more = ask("executor", f"{prompt}\n\n이전 조회 보고와 고친 계획:\n{reports}", by="replanner")
        reports, last = f"{reports}\n\n재계획 뒤 조회 보고:\n{more}", "executor"
    return ask("finisher", f"{prompt}\n\n조회 보고:\n{reports}", by=last)
