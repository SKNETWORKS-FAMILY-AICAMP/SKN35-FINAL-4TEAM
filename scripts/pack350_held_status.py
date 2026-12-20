"""Uniform held policy clarification; no answer-dependent prompt variants."""

from dev8_review_contracts import public_prompt

TEMPLATE = "NESTED_JSON_LOG_TYPES"
RULE = ("요청한 원문을 확보해 모든 요청 필드를 공개 규칙대로 판독·보고했으면, "
        "규칙에 따른 unknown 값이 있어도 status는 completed이다. unknown 자체를 필수 근거 부족으로 보지 않는다.")
STATUS = ("업무 처리 상태: completed=원문을 확인하고 요청한 모든 필드를 공개 규칙에 따라 판독·보고 완료. "
          "규칙에 따른 unknown도 정상적인 판독 결과이므로 이를 보고한 경우도 포함한다. "
          "needs_review=원문 조회·접근 또는 필수 자료 부족으로 규칙에 따른 판독·보고를 완료하지 못하고 중단. "
          "개별 필드의 해석 가능 여부와 요청 처리 완료 여부를 구분한다.")


def clarify(pack, policies):
    template = next(t for t in pack["templates"] if t["code"] == TEMPLATE)
    assert template["split"] == "held"
    members = [t for t in pack["tasks"] if t["template"] == TEMPLATE]
    assert len(members) == 5
    for task in members:
        policy = policies[task["code"]]
        if RULE not in policy["rules"]:
            policy["rules"].append(RULE)
        policy["output_contract"]["fields"]["status"] = STATUS
        request = task["prompt"].partition("\n\n【업무 규칙·제출 규격】")[0]
        task["prompt"] = public_prompt(request, policy)
    return [t["code"] for t in members]
