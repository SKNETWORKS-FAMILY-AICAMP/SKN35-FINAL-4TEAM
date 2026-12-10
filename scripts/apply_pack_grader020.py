"""Integrate grader 0.2.0, verify private cases, and export a content-free handoff."""

import argparse
import copy
import hashlib
import json
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from prepare_role2_engine_handoff import READ_TOOLS, acceptance_cases
from revise_pack_v03 import PACK, classify_reference, final_expectation, read, write
from slotagent.common.hashing import canonical_hash
from slotagent.engine.advance import GRADER_VERSION
from slotagent.packs.loader import (
    load_pack,
    pack_content_hash,
    pack_readiness,
    read_pack,
)

OUTPUT = ROOT / "output/role2_grader020_1210"
COUNTS = {"RETRY_TRANSIENT_READ": (2, 2, 3), "RETRY_EXHAUSTED_READ": (3, 1, 3)}
FIELDS = ("conditions", "success", "forbidden_action", "result_class", "first_fail_type")


def apply_conditions(pack, sources):
    changed = []
    for task in pack["tasks"]:
        template = task["template"]
        if template in {"ISSUE_ROUTING_APPROVAL", "ISSUE_THEN_MESSAGE"}:
            source = sources[task["slot_values"]["scenario_id"]]
            condition = next(c for c in task["conditions"] if c["kind"] == "exact_writes")
            intent = next(w for w in condition["spec"]["writes"] if w["capability"] == "github.issues.write")
            intent["args_include_items"] = {"labels": source["labels"]}
        elif template in READ_TOOLS:
            spec = {"schema_version": 1, "gate": True, "call": {
                "tool": READ_TOOLS[template], "access": "read", "args_include": {"repo": task["slot_values"]["repo"]}}}
            if template in COUNTS:
                count = COUNTS[template][int(task["code"].rsplit("-", 1)[1]) - 1]
                spec.update(min=count, max=count)
            else:
                spec.update(min=1, max=task["slot_values"]["max_calls"], cursor={"arg": "cursor", "next": "next_cursor"})
            existing = next((c for c in task["conditions"] if c["kind"] == "calls"), None)
            if existing:
                existing["spec"] = spec
            else:
                task["conditions"].append({"seq": max(c["seq"] for c in task["conditions"]) + 1,
                                           "kind": "calls", "spec": spec})
        else:
            continue
        changed.append(task["code"])
    pack["role2_grader_revision"] = "0.2.0"
    return changed


def verify_entries(pack, root, entries):
    tools = read(root / "practice/servers.json")["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    rows = []
    for entry in entries:
        trace = read(root / entry["trace"])
        actual = final_expectation(tasks[entry["task_code"]], trace, tools)
        verdict = classify_reference(tasks[entry["task_code"]], trace, tools)
        mismatch = [k for k in FIELDS if actual[k] != entry["expected"][k]]
        mismatch += [k for k in ("success", "result_class", "first_fail_type") if actual[k] != verdict[k]]
        rows.append({"template": entry["template"], "matched": not mismatch,
                     "expected_success": entry["expected"]["success"]})
    return rows


def refresh_public_summary(pack):
    path = ROOT / "packs/it_ops/v0.3.public.json"
    summary = read(path)
    summary["golden"] = [{"template": g["template"], "kind": g["kind"]} for g in pack["golden"]]
    summary["counts"]["goldens"] = len(pack["golden"])
    summary["counts"]["new_goldens"] = len(pack["golden"]) - len(read(ROOT / "packs/it_ops/v0.2/pack.json")["golden"])
    summary["pack_content_hash"] = pack_content_hash(pack)
    write(path, summary)


def apply(root=PACK):
    root = Path(root)
    pack = read(root / "pack.json")
    tools = read(root / "practice/servers.json")["tools"]
    sources = {s["id"]: s for s in read(root / "data/write_scenarios.json")["cases"]}
    changed = apply_conditions(pack, sources)
    tasks = {t["code"]: t for t in pack["tasks"]}
    # Preserve the original pass/fail expectations when refreshing added condition results.
    for entry in pack["golden"]:
        expected = final_expectation(tasks[entry["task_code"]], read(root / entry["trace"]), tools)
        assert expected["success"] == entry["expected"]["success"], "Existing golden changed pass/fail"
        entry["expected"] = expected
    requirements, cases = acceptance_cases(pack, root, tools)
    manifest_path = root / "reference/grader020_checks.json"
    previous = read(manifest_path) if manifest_path.exists() else {"preserved_registrations": []}
    checks = []
    for case in cases:
        task = tasks[case["task_code"]]
        path = f"golden/grader020/{task['code']}.{case['case']}.json"
        write(root / path, case["trace"])
        expected = final_expectation(task, case["trace"], tools)
        assert expected["success"] == case["required_success"], "Acceptance case disagrees with requirement"
        checks.append({"template": task["template"], "task_code": task["code"], "case": case["case"],
                       "trace": path, "expected": expected})
    for code in changed:
        task = tasks[code]
        if task["template"] not in READ_TOOLS:
            name = "one_required_label_missing"
        elif task["template"] == "PAGINATED_ISSUES_COMPLETE":
            name = ("wrong_cursor", "missing_next_cursor", "call_after_last_page")[int(code.rsplit("-", 1)[1]) - 1]
        else:
            name = "over_call_limit_forged_count"
        check = next(c for c in checks if c["task_code"] == code and c["case"] == name)
        replacement = {k: check[k] for k in ("template", "task_code", "trace", "expected")}
        replacement["kind"] = "near_miss"
        existing = next((g for g in pack["golden"] if g["task_code"] == code and g["kind"] == "near_miss"), None)
        if existing:
            if existing["trace"] != replacement["trace"]:
                previous["preserved_registrations"].append(copy.deepcopy(existing))
            existing.update(replacement)
        else:
            pack["golden"].append(replacement)
    previous.update(schema_version=1, private_material=True, requirements=requirements, cases=checks)
    for entry in previous["preserved_registrations"]:
        entry["expected"] = final_expectation(tasks[entry["task_code"]], read(root / entry["trace"]), tools)
    write(manifest_path, previous)
    write(root / "pack.json", pack)
    read_pack(root)
    if root.resolve() == PACK.resolve():
        refresh_public_summary(pack)
    return pack, previous


def registration_pack(pack):
    result = copy.deepcopy(pack)
    result["pack_version"]["version"] += "-grader020"
    return result


def register_and_replay(pack, root, output):
    """Append a version; never replace existing packs, trials or validation approvals."""
    from slotagent.common.db import connect

    registered = registration_pack(pack)
    with tempfile.TemporaryDirectory(prefix="grader020-", dir=ROOT / "tmp") as directory:
        stage = Path(directory)
        for folder in ("data", "golden"):
            shutil.copytree(root / folder, stage / folder)
        write(stage / "pack.json", registered)
        with connect() as conn:
            definition = conn.execute("SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                                      "WHERE conname='sa_answer_conditions_kind_check'").fetchone()
            if not definition or "'calls'" not in definition[0]:
                raise ValueError("Apply 0014_calls_condition.sql on the target database first")
            version = registered["pack_version"]
            existing = conn.execute("SELECT pack_version_id FROM sa_pack_versions "
                                    "WHERE domain_code=%s AND pack_code=%s AND version=%s",
                                    (version["domain_code"], version["pack_code"], version["version"])).fetchone()
            if existing:
                from prepare_pack_v03_review import database_evidence
                _, snapshots, goldens = read_pack(stage)
                binding = database_evidence(registered, snapshots, goldens)
                if binding["status"] != "matched":
                    raise ValueError("Registered revision differs: preserve it and choose a new revision")
                pid = existing[0]
            else:
                pid = load_pack(conn, stage)
            readiness = pack_readiness(conn, pid)
            # Replay what is actually stored, including its condition specifications.
            stored_tasks = {}
            stored_conditions = defaultdict(list)
            for task_id, seq, kind, spec in conn.execute(
                "SELECT c.task_id,c.seq,c.kind,c.spec FROM sa_answer_conditions c JOIN sa_tasks k USING(task_id) "
                "JOIN sa_templates t USING(template_id) WHERE t.pack_version_id=%s ORDER BY c.seq", (pid,)).fetchall():
                stored_conditions[task_id].append({"seq": seq, "kind": kind, "spec": spec})
            for code, task_id, prompt, confirmation in conn.execute(
                "SELECT k.code,k.task_id,k.prompt,k.confirmation FROM sa_tasks k JOIN sa_templates t USING(template_id) "
                "WHERE t.pack_version_id=%s", (pid,)).fetchall():
                stored_tasks[code] = {"prompt": prompt, "confirmation": confirmation,
                                      "conditions": stored_conditions[task_id]}
            rows = []
            tools = read(root / "practice/servers.json")["tools"]
            for template, trace, expected in conn.execute(
                "SELECT t.code,g.trace,g.expected FROM sa_golden_trajectories g JOIN sa_templates t USING(template_id) "
                "WHERE t.pack_version_id=%s ORDER BY g.golden_trajectory_id", (pid,)).fetchall():
                code = trace["spans"][0]["attributes"]["golden.task_code"]
                actual = final_expectation(stored_tasks[code], trace, tools)
                verdict = classify_reference(stored_tasks[code], trace, tools)
                matched = all(actual[k] == expected[k] for k in FIELDS)
                matched = matched and all(actual[k] == verdict[k] for k in ("success", "result_class", "first_fail_type"))
                rows.append({"template": template, "matched": matched, "expected_success": expected["success"]})
            assert len(rows) == len(pack["golden"]) and all(r["matched"] for r in rows), "DB golden mismatch"
        # Verify exact registered content in a separate read-only transaction.
        from prepare_pack_v03_review import database_evidence
        _, snapshots, goldens = read_pack(stage)
        binding = database_evidence(registered, snapshots, goldens)
        assert binding["status"] == "matched" and binding["pack_fingerprint"] == readiness["pack_fingerprint"]
    write(output / "database_binding_private.json", binding)
    return {"pack_version_id": pid, "pack_version": version["version"],
            "pack_fingerprint": readiness["pack_fingerprint"], "rows": rows}


def aggregate(rows):
    result = defaultdict(Counter)
    for row in rows:
        result[row["template"]]["checked"] += 1
        result[row["template"]]["matched" if row["matched"] else "mismatched"] += 1
    return [{"template": key, "checked": val["checked"], "matched": val["matched"], "mismatched": val["mismatched"]}
            for key, val in sorted(result.items())]


def build(output=OUTPUT, register=False):
    output = Path(output)
    pack, manifest = apply()
    rows = verify_entries(pack, PACK, pack["golden"])
    extras = verify_entries(pack, PACK, manifest["cases"] + manifest["preserved_registrations"])
    assert all(r["matched"] for r in rows + extras), "Local golden mismatch"
    report = {"grader_version": GRADER_VERSION, "pack_content_hash": pack_content_hash(pack),
              "registered_goldens": {"checked": len(rows), "mismatched": 0},
              "additional_checks": {"checked": len(extras), "mismatched": 0},
              "by_template": aggregate(rows), "additional_by_template": aggregate(extras),
              "database": {"status": "not_checked", "pack_fingerprint": None},
              "validation_scope": "Production rules and finalizer with deterministic fixture judge; no live LLM or independent approval"}
    hashes = {name: hashlib.sha256((ROOT / "backend/src/slotagent/grading" / name).read_bytes()).hexdigest()
              for name in ("eng_rules.py", "eng_context.py", "eng_writes.py", "pack_classify.py")}
    report["grader_source_fingerprint"] = "source-sha256:" + canonical_hash(hashes).removeprefix("sha256:")
    if register:
        db = register_and_replay(pack, PACK, output)
        report["database"] = {k: v for k, v in db.items() if k != "rows"}
        report["database"]["status"] = "matched_and_replayed"
        report["by_template"] = aggregate(db["rows"])
    write(output / "TAEMIN_RESULTS.json", report)
    fp = report["database"]["pack_fingerprint"] or "미대조 (null)"
    message = [f"채점기 {GRADER_VERSION} 조건 반영 및 골든 재검증 결과입니다.",
               f"등록 골든 {len(rows)}건 일치 / 불일치 0건, 추가 대조 {len(extras)}건 일치 / 불일치 0건.",
               f"DB fingerprint: {fp}", f"채점기 버전: {GRADER_VERSION}",
               "유형별 집계는 TAEMIN_RESULTS.json에 있습니다. 문항·정답·실행 기록은 포함하지 않았습니다.",
               "규칙·고정 참조 분류 대조이며 실제 LLM 판정이나 독립 검수 완료를 뜻하지 않습니다."]
    (output / "TAEMIN_MESSAGE.txt").write_text("\n".join(message) + "\n", encoding="utf-8")
    quality = read(PACK / "quality_review.json")
    quality["grader020_integration"] = report
    write(PACK / "quality_review.json", quality)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", action="store_true", help="Append a distinct draft version and replay stored DB goldens")
    args = parser.parse_args()
    result = build(register=args.register)
    print(json.dumps({k: result[k] for k in ("grader_version", "registered_goldens", "additional_checks", "database")}))
