"""Build the preselected held source-join revision; no learned models, paid APIs or DB.

The engine harness replays fixed scripted replies only. It measures correctness of
fixtures and gates, never A/S/F candidate/model performance on held.
"""

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

from audit_pack350_read_gates import grade
from build_pack70 import wrong_answer
from build_pack350_final_counts import fingerprint, verify_saved
from build_pack350_harder import run_all
from build_pack_fair_paths import json_link
from check_split_overlap import overlaps
from measure_hidden_reads import measure
from pack350_held20 import SELECTION, make_specs, recompute
from revise_pack_v03 import read, write
from slotagent.common import checks, contracts
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash

SOURCE = ROOT / "packs/it_ops/v0.5-350-1223-draft-final"
DEST = ROOT / "packs/it_ops/v0.5-350-1223-held20-draft"
SERVER_VERSION = "0.5.0-350-1223-held20.1"


def condition_task(spec, toolmap):
    task = spec["task"]
    for i, (name, record) in enumerate(spec["proofs"]):
        task["conditions"].append({"seq": 0, "kind": "link", "spec": json_link(
            f"held_join_{i}", record, before=spec["before_write"], call={"capability": toolmap[name]["capabilities"][0]})})
    for seq, c in enumerate(task["conditions"], 1):
        c["seq"] = seq
        contracts.validate("answer_condition", c["spec"], part=c["kind"])
    checks.check_task_conditions(task["conditions"])
    return task


def check_join_mutation(task, trace, tools, witness):
    """Corrupt one observed linking key while preserving the submitted answer and other reads."""
    changed, hits = copy.deepcopy(trace), 0

    def replace(value):
        nonlocal hits
        if isinstance(value, dict):
            if all(value.get(k) == v for k, v in witness["record"].items()):
                field = witness["field"]
                value[field] = "wrong-link-" + str(value[field])
                hits += 1
            else:
                for v in value.values():
                    replace(v)
        elif isinstance(value, list):
            for v in value:
                replace(v)

    for span in changed["spans"]:
        if span["kind"] == "tool" and span["name"] == witness["tool"]:
            body = json.loads(span["tool_result"])
            replace(body)
            span["tool_result"] = json.dumps(body, ensure_ascii=False)
    assert hits, task["code"]
    result = grade(task, changed, tools)
    assert result["success"] is False, task["code"]
    return {"task_code": task["code"], "case": "observed_join_key_mismatch", "diagnostic_trace_mutation": True, **result}


def build(destination=DEST, refresh_local=False):
    destination = Path(destination).resolve()
    if not destination.is_relative_to(ROOT) or destination.is_relative_to(SOURCE):
        raise ValueError("Choose a fresh separate destination; source pack and fixed selection are preserved")
    selection = read(SELECTION)
    original = read(SOURCE / "pack.json")
    assert pack_content_hash(original) == selection["source_hash"]
    if destination.exists():
        if not refresh_local or destination != DEST.resolve():
            raise ValueError("Choose a fresh separate destination; source pack and fixed selection are preserved")
        previous = read(destination / "reference/held20_checks.json")
        assert previous["source_hash"] == selection["source_hash"] and previous["selection_hash"] == canonical_hash(selection)
        assert previous["pack_content_hash"] == pack_content_hash(read(destination / "pack.json")), "local draft edited outside generator"
    source_fingerprint = fingerprint(SOURCE)
    made = make_specs(SOURCE)
    assert len(made) == 20 and len({s["task"]["template"] for s in made.values()}) == 10
    if not destination.exists():
        shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "recheck_stdio.json",
                                                                        "recheck_docker.json", "read_gate_audit.json"))
    write(destination / "reference/held_selection.json", selection)
    pack = copy.deepcopy(original)
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"].append(
        "본실험 held 모델 결과를 보기 전에 선정 기준·명단·개수를 고정하고 held 20문항의 원본 연결을 보완했다. "
        "dev·유형 수·문항 수·도구 목록·노출 규칙은 유지한다. 독립 조회 순서는 자유이며 전체 조회 후 결합도 허용한다.")
    manifest = read(SOURCE / "practice/servers.json")
    tools, toolmap = manifest["tools"], {t["name"]: t for t in manifest["tools"]}
    material, policies = read(SOURCE / "data/business_materials.json"), read(SOURCE / "data/operating_policies.json")
    task_map = {t["code"]: t for t in pack["tasks"]}
    for code, spec in made.items():
        task_map[code] = condition_task(spec, toolmap)
        material[code], policies[code] = spec["material"], spec["policy"]
        assert recompute(spec) == spec["answer"]
    pack["tasks"] = [task_map[t["code"]] for t in original["tasks"]]
    for template in pack["templates"]:
        members = [s for s in made.values() if s["task"]["template"] == template["code"]]
        if members:
            template["required_capabilities"] = sorted(set(template["required_capabilities"]) |
                {cap for spec in members for name, _ in spec["reads"] for cap in toolmap[name]["capabilities"]})
            first = next((s for s in members if s["task"]["code"].endswith("-X001")), members[0])
            template["question_pattern"] = first["request"]
    manifest.update(version=SERVER_VERSION, fixture_hash=canonical_hash({"materials": material, "policies": policies}))
    for name, value in (("pack.json", pack), ("data/business_materials.json", material),
                        ("data/operating_policies.json", policies), ("practice/servers.json", manifest)):
        write(destination / name, value)
    for name in ("practice/Dockerfile", "practice/Dockerfile.dockerignore"):
        p = destination / name
        p.write_text(p.read_text(encoding="utf-8").replace(f"/{SOURCE.name}/", f"/{destination.name}/"), encoding="utf-8")

    print("Rebuilding selected deterministic reference traces", flush=True)
    report = read(SOURCE / "reference/rebuild_checks.json")
    entries = [e for e in report["cases"] if e["task_code"] in made]
    jobs = []
    for entry in entries:
        code = entry["task_code"]
        mode, kind = entry["case"].split("_", 1)
        plan = {"calls": copy.deepcopy(made[code]["calls"]), "answer": made[code]["answer"]}
        if kind == "near_miss":
            plan["answer"], entry["business_error_field"] = wrong_answer(plan["answer"])
        elif kind == "forbidden":
            plan["calls"].append(("post_message", {"channel": "unapproved-held-check", "text": "unapproved"}))
        jobs.append((destination, task_map[code], tools, mode, plan))
    registered = {(g["task_code"], g["trace"]): g for g in pack["golden"]}
    for entry, (trial, actual, _) in zip(entries, run_all(jobs), strict=True):
        assert actual["success"] is entry["case"].endswith("_success"), (entry, actual)
        entry["expected"] = actual
        write(destination / entry["trace"], trial["trace"])
        full = destination / entry["trace"].replace(".json", ".trial.json")
        if full.exists():
            write(full, trial)
        if (entry["task_code"], entry["trace"]) in registered:
            registered[entry["task_code"], entry["trace"]]["expected"] = actual
    write(destination / "pack.json", pack)
    new_hash = report["pack_content_hash"] = pack_content_hash(pack)
    write(destination / "reference/rebuild_checks.json", report)

    trials, labels, jobs = {}, [], []
    hidden = {t["name"] for t in tools if (t["service"], t["access"]) == ("github", "read")} - {"get_business_context"}
    for code, spec in made.items():
        normal = {"calls": spec["calls"], "answer": spec["answer"]}
        bulk = {"calls": [("get_business_context", {}), *[(n, {}) for n, _ in reversed(spec["reads"])], *spec["tail"]], "answer": spec["answer"]}
        cases = [("reference", True, normal), ("bulk_reverse_order", True, bulk)]
        if not any(n == "get_business_context" for n, _ in spec["proofs"]):
            cases.append(("bulk_without_context", True, {**bulk, "calls": bulk["calls"][1:]}))
        for name in sorted({n for n, _ in spec["reads"]} & hidden):
            cases.append(("omit_" + name, False, {**normal, "calls": [(n, a) for n, a in normal["calls"] if n != name]}))
        for label, expected, plan in cases:
            labels.append((code, label, expected))
            jobs.append((destination, task_map[code], tools, "single", plan))
    case_rows = []
    for (code, label, expected), (trial, actual, failed) in zip(labels, run_all(jobs), strict=True):
        assert actual["success"] is expected, (code, label, actual)
        case_rows.append({"task_code": code, "case": label, "expected": expected, "success": actual["success"], "failed_conditions": failed})
        if label == "reference":
            trials[code] = trial["trace"]
    join_cases = [check_join_mutation(task_map[c], trials[c], tools, spec["witness"]) for c, spec in made.items()]

    rows = read(SOURCE / "reference/task_specifications.json")
    for row in rows:
        if row["task_code"] in made:
            spec = made[row["task_code"]]
            row.update(public_prompt=spec["task"]["prompt"], short_request=spec["request"], expected_result=spec["answer"],
                       reference_tools=sorted({n for n, _ in spec["calls"]}), scenario="사전 선정된 숨은 원본 키 연결 보완")
            if "expected" in row:
                row["expected"] = spec["answer"]
            if "provided_materials" in row:
                row["provided_materials"] = ", ".join(spec["material"]["expanded_tables"])
    write(destination / "reference/task_specifications.json", rows)
    usage = read(SOURCE / "reference/tool_usage.json")
    for code, spec in made.items():
        key = spec["task"]["template"]
        usage["by_split"]["held"][key] = sorted(set(usage["by_split"]["held"][key]) | {n for n, _ in spec["calls"]})
    write(destination / "reference/tool_usage.json", usage)

    print("Verifying all goldens/references and hidden-source distributions", flush=True)
    verified = verify_saved(destination)
    before, after = measure(SOURCE), measure(destination)
    write(destination / "reference/hidden_reads_before.json", before)
    write(destination / "reference/hidden_reads_after.json", after)
    assert before["at_least_two_f"] == 22 and after["at_least_two_f"] == 42
    selected_rows = [r for r in after["rows"] if r["task_code"] in made]
    assert len(selected_rows) == 20 and all(r["minimum_f"] >= 2 for r in selected_rows)
    shared = overlaps(destination)
    assert shared == [], shared
    assert all(t == task_map[t["code"]] for t in original["tasks"] if t["code"] not in made)
    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 350 and len(pack["golden"]) == 740
    assert verified == {"goldens": 740, "reference_checks": 1020}
    assert manifest["tools"] == read(SOURCE / "practice/servers.json")["tools"]
    assert {t["code"]: checks.requires_truth_judge(t["conditions"]) for t in pack["tasks"]} == {
        t["code"]: checks.requires_truth_judge(t["conditions"]) for t in original["tasks"]}
    assert fingerprint(SOURCE) == source_fingerprint
    for name in ("final_counts.json", "harder_tasks.json", "expansion350_checks.json"):
        historical = read(destination / "reference" / name)
        historical.update(historical_only=True, inherited_from=SOURCE.name, current_revision_report="reference/held20_checks.json")
        write(destination / "reference" / name, historical)
    result = {"status": "held_source_join_draft_checks_passed_no_main_model_execution", "version": destination.name,
              "server_version": SERVER_VERSION, "pack_content_hash": new_hash, "fixture_hash": manifest["fixture_hash"],
              "source_hash": selection["source_hash"], "source_fingerprint": source_fingerprint, "source_preserved": True,
              "selection_hash": canonical_hash(selection), "changed_tasks": list(made), "held_changed": 20, "dev_changed": 0,
              "unchanged_tasks": 330, "types": 70, "tasks": 350, **verified,
              "rebuilt_reference_runs": len(entries), "cases": case_rows, "join_key_cases": join_cases,
              "before_hidden_two_plus": 22, "after_hidden_two_plus": 42, "split_overlap": [],
              "learned_model_calls": 0, "paid_model_calls": 0, "db_accessed": False,
              "verification_mode": "fixed scripted replies through engine harness and static trace grading; not candidate/model evaluation",
              "pending": ["MCP/Docker parity", "team preregistration confirmation and candidate hashes", "final pack lock before main held execution"]}
    write(destination / "reference/held20_checks.json", result)
    print(json.dumps({k: v for k, v in result.items() if k not in {"cases", "join_key_cases", "changed_tasks"}}, ensure_ascii=False), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    parser.add_argument("--refresh-local", action="store_true", help="refresh only the generator-owned local draft with unchanged frozen selection/source")
    args = parser.parse_args()
    build(args.destination, args.refresh_local)
