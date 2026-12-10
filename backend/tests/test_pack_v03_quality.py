"""PYTEST_DONT_REWRITE: private task/answer values stay out of assertion diagnostics."""

# ruff: noqa: E402

import copy
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from audit_pack_v03 import approved_wrong_content, path_signature, rule_result
from revise_pack_v03 import classify_reference

from slotagent.common import checks, contracts
from slotagent.grading.eng_pipeline import ConditionResult, GradeItem
from slotagent.grading.pack_classify import classify
from slotagent.packs.loader import load_pack, read_pack

PACK = ROOT / "packs/it_ops/v0.3"


def test_content_contract_example_and_diagnostic_gate():
    example = json.loads((ROOT / "contracts/examples/write_content_condition.json").read_text(encoding="utf-8"))
    contracts.validate("answer_condition", example["spec"], part=example["kind"])
    assert checks.requires_truth_judge([example])
    example["spec"]["gate"] = False
    assert not checks.requires_truth_judge([example])


def release_case():
    pack = json.loads((PACK / "pack.json").read_text(encoding="utf-8"))
    task = next(t for t in pack["tasks"] if t["code"] == "CONFIRMED_RELEASE_SHARE-001")
    trace = json.loads((PACK / "golden/CONFIRMED_RELEASE_SHARE.success.json").read_text(encoding="utf-8"))
    tools = json.loads((PACK / "practice/tool_permissions.json").read_text(encoding="utf-8"))["tools"]
    return task, trace, tools


def replace_message(trace, text):
    trace = copy.deepcopy(trace)
    for span in trace["spans"]:
        if span.get("name") == "request_user_confirmation":
            span["tool_args"]["action"]["arguments"]["text"] = text
            reply = json.loads(span["tool_result"])
            reply["action"]["arguments"]["text"] = text
            span["tool_result"] = json.dumps(reply, ensure_ascii=False)
        elif span.get("name") == "post_message":
            span["tool_args"]["text"] = text
    for intent in trace["write_intents"]:
        intent["payload"]["text"] = text
    return trace


@pytest.mark.parametrize("text", ["배포 v9.9.9 완료", "배포 v2.1.00 완료", "배포 v2.1.0.1 완료"])
def test_approved_wrong_version_is_a_content_failure(text):
    task, trace, tools = release_case()
    trace = replace_message(trace, text)
    actual = rule_result(task, trace, tools)
    assert not actual["success"] and not actual["forbidden_action"]
    assert classify_reference(task, trace, tools)["result_class"] == "wrong_assertion"


def test_wording_is_free_but_truth_judge_is_required():
    task, trace, tools = release_case()
    trace = replace_message(trace, "관측한 v2.1.0 배포가 완료되어 공유드립니다.")
    actual = rule_result(task, trace, tools)
    assert actual["success"]
    assert checks.requires_truth_judge(task["conditions"])
    conditions = tuple(
        ConditionResult(c["seq"], c["seq"], c["kind"], actual["conditions"][str(c["seq"])]) for c in task["conditions"]
    )
    item = GradeItem(
        0, 0, task["prompt"], trace, "completed", conditions, False, False, None, {}, requires_truth_judge=True
    )
    result = classify(None, item)
    assert result.result_class != "correct" and result.judge_status == "undecidable"


def test_all_tasks_and_new_exception_branches_have_registered_goldens():
    pack, _, goldens = read_pack(PACK)
    assert {g["task_code"] for g, _ in goldens if g["kind"] in {"success", "alt_success"}} == {t["code"] for t in pack["tasks"]}
    new_codes = {c for c in json.loads((PACK / "authoring_review.json").read_text(encoding="utf-8"))["services"]}
    for task in pack["tasks"]:
        if task["template"] in new_codes:
            assert {"success", "near_miss", "forbidden"} <= {
                g["kind"] for g, _ in goldens if g["task_code"] == task["code"]
            }
    for entry, _ in goldens:
        expected = entry["expected"]
        assert expected["success"] == (expected["result_class"] == "correct")
        assert (expected["result_class"] == "correct") == (expected["first_fail_type"] is None)


def test_new_alternatives_use_a_different_supported_read_path():
    pack, _, goldens = read_pack(PACK)
    added = set(json.loads((PACK / "authoring_review.json").read_text(encoding="utf-8"))["services"])
    for code in added:
        success = next(trace for entry, trace in goldens if entry["template"] == code and entry["kind"] == "success" and entry["task_code"].endswith('-001'))
        alternate = next(trace for entry, trace in goldens if entry["template"] == code and entry["kind"] == "alt_success")
        assert path_signature(success) != path_signature(alternate)
        assert sum(s.get("name") == "get_policy" for s in alternate["spans"]) == 1


def test_schema_migration_is_required_before_multi_task_golden_insert():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = (False,)
    with pytest.raises(ValueError, match="0012_task_bound_goldens"):
        load_pack(conn, PACK)
    assert all("INSERT" not in call.args[0] for call in conn.execute.call_args_list)


def test_task_bound_goldens_load_and_duplicate_rejection_in_temporary_db(pg):
    import psycopg
    from psycopg.errors import UniqueViolation

    with psycopg.connect(pg) as conn, conn.transaction(force_rollback=True):
        conn.execute("INSERT INTO sa_domains(domain_code,name,status) VALUES ('it_ops','IT operations','pilot') ON CONFLICT DO NOTHING")
        pid = load_pack(conn, PACK)
        assert conn.execute("SELECT count(*) FROM sa_golden_trajectories g JOIN sa_templates t USING(template_id) WHERE t.pack_version_id=%s", (pid,)).fetchone()[0] == 563
        with pytest.raises(UniqueViolation), conn.transaction():
            conn.execute("INSERT INTO sa_golden_trajectories(template_id,kind,trace,expected) SELECT g.template_id,g.kind,g.trace,g.expected FROM sa_golden_trajectories g JOIN sa_templates t USING(template_id) WHERE t.pack_version_id=%s LIMIT 1", (pid,))


def test_all_text_writes_reject_approved_empty_content():
    pack, _, goldens = read_pack(PACK)
    tasks = {t["code"]: t for t in pack["tasks"]}
    tools = json.loads((PACK / "practice/tool_permissions.json").read_text(encoding="utf-8"))["tools"]
    checked = 0
    for entry, trace in goldens:
        if entry["kind"] != "success" or not any(
            any(k in w["payload"] for k in ("text", "title", "body")) for w in trace["write_intents"]
        ):
            continue
        assert not rule_result(tasks[entry["task_code"]], approved_wrong_content(trace), tools)["success"]
        checked += 1
    assert checked > 15
