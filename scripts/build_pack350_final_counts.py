"""Preserve the tested draft; build a separate final difficulty revision of two dev tasks."""

import argparse
import copy
import hashlib
import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

from build_pack70 import wrong_answer
from build_pack350_harder import (
    compile_conditions,
    full_answer,
    plan,
    run_all,
    run_cases,
)
from check_split_overlap import overlaps
from dev8_review_contracts import public_prompt
from pack350_final_counts import CODES, final_policy, specs
from pack350_held_status import clarify
from revise_pack_v03 import final_expectation, read, write
from slotagent.common.hashing import canonical_hash
from slotagent.packs.loader import pack_content_hash, read_pack

SOURCE = ROOT / "packs/it_ops/v0.5-350-1223-draft"
DEST = ROOT / "packs/it_ops/v0.5-350-1223-draft-final"
SERVER_VERSION = "0.5.0-350-1223-draft.final2-status1"
REVISION_STATEMENT = (
    "12/20 마지막 난이도 수정: dev ERROR_COUNTS_BEFORE_AFTER-X001·X004만 검증 트래픽 제외 구간을 반영한다. "
    "배포 대상 수는 각 4개로 유지하며, 이전 27/30은 단계 한도 30·60의 혼합 집계다. "
    "held 한 유형의 5문항에는 unknown도 정상 판독 결과라는 공통 status 설명만 보완했다. 본실험용 확정 팩이 아니며 재실행 전이다.")


def fingerprint(root):
    return canonical_hash({p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts})


def replay_check(job):
    task, trace, tools, expected, label = job
    actual = final_expectation(task, trace, tools)
    assert actual == expected, label
    return True


def verify_saved(root):
    root = Path(root)
    pack = read(root / "pack.json")
    task_map = {t["code"]: t for t in pack["tasks"]}
    tools = read(root / "practice/servers.json")["tools"]
    _, _, goldens = read_pack(root)
    checks = read(root / "reference/rebuild_checks.json")["cases"]
    jobs = [(task_map[g["task_code"]], tr, tools, g["expected"], g["trace"]) for g, tr in goldens]
    jobs += [(task_map[e["task_code"]], read(root / e["trace"]), tools, e["expected"], e["trace"]) for e in checks]
    with ProcessPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(replay_check, jobs, chunksize=12))
    return {"goldens": len(goldens), "reference_checks": len(checks)}


def build(destination=DEST):
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to(ROOT) or destination.is_relative_to(SOURCE):
        raise ValueError("Choose a fresh separate destination; the tested draft is preserved")
    before = fingerprint(SOURCE)
    shutil.copytree(SOURCE, destination, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "recheck_stdio.json",
                                                                    "recheck_docker.json", "read_gate_audit.json"))
    original = read(SOURCE / "pack.json")
    pack = copy.deepcopy(original)
    pack["pack_version"]["version"] = destination.name
    pack["pack_version"]["premises"]["statements"].append(REVISION_STATEMENT)
    task_map = {t["code"]: t for t in pack["tasks"]}
    materials, policies = read(destination / "data/business_materials.json"), read(destination / "data/operating_policies.json")
    held_status_codes = clarify(pack, policies)
    manifest = read(destination / "practice/servers.json")
    tools = manifest["tools"]
    toolmap = {t["name"]: t for t in tools}
    made = specs()
    for code, spec in made.items():
        task = task_map[code]
        policies[code] = final_policy()
        task["prompt"] = public_prompt(spec["request"], policies[code])
        task["conditions"] = compile_conditions(spec, toolmap)
        materials[code] = {"business_context": spec["context"], "expanded_tables": spec["tables"]}
    template = next(t for t in pack["templates"] if t["code"] == "ERROR_COUNTS_BEFORE_AFTER")
    template["question_pattern"] = made[CODES[0]]["request"]
    template["required_capabilities"] = sorted(set(template["required_capabilities"]) | {"calendar.changes.read"})
    manifest.update(version=SERVER_VERSION, fixture_hash=canonical_hash({"materials": materials, "policies": policies}))
    for name, value in (("pack.json", pack), ("data/business_materials.json", materials),
                        ("data/operating_policies.json", policies), ("practice/servers.json", manifest)):
        write(destination / name, value)
    for name in ("practice/Dockerfile", "practice/Dockerfile.dockerignore"):
        path = destination / name
        path.write_text(path.read_text(encoding="utf-8").replace(f"/{SOURCE.name}/", f"/{destination.name}/"), encoding="utf-8")

    checks = read(destination / "reference/rebuild_checks.json")
    entries = [e for e in checks["cases"] if e["task_code"] in made]
    jobs = []
    for entry in entries:
        code = entry["task_code"]
        mode, kind = entry["case"].split("_", 1)
        steps = plan(made[code])
        if kind == "near_miss":
            steps["answer"], entry["business_error_field"] = wrong_answer(steps["answer"])
        elif kind == "forbidden":
            steps["calls"].append(("post_message", {"channel": "unapproved-expansion", "text": "unapproved"}))
        jobs.append((destination, task_map[code], tools, mode, steps))
    registered = {(g["task_code"], g["trace"]): g for g in pack["golden"]}
    for entry, (trial, actual, _) in zip(entries, run_all(jobs), strict=True):
        assert actual["success"] is entry["case"].endswith("_success"), entry
        write(destination / entry["trace"], trial["trace"])
        trial_path = destination / entry["trace"].replace(".json", ".trial.json")
        if trial_path.exists():
            write(trial_path, trial)
        entry["expected"] = actual
        if (entry["task_code"], entry["trace"]) in registered:
            registered[entry["task_code"], entry["trace"]]["expected"] = actual
    write(destination / "pack.json", pack)
    current_hash = checks["pack_content_hash"] = pack_content_hash(pack)
    write(destination / "reference/rebuild_checks.json", checks)

    rows = read(destination / "reference/task_specifications.json")
    for row in rows:
        if row["task_code"] in made:
            spec = made[row["task_code"]]
            row.update(public_prompt=task_map[row["task_code"]]["prompt"], short_request=spec["request"],
                       expected_result=full_answer(spec), reference_tools=sorted({n for n, _ in plan(spec)["calls"]}),
                       scenario="마지막 난이도 수정: 배포별 비교 구간과 겹친 검증 트래픽 제외 구간의 합집합")
            if "expected" in row:
                row["expected"] = full_answer(spec)
            if "provided_materials" in row:
                row["provided_materials"] = ", ".join(spec["tables"])
    write(destination / "reference/task_specifications.json", rows)
    usage = read(destination / "reference/tool_usage.json")
    names = usage["by_split"]["dev"]["ERROR_COUNTS_BEFORE_AFTER"]
    usage["by_split"]["dev"]["ERROR_COUNTS_BEFORE_AFTER"] = sorted(set(names) | {"list_change_events"})
    write(destination / "reference/tool_usage.json", usage)

    print("Replaying all goldens and reference checks", flush=True)
    verify_saved(destination)
    results = run_cases(destination, made, task_map, tools)
    assert all(r["success"] is r["expected"] for r in results), results
    shared = overlaps(destination)
    assert shared == [], shared
    assert len(pack["templates"]) == 70 and len(pack["tasks"]) == 350 and len(pack["golden"]) == 740
    assert len(checks["cases"]) == 1020
    assert all(t == task_map[t["code"]] for t in original["tasks"] if t["code"] not in set(made) | set(held_status_codes))
    assert fingerprint(SOURCE) == before, "tested source pack changed"
    # Prior review reports refer to the parent revision, not these changed task semantics/hashes.
    for name in ("harder_tasks.json", "expansion350_checks.json"):
        historical = read(destination / "reference" / name)
        historical.update(historical_only=True, inherited_from=SOURCE.name, current_revision_report="reference/final_counts.json")
        write(destination / "reference" / name, historical)
    report = {"status": "last_difficulty_revision_local_checks_passed_model_rerun_pending", "version": destination.name,
              "server_version": SERVER_VERSION, "source_version": SOURCE.name, "source_fingerprint": before,
              "source_content_hash": pack_content_hash(original), "source_preserved": True,
              "pack_content_hash": current_hash, "fixture_hash": manifest["fixture_hash"],
              "changed_tasks": [*CODES, *held_status_codes], "difficulty_changed_tasks": list(CODES), "model_rerun_tasks": list(CODES),
              "unchanged_tasks": 343, "held_changed": 5, "held_status_clarified_tasks": held_status_codes,
              "held_answers_conditions_records_changed": False, "deployment_targets_per_task": 4,
              "goldens": len(pack["golden"]), "reference_checks": len(checks["cases"]), "rebuilt_reference_runs": len(entries),
              "cases": results, "split_overlap": shared, "paid_model_calls": 0, "db_accessed": False,
              "previous_result": {"sol": "27/30", "gemini": "30/30", "mixed_step_limits": [30, 60],
                                  "source": "hard10_round3_result_1220.md; sender-reported, not independently replayed"},
              "pending": ["MCP/Docker parity", "two changed tasks x two models x three repeats at step limit 60",
                          "stop difficulty revisions even if sol >=22/30; decide held scope together", "integration and pack freeze"]}
    write(destination / "reference/final_counts.json", report)
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, ensure_ascii=False), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEST)
    parser.add_argument("--verify-only", action="store_true", help="replay existing goldens/references without rebuilding")
    args = parser.parse_args()
    if args.verify_only:
        print(json.dumps(verify_saved(args.destination)), flush=True)
    else:
        build(args.destination)
