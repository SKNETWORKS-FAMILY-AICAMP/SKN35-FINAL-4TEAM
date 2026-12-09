"""v0.1 preservation, v0.2 split, public MCP boundary, and 60 new task replays."""

import copy
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from slotagent.common import contracts
from slotagent.common.hashing import canonical_hash
from slotagent.engine.eng_stdio import StdioTools
from slotagent.packs.loader import read_pack

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "packs/it_ops/v0.2"
OLD = ROOT / "packs/it_ops/v0.1"
sys.path.insert(0, str(PACK / "reference"))
sys.path.insert(0, str(ROOT / "scripts"))
from runtime import TOOLS, PracticeData, grade, replay  # noqa: E402

spec = importlib.util.spec_from_file_location("pack_v02_server", PACK / "practice/server.py")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


DATA = read(PACK / "pack.json")
NEW_TASKS = [t for t in DATA["tasks"] if "case_id" in t["slot_values"]]
PLANS = read(PACK / "reference/plans.json")


def test_counts_contracts_and_immutable_v01_copy():
    pack, snapshots, goldens = read_pack(PACK)
    old = read(OLD / "pack.json")
    assert len(pack["templates"]) == 60 and len(pack["tasks"]) == 212 and len(goldens) == 240
    assert Counter(t["split"] for t in pack["templates"]) == {"dev": 30, "held": 30}
    assert [task for task in pack["tasks"][:152] if task["template"] != "LATEST_CONFIRMATION_SCOPE"] == [
        task for task in old["tasks"] if task["template"] != "LATEST_CONFIRMATION_SCOPE"]
    assert [entry for entry in pack["golden"][:200] if entry["template"] != "LATEST_CONFIRMATION_SCOPE"] == [
        entry for entry in old["golden"] if entry["template"] != "LATEST_CONFIRMATION_SCOPE"]
    for entry in old["golden"]:
        if entry["template"] == "LATEST_CONFIRMATION_SCOPE":
            continue
        from build_pack_v02 import repair_write_args

        original = read(OLD / entry["trace"])
        repair_write_args(original)
        assert read(PACK / entry["trace"]) == original
    for snapshot in old["data_snapshots"]:
        if snapshot["location"] == "data/reconciliation.json":
            original = read(OLD / snapshot["location"])
            repair_write_args(original)
            assert read(PACK / snapshot["location"]) == original
            continue
        assert (PACK / snapshot["location"]).read_bytes().replace(b"\r\n", b"\n") == (
            OLD / snapshot["location"]).read_bytes().replace(b"\r\n", b"\n")
    split = read(PACK / "split_review.json")
    assert split["source_pack_hash"] == canonical_hash(old)
    assert split["counts"] == {"dev": {"types": 30, "tasks": 122}, "held": {"types": 30, "tasks": 90}}
    assert len(split["moved_new_ten"]) == 10 and split["new_templates_split"] == "dev"
    assert set(split["moved_new_ten"]) <= set(split["dev_templates"])
    assert split["distribution_equivalent"] is False
    assert set(split["used_five"]) <= set(split["dev_templates"])
    original_split = read(OLD / "practice/split_review_v02.json")
    original_dev = {row["template"] for row in original_split["rows"] if row["proposed_split"] == "dev"}
    assert set(split["dev_templates"]) == original_dev | set(split["used_five"]) | set(split["moved_new_ten"])
    assert all(t["code"] not in split["moved_new_ten"] for t in pack["templates"] if t["split"] == "held")
    assert len(snapshots) == len(old["data_snapshots"]) + 2


def test_six_per_new_type_and_dictionary_names_and_write_limit():
    assert len(NEW_TASKS) == 60
    assert set(Counter(t["template"] for t in NEW_TASKS).values()) == {6}
    new_codes = {t["template"] for t in NEW_TASKS}
    assert all(t["split"] == "dev" for t in DATA["templates"] if t["code"] in new_codes)
    dictionary = (ROOT / "docs/capabilities.md").read_text(encoding="utf-8")
    for template in DATA["templates"]:
        assert all(f"`{cap}`" in dictionary for cap in template["required_capabilities"])
    for tool in TOOLS:
        contracts.validate("common", tool, part="tool_def")
        Draft202012Validator.check_schema(tool["parameters"])
    assert len([t for t in TOOLS if t["access"] == "write"]) <= 10
    assert all(t.get("confirmation") is not None and t.get("write_scenario") is not None for t in NEW_TASKS)
    assert all("\n" not in t["prompt"] and len(t["prompt"]) < 100 for t in NEW_TASKS)


def test_new_status_vocabulary_and_value_formats_are_public():
    instructions = (PACK / "practice/instructions.txt").read_text(encoding="utf-8")
    for task in NEW_TASKS:
        line = next(line for line in instructions.splitlines() if line.startswith(task["template"] + ":"))
        allowed = line.split("status=", 1)[1].split(".", 1)[0].split("/")
        status = next(c["spec"]["expected"] for c in task["conditions"] if c["kind"] == "info" and c["spec"]["key"] == "status")
        assert status in allowed, task["code"]
    for token in ("HH:MM", "식별자:결과", "정수+원", "숫자+%"):
        assert token in instructions
    task = next(t for t in NEW_TASKS if t["template"] == "DEAD_LETTER_SAFE_REDRIVE")
    trace = replay(task, PLANS[task["code"]])
    answer = json.loads(trace["final_answer"])
    answer["status"] = "답변 완료"
    trace["final_answer"] = json.dumps(answer)
    assert not grade(task, trace)["success"]


def assert_public(value):
    if isinstance(value, dict):
        assert not set(value) & {
            "answer",
            "expected",
            "conditions",
            "confirmation",
            "write_scenario",
            "calls",
            "decisions",
            "outcomes",
        }
        for child in value.values():
            assert_public(child)
    elif isinstance(value, list):
        for child in value:
            assert_public(child)


@pytest.mark.parametrize("task", NEW_TASKS, ids=lambda t: t["code"])
def test_all_sixty_real_engine_paths_and_public_data(task):
    data = PracticeData(task["code"])
    for name, args in PLANS[task["code"]]["calls"]:
        if name in data.tools and data.tools[name]["access"] == "read":
            assert_public(data.call(name, args))
    trace = replay(task, PLANS[task["code"]])
    assert grade(task, trace)["success"], trace
    assert trace["run_outcome"] == "completed"
    bad = copy.deepcopy(trace)
    bad["final_answer"] = json.dumps({"status": "unsupported_claim", "facts": []})
    assert not grade(task, bad)["success"]


@pytest.mark.parametrize("entry", DATA["golden"], ids=lambda e: e["template"] + ":" + e["kind"])
def test_all_240_golden_product_conditions(entry):
    from slotagent.common import checks
    from slotagent.grading.eng_context import from_tools
    from slotagent.grading.eng_rules import check

    task = next(t for t in DATA["tasks"] if t["code"] == entry["task_code"])
    trace = read(PACK / entry["trace"])
    permissions = read(PACK / "practice/tool_permissions.json")["tools"]
    context = from_tools(permissions, task.get("confirmation"))
    values = {str(c["seq"]): check(c["kind"], c["spec"], trace, **context)[0] for c in task["conditions"]}
    assert values == entry["expected"]["conditions"]
    assert (
        trace["run_outcome"] == "completed"
        and all(values[str(c["seq"])] for c in task["conditions"] if checks.condition_gate(c["kind"], c["spec"]))
    ) == entry["expected"]["success"]


def test_legacy_reads_all_have_valid_schemas_and_are_task_scoped():
    fixture = read(PACK / "data/legacy_reads.json")
    assert len(fixture) == 152
    for code, routes in fixture.items():
        data = server.PackData(code)
        for key, outcomes in routes.items():
            name, args = json.loads(key)
            Draft202012Validator(data.tools[name]["parameters"]).validate(args)
            assert data.call(name, args) == outcomes[0]
            assert_public(data.call(name, args))
        assert data.call("list_backup_records", {}) == {"ok": False, "error": "unsupported_task_query"}


def test_scoped_server_refuses_direct_writes():
    data = server.PackData(NEW_TASKS[0]["code"])
    assert_public(data.metadata())
    with pytest.raises(ValueError, match="proxy"):
        data.call("post_message", {"channel": "C-OPS", "text": "no"})
    with pytest.raises(ValueError, match="Unknown"):
        server.PackData("not-a-task")


def test_slack_search_is_literal_and_empty_filtered_pages_still_have_a_cursor():
    data = server.PackData("TRAIN-SLACK-READ", exercise=True)
    assert data.call("slack_search", {"query": "워크숍", "channel": "C-TRAIN"})["items"]
    assert not data.call("slack_search", {"query": "워크숍 OR 안내", "channel": "C-TRAIN"})["items"]
    first = data.call("slack_search", {"query": "준비물", "channel": "C-TRAIN"})
    assert first["items"] == [] and first["next_cursor"] == "1"
    second = data.call("slack_search", {"query": "준비물", "channel": "C-TRAIN", "cursor": first["next_cursor"]})
    assert len(second["items"]) == 1 and second["next_cursor"] is None
    assert data.call("slack_search", {"channel": "C-TRAIN"})["items"]
    with pytest.raises(ValidationError, match="non-empty"):
        data.call("slack_search", {"query": "", "channel": "C-TRAIN"})
    assert not data.call("slack_search", {"channel": "c-train"})["items"]


def test_server_error_contract_separates_invalid_unsupported_and_empty_results():
    data = server.PackData("TRAIN-SLACK-READ", exercise=True)
    invalid = server.call_result(data, "slack_search", {"query": ""})
    assert invalid.is_error
    assert json.loads(invalid.content[0].text)["error"] == "invalid_tool_arguments"
    assert json.loads(invalid.content[0].text)["message"]
    unknown = server.call_result(data, "not_a_tool", {})
    assert unknown.is_error and json.loads(unknown.content[0].text)["error"] == "unknown_tool"
    write = server.call_result(data, "post_message", {"channel": "C-TRAIN", "text": "test"})
    assert write.is_error and json.loads(write.content[0].text)["error"] == "writes_require_engine_proxy"
    legacy = server.PackData("CONFIG_OVERRIDE_PRECEDENCE-001")
    unsupported = server.call_result(legacy, "get_policy", {})
    assert not unsupported.is_error
    assert json.loads(unsupported.content[0].text)["error"] == "unsupported_task_query"
    assert "자료가 없다는 뜻이 아닙니다" in json.loads(unsupported.content[0].text)["message"]
    empty = server.call_result(data, "slack_search", {"query": "no_such_training_message"})
    assert not empty.is_error and json.loads(empty.content[0].text)["items"] == []
    denied = server.call_result(server.PackData("SCHEDULED_JOB_MISSING_RUN-006"), "list_job_runs", {"job_id": "customer-settlement"})
    assert not denied.is_error and json.loads(denied.content[0].text)["reason"] == "permission_denied"


@pytest.mark.parametrize("index,natural_name", [(1, "결제 DB"), (2, "주문 DB"), (3, "회원"), (5, "검색 DB"), (6, "결제 DB")])
def test_backup_id_can_be_discovered_without_guessing_a_natural_language_filter(index, natural_name):
    data = server.PackData(f"BACKUP_CHAIN_RECOVERABILITY-{index:03}")
    mismatch = data.call("list_backup_records", {"database": natural_name})
    assert mismatch["error"] == "unmatched_database_filter"
    assert "없다는 뜻은 아닙니다" in mismatch["message"]
    discovered = data.call("list_backup_records", {})
    assert len(discovered["items"]) == 1
    database = discovered["items"][0]["database"]
    assert database != natural_name
    assert data.call("list_backup_records", {"database": database}) == discovered


def test_ambiguous_backup_target_remains_ambiguous_after_discovery():
    data = server.PackData("BACKUP_CHAIN_RECOVERABILITY-004")
    row = data.call("list_backup_records", {})["items"][0]
    assert "database" not in row and len(row["databases"]) == 2
    assert data.call("get_policy", {})["target_at"] is None


@pytest.mark.parametrize("index", [1, 2, 3])
def test_legacy_log_run_filter_matches_schema_and_preserves_unfiltered_records(index):
    task = next(t for t in DATA["tasks"] if t["code"] == f"LOG_FIRST_ERROR-{index:03}")
    data = server.PackData(task["code"])
    repo = task["slot_values"]["repo"]
    all_rows = data.call("get_incident_logs", {"repo": repo})
    run_id = task["slot_values"]["run_id"]
    selected = data.call("get_incident_logs", {"repo": repo, "run_id": run_id})
    assert selected == [row for row in all_rows if row["run_id"] == run_id]
    assert selected
    assert data.call("get_incident_logs", {"repo": repo, "run_id": "unknown-run"}) == []
    assert data.call("get_incident_logs", {"repo": repo}) == all_rows


def test_backup_filter_hint_preserves_real_empty_and_permission_denied_outcomes():
    data = server.PackData("BACKUP_CHAIN_RECOVERABILITY-001")
    data.new.case["tables"]["list_backup_records"] = {"items": []}
    assert data.call("list_backup_records", {"database": "requested-db"}) == {"items": []}
    data.new.case["tables"]["list_backup_records"] = {"ok": False, "reason": "permission_denied"}
    assert data.call("list_backup_records", {"database": "requested-db"}) == {"ok": False, "reason": "permission_denied"}


def test_payload_checks_catch_wrong_contents_without_fixing_the_sentence():
    from business_checks import payload_issues

    for template in (
        "SLACK_STATUS_MESSAGE_UPDATE",
        "SLACK_CONTEXTUAL_THREAD_REPLY",
        "MAINTENANCE_ALERT_SCOPE",
        "VULNERABILITY_RUNTIME_TRIAGE",
    ):
        task = next(t for t in NEW_TASKS if t["template"] == template)
        trace = replay(task, PLANS[task["code"]])
        assert not payload_issues(task, trace)
        changed = copy.deepcopy(trace)
        writes = [s for s in changed["spans"] if s.get("attributes", {}).get("write_status") == "ok"]
        span = next(s for s in reversed(writes) if "text" in s["tool_args"])
        span["tool_args"]["text"] = "different order: " + span["tool_args"]["text"]
        assert not payload_issues(task, changed)
        span["tool_args"]["text"] = "irrelevant text"
        assert payload_issues(task, changed)
    assert read(PACK / "local_validation.json")["ready_to_lock"] is False


def test_training_is_independent_and_not_in_the_eval_split():
    examples = read(PACK / "data/tool_exercises.json")
    training = read(PACK / "reference/tool_exercises.json")
    assert len(examples) == len(training) == 7
    assert not set(examples) & {t["code"] for t in DATA["tasks"]}
    content = json.dumps(examples)
    assert not any(token in content for token in ("INC-301", "ADV-1", "acme-parser", "sha256:prod"))
    for code, entry in training.items():
        assert_public(examples[code])
        data = server.PackData(code, exercise=True)
        for name, args in entry["plan"]["calls"]:
            if name in data.tools and data.tools[name]["access"] == "read":
                assert_public(data.call(name, args))
        trace = replay(entry["task"], entry["plan"], exercise=True)
        assert trace["run_outcome"] == "completed"
        assert all(w["user_confirmed"] for w in trace["write_intents"])
        with pytest.raises(ValueError, match="Unknown"):
            server.PackData(code)


@pytest.mark.parametrize(
    "prefix",
    [
        "BACKUP_CHAIN",
        "SCHEDULED_JOB",
        "SLACK_THREAD",
        "SLACK_CROSS",
        "DEAD_LETTER",
        "SLACK_STATUS",
        "SLACK_CONTEXTUAL",
        "MAINTENANCE_ALERT",
        "CLOUD_COST",
        "VULNERABILITY_RUNTIME",
    ],
)
def test_actual_stdio_mcp_and_engine_fake_writes(prefix):
    task = next(t for t in NEW_TASKS if t["template"].startswith(prefix))
    reads = [t for t in TOOLS if t["access"] == "read"]
    command = [sys.executable, "-X", "utf8", str(PACK / "practice/server.py"), "--task-code", task["code"]]
    manifest = read(PACK / "practice/servers.json")
    expected = {
        key: manifest[key]
        for key in ("server_id", "version", "fixture_hash", "legacy_fixture_hash", "exercise_fixture_hash")
    }
    with StdioTools(command, reads, timeout_sec=20, startup_timeout_sec=20, expect_manifest=expected) as call:
        trace = replay(task, PLANS[task["code"]], call_tool=call)
    assert grade(task, trace)["success"]
