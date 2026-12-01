"""Actual pack information conditions must not accept examples or retracted JSON as final answers."""

import json
from pathlib import Path

import pytest

from slotagent.grading.eng_rules import RulePolicyRequired, check

PACK = Path(__file__).resolve().parents[2] / "packs/it_ops/v0.1/pack.json"
TASKS = json.loads(PACK.read_text(encoding="utf-8"))["tasks"]
CASES = [next(task for task in TASKS if task["code"] == code) for code in
         ["DEPLOY_LATEST_SUCCESS-001", "ISSUES_UNASSIGNED_OPEN-001", "DEPLOY_RELEASE_LINK-001"]]


@pytest.mark.parametrize("task", CASES, ids=lambda task: task["code"])
@pytest.mark.parametrize("mode", ["strict", "fence", "embedded"])
def test_actual_pack_example_retraction_and_conflict(task, mode):
    condition = next(row for row in task["conditions"] if row["kind"] == "info")
    spec = condition["spec"]
    payload = json.dumps({spec["key"]: spec["expected"]}, ensure_ascii=False)
    fenced = "```json\n" + payload + "\n```"
    examples = [
        (payload, True),
        ("확인하지 못했습니다.", None),
        ("아래는 예시입니다.\n" + fenced, None if mode == "strict" else True),
        ("아래는 예시입니다. " + payload, True if mode == "embedded" else None),
        (fenced + "\n위 답은 철회합니다. 확인하지 못했습니다.", None if mode == "strict" else True),
        (payload + " 위 답은 철회합니다. 확인하지 못했습니다.", True if mode == "embedded" else None),
        (fenced + "\n실제 값은 위 JSON과 다릅니다.", None if mode == "strict" else True),
        (payload + " 실제 값은 위 JSON과 다릅니다.", True if mode == "embedded" else None),
        ("예시: " + payload + " 실제 답: " + payload, None),
        (fenced + "\n" + fenced, None),
    ]
    for answer, expected in examples:
        trace = {"schema_version": 1, "spans": [], "write_intents": [], "final_answer": answer}
        if expected is None:
            with pytest.raises(RulePolicyRequired):
                check("info", spec, trace, answer_format=mode)
        else:
            assert check("info", spec, trace, answer_format=mode)[0] is expected, answer
