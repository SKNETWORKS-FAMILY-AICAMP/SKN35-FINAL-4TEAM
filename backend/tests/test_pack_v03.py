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


def test_counts_and_source_task_identities_are_preserved_after_quality_revision():
    pack, _, goldens = read_pack(PACK)
    base = read(BASE / "pack.json")
    assert Counter(t["split"] for t in pack["templates"]) == {"dev": 30, "held": 40}
    assert len(pack["tasks"]) == 272 and len(goldens) == 582
    assert [{k: t[k] for k in ("code", "template", "seed", "slot_values")} for t in pack["tasks"][:len(base["tasks"])]] == [
        {k: t[k] for k in ("code", "template", "seed", "slot_values")} for t in base["tasks"]]
    assert pack["templates"][:len(base["templates"])] == base["templates"]
    assert pack["quality_revision"] == "review-1210.4"
    assert {g["task_code"] for g, _ in goldens if g["kind"] == "success"} == {t["code"] for t in pack["tasks"]}


def test_composition_frozen_hashes_and_no_training_cases_in_evaluation():
    review = read(PACK / "authoring_review.json")
    assert review["new_composition"] == {"single": 7, "composite": 3}
    assert all(row["local_rule_success"] and not row["final_judge_approved"] for row in review["local_validation"])
    assert len(review["local_validation"]) == 60
    assert review["db_writes"] == review["model_calls"] == review["candidate_runs"] == 0
    assert sum(v["composition"] == "single" and len(v["services"]) == 1 for v in review["services"].values()) == 7
    assert sum(v["composition"] == "composite" and len(v["services"]) == 3 for v in review["services"].values()) == 3
    manifest, public = read(PACK / "practice/servers.json"), read(PACK / "data/new_tasks.json")
    assert manifest["version"] == "0.3.1" and manifest["fixture_hash"] == canonical_hash(public)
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
