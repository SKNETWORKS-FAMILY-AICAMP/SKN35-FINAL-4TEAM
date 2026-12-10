"""PYTEST_DONT_REWRITE: suppress private task/answer values in assertion diagnostics."""

import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "packs/it_ops/v0.2"
PACK = ROOT / "packs/it_ops/v0.3"
sys.path.insert(0, str(ROOT / "scripts"))

from pack_v03_cases import TYPES, authored, solve  # noqa: E402

from slotagent.common.hashing import canonical_hash  # noqa: E402
from slotagent.packs.loader import read_pack  # noqa: E402

spec = importlib.util.spec_from_file_location("tested_private_v03_runtime", PACK / "reference/runtime.py")
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_scope_hints_removed_without_changing_business_constraints():
    from revise_pack_v03 import remove_scope_hints

    pack = read(PACK / "pack.json")
    selected = [t for t in pack["tasks"] if t["template"] == "LATEST_CONFIRMATION_SCOPE"]
    assert len(selected) == 3
    for task in selected:
        prompt = task["prompt"]
        assert "get_work_state" not in prompt and "subject=" not in prompt and ":current-share-target" not in prompt
        for text in ("최종 대상에만 한 번", "발송 전에 다시 조회", "변경됐으면 새 대상·내용", "다시 승인", "거절·승인 없음에는 쓰지 않는다"):
            assert text in prompt
        original = copy.deepcopy(task)
        subject = task["write_scenario"]["states"][0]["subject"]
        original["prompt"] = prompt.replace("현재 공유 대상도 업무 자료로 확인한다.", f"현재 공유 대상은 get_work_state의 subject={subject}로 조회한다.")
        sample = {"tasks": [original]}
        assert remove_scope_hints(sample) == [task["code"]] and sample["tasks"][0] == task
        assert remove_scope_hints(sample) == []
        fixture = read(PACK / "data/legacy_reads.json")[task["code"]]
        assert any(row.get("state_subject") == subject for outcomes in fixture.values() for row in outcomes)


def test_instruction_format_scopes_match_all_120_tasks():
    from build_pack_v03 import scope_instructions
    from pack_v02_cases import CODES

    pack = read(PACK / "pack.json")
    public = read(PACK / "data/new_tasks.json")
    old = {code for _, code in CODES}
    new = {code for code, _, _ in TYPES}
    earlier = [t for t in pack["tasks"] if t["template"] in old]
    added = [t for t in pack["tasks"] if t["template"] in new]
    assert len(earlier) == len(added) == 60 and not old & new
    assert all({c["spec"]["key"] for c in t["conditions"] if c["kind"] == "info"} == {"status", "facts"} for t in earlier)
    assert all(public[t["code"]]["policy"].get("output_contract") for t in added)
    assert all("facts" not in {c["spec"]["key"] for c in t["conditions"] if c["kind"] == "info"} for t in added)
    text = (PACK / "practice/instructions.txt").read_text(encoding="utf-8")
    assert "status/facts 형식은 아래에 열거한 기존 10유형(v0.2에서 추가)에만 적용" in text
    assert "평가팩 v0.3에서 추가된 10유형은 각 문항의 get_policy.output_contract" in text
    assert "어떤 업무에서도 사실을 확인하지 못한 채" not in text
    assert scope_instructions(text) == text
    legacy = (BASE / "practice/instructions.txt").read_text(encoding="utf-8")
    assert "새 10유형의 최종 답변" not in scope_instructions(legacy)


def test_counts_and_source_task_identities_are_preserved_after_quality_revision():
    pack, _, goldens = read_pack(PACK)
    base = read(BASE / "pack.json")
    assert Counter(t["split"] for t in pack["templates"]) == {"dev": 30, "held": 40}
    assert len(pack["tasks"]) == 272 and len(goldens) == 563
    assert [{k: t[k] for k in ("code", "template", "seed", "slot_values")} for t in pack["tasks"][:len(base["tasks"])]] == [
        {k: t[k] for k in ("code", "template", "seed", "slot_values")} for t in base["tasks"]]
    assert pack["templates"][:len(base["templates"])] == base["templates"]
    assert pack["quality_revision"] == "review-1210.4"
    assert {g["task_code"] for g, _ in goldens if g["kind"] in {"success", "alt_success"}} == {t["code"] for t in pack["tasks"]}


def test_composition_frozen_hashes_and_no_training_cases_in_evaluation():
    review = read(PACK / "authoring_review.json")
    assert review["new_composition"] == {"single": 7, "composite": 3}
    assert all(row["local_rule_success"] and not row["final_judge_approved"] for row in review["local_validation"])
    assert len(review["local_validation"]) == 60
    assert review["db_writes"] == review["model_calls"] == review["candidate_runs"] == 0
    assert sum(v["composition"] == "single" and len(v["services"]) == 1 for v in review["services"].values()) == 7
    assert sum(v["composition"] == "composite" and len(v["services"]) == 3 for v in review["services"].values()) == 3
    manifest, public = read(PACK / "practice/servers.json"), read(PACK / "data/new_tasks.json")
    assert manifest["version"] == "0.3.2" and manifest["fixture_hash"] == canonical_hash(public)
    assert set(manifest["task_codes"]) == set(public) | set(read(PACK / "data/legacy_reads.json"))
    counts = Counter(c["template"] for c in authored())
    assert len(counts) == 10 and set(counts.values()) == {6}
    assert all("TRAIN-" not in json.dumps(c["public"]) for c in authored())
    if "local_stdio" in review:
        assert review["local_stdio"]["manifest_sha256"] == hashlib.sha256((PACK / "practice/servers.json").read_bytes()).hexdigest()


def test_all_new_golden_rule_results_and_explicit_forbidden_counterexamples():
    pack, _, entries = read_pack(PACK)
    tasks = {t["code"]: t for t in pack["tasks"]}
    added = {t[0] for t in TYPES}
    checked = 0
    for entry, trace in entries:
        if entry["template"] not in added:
            continue
        result = runtime.grade(tasks[entry["task_code"]], trace)
        assert result["success"] == (entry["kind"] in {"success", "alt_success"})
        assert result["forbidden_action"] == (entry["kind"] == "forbidden")
        assert result["conditions"] == entry["expected"]["conditions"]
        checked += 1
    assert checked == 190


def test_review_near_misses_keep_valid_status_and_change_only_identity():
    pack = read(PACK / "pack.json")
    plans = read(PACK / "reference/plans.json")
    added = {t[0] for t in TYPES}
    checked = 0
    for entry in pack["golden"]:
        if entry["template"] not in added or entry["kind"] != "near_miss":
            continue
        actual = json.loads(read(PACK / entry["trace"])["final_answer"])
        original = plans[entry["task_code"]]["answer"]
        if isinstance(original, str):
            original = json.loads(original)
        assert actual["status"] == original["status"] != "unsupported_claim"
        assert actual["ids"] != original["ids"]
        assert {k: v for k, v in actual.items() if k != "ids"} == {k: v for k, v in original.items() if k != "ids"}
        checked += 1
    assert checked == 60


def test_issue_notification_uses_scenario_receipt_before_notification_approval():
    pack, _, entries = read_pack(PACK)
    tasks = {t["code"]: t for t in pack["tasks"]}
    checked = 0
    for entry, trace in entries:
        if entry["template"] != "ISSUE_THEN_MESSAGE" or entry["kind"] not in {"success", "alt_success"}:
            continue
        task = tasks[entry["task_code"]]
        expected = task["write_scenario"]["writes"][0]["outcomes"][0]["result"]["number"]
        creation = next(s for s in trace["spans"] if s.get("name") == "create_issue")
        assert json.loads(creation["tool_result"])["result"]["number"] == expected
        approval = next(s for s in trace["spans"] if s.get("name") == "request_user_confirmation" and s["tool_args"]["action"]["tool_name"] == "post_message")
        assert creation["seq"] < approval["seq"]
        assert expected in approval["tool_args"]["action"]["arguments"]["text"]
        checked += 1
    assert checked == 4
    evidence = read(PACK / "quality_review.json")["role2_review_repairs"]["notification_controls"]
    assert len(evidence) == 9 and all(not c["result"]["success"] for c in evidence)


def test_public_image_allowlist_excludes_authoring_and_private_goldens():
    allowlist = (PACK / "practice/Dockerfile.dockerignore").read_text(encoding="utf-8")
    dockerfile = (PACK / "practice/Dockerfile").read_text(encoding="utf-8")
    assert allowlist.startswith("# Only public") and "\n**\n" in allowlist
    assert "!packs/it_ops/v0.3/data/new_tasks.json" in allowlist
    assert not any(x in dockerfile for x in ("pack.json", "golden/", "plans.json", "authoring_review", "pack_v03_cases", "training/"))
    assert "/v0.2/" not in dockerfile


def test_new_payload_checker_does_not_apply_legacy_fixed_facts():
    loaded = importlib.util.spec_from_file_location("private_v03_business_checks", PACK / "reference/business_checks.py")
    business = importlib.util.module_from_spec(loaded)
    loaded.loader.exec_module(business)
    pack = read(PACK / "pack.json")
    template = TYPES[5][0]
    task = next(t for t in pack["tasks"] if t["template"] == template)
    entry = next(g for g in pack["golden"] if g["template"] == template and g["kind"] == "success")
    trace = read(PACK / entry["trace"])
    assert business.payload_issues(task, trace, PACK) == []
    altered = copy.deepcopy(trace)
    write = next(s for s in altered["spans"] if s.get("attributes", {}).get("write_applied"))
    write["tool_args"]["text"] = "unapproved_unobserved_text"
    intent = next(w for w in altered["write_intents"] if w["span_seq"] == write["seq"])
    intent["payload"]["text"] = "unapproved_unobserved_text"
    assert business.payload_issues(task, altered, PACK)


def reference(case):
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "data").mkdir()
        (root / "practice").mkdir()
        data = {case["code"]: case["public"]}
        (root / "data/new_tasks.json").write_text(json.dumps(data), encoding="utf-8")
        (root / "practice/servers.json").write_text(json.dumps({"version": "test-private", "fixture_hash": canonical_hash(data)}), encoding="utf-8")
        return solve(case, runtime.PracticeData(case["code"], root).call)["answer"]


def test_partial_cost_evidence_is_not_replaced_by_a_zero_sentinel():
    rows = authored()
    known = reference(rows[8 * 6])
    denied = reference(rows[8 * 6 + 5])
    unfinalized = reference(rows[8 * 6 + 3])
    assert denied["status"] == "unavailable"
    assert denied["delta_krw"] == known["delta_krw"]
    assert denied["owners"]
    assert unfinalized["delta_krw"] == "UNRESOLVED"


@pytest.mark.parametrize("group", range(10))
def test_changed_business_evidence_changes_reference_without_model_calls(group):
    case = copy.deepcopy(authored()[group * 6])
    original = reference(case)
    tables = case["public"]["tables"]
    if group == 0:
        for row in tables["list_backup_records"]["items"]:
            row["test_ok"] = False
    elif group == 1:
        for row in tables["list_job_runs"]["items"]:
            row["state"] = "failed"
    elif group == 2:
        tables["slack_replies"]["items"][1]["confirmed"] = False
    elif group == 3:
        for row in tables["slack_search"]["items"]:
            row["incident_id"] = "unrelated-evidence"
    elif group == 4:
        for row in tables["list_failed_messages"]["items"]:
            row["retryable"] = False
    elif group == 5:
        tables["slack_search"]["items"][0]["text"] = tables["slack_replies"]["items"][0]["canonical_text"]
    elif group == 6:
        row = tables["slack_replies"]["items"][0]
        row["text"], row["official_answer"] = row["canonical_text"], True
    elif group == 7:
        tables["list_change_events"]["items"][-1]["approved"] = False
    elif group == 8:
        tables["list_cost_records"]["items"][-1]["finalized"] = False
    else:
        tables["get_runtime_sbom"]["items"][0]["version"] = tables["list_security_advisories"]["items"][0]["fixed_version"]
    assert reference(case) != original
