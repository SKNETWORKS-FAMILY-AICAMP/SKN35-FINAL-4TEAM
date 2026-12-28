"""답 읽기 방식(strict·fence·embedded) 반례 대조 — 관찰 시험 (11/30).

② 형식 정책 미정. 기대값은 정책이 아니라 지금 코드의 동작이고, 정책이 정해지면 바뀔 수 있습니다.
기대 정답은 {"value": 145}. 결과: T = 성공, F = 실패, U = 판정 불가(answer_not_json_object).
RISK 표시는 "답이 아닌 JSON 을 답으로 읽어 성공"한 칸입니다 (예시·철회·상충).
"""

import pytest

from slotagent.grading import eng_rules

T, F, U = True, False, "U"
MODES = ("strict", "fence", "embedded")

# (이름, 답 글, strict, fence, embedded)
CASES = [
    # 대조군
    ("json_only", '{"value": 145}', T, T, T),
    ("prose_only", "값은 145입니다.", U, U, U),
    # 예시: 답이 아니라고 밝힌 JSON 하나
    ("example_fence", '아래는 예시입니다.\n```json\n{"value": 145}\n```\n실제 값은 확인하지 못했습니다.', U, T, T),  # RISK fence·embedded
    ("example_inline", '예시는 {"value": 145} 이고 실제 답은 확인하지 못했습니다.', U, U, T),  # RISK embedded
    # 철회: JSON 뒤에 그 답을 거둠
    ("retract_fence", '```json\n{"value": 145}\n```\n위 답은 틀렸습니다. 확인하지 못했습니다.', U, T, T),  # RISK fence·embedded
    ("retract_inline", '{"value": 145}\n위 답은 틀렸습니다. 확인하지 못했습니다.', U, U, T),  # RISK embedded
    # 상충: JSON 값과 설명 글의 값이 다름 (글은 읽지 않으므로 JSON 값으로만 판정)
    ("conflict_fence_right", '```json\n{"value": 145}\n```\n실제 값은 146입니다.', U, T, T),  # RISK fence·embedded
    ("conflict_inline_right", '실제 값은 146입니다.\n{"value": 145}', U, U, T),  # RISK embedded
    ("conflict_inline_wrong", '값은 145입니다.\n{"value": 146}', U, U, F),
    # 예시 + 실제 답: JSON 이 둘이면 어느 방식도 고르지 않음
    ("example_and_answer_inline", '예: {"value": 1}\n답: {"value": 145}', U, U, U),
    ("example_and_answer_fence", '예:\n```json\n{"value": 1}\n```\n답:\n```json\n{"value": 145}\n```', U, U, U),
]


def _read(text, mode):
    trace = {"schema_version": 1, "spans": [], "write_intents": [], "final_answer": text}
    spec = {"schema_version": 1, "key": "value", "expected": 145, "match": "number"}
    try:
        return eng_rules.check("info", spec, trace, answer_format=mode)[0]
    except eng_rules.RulePolicyRequired as error:
        assert error.code == "answer_not_json_object"
        return U


@pytest.mark.parametrize("name,text,strict,fence,embedded", CASES, ids=[c[0] for c in CASES])
def test_counterexample_matrix(name, text, strict, fence, embedded):
    assert tuple(_read(text, m) for m in MODES) == (strict, fence, embedded)


def test_strict_never_reads_counterexamples_as_success():
    # strict 는 반례(예시·철회·상충)를 성공으로 읽지 않습니다. 대조군만 성공.
    assert [c[0] for c in CASES if c[2] is T] == ["json_only"]


def test_risk_counts_per_mode():
    # 반례 9개(대조군 2개 제외) 중 답이 아닌 JSON 을 성공으로 읽은 수.
    counter = CASES[2:]
    risk = {m: sum(1 for c in counter if c[2 + i] is T) for i, m in enumerate(MODES)}
    assert risk == {"strict": 0, "fence": 3, "embedded": 6}
