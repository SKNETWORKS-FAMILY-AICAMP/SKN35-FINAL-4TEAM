"""Audit rule-only tasks by removing reads from saved successful traces; no API/DB.

Surviving removals require semantic review: reference traces can contain optional reads.
Detailed output includes held evidence and belongs in the pack's private reference folder.
"""

import argparse
import copy
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]

from pack350_read_obligations import requirements
from slotagent.common.checks import condition_gate, requires_truth_judge
from slotagent.common.hashing import canonical_hash
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def grade(task, trace, tools):
    context = from_tools(tools, task.get("confirmation"))
    results = {str(c["seq"]): check(c["kind"], c["spec"], trace, **context)[0]
               for c in task["conditions"] if condition_gate(c["kind"], c["spec"])}
    return {"success": bool(results) and trace["run_outcome"] == "completed" and all(results.values()),
            "failed_conditions": [int(k) for k, v in results.items() if v is not True]}


def remove_reads(trace, seqs):
    """Preserve the answer and writes, removing only actual read evidence and its call declarations."""
    changed = copy.deepcopy(trace)
    removed = [s for s in changed["spans"] if s["seq"] in seqs]
    names = {s["name"] for s in removed}
    # A whole-name removal also drops declarations; partial removal keeps other calls of that name.
    remaining_names = {s["name"] for s in changed["spans"] if s["kind"] == "tool" and s["seq"] not in seqs}
    for s in changed["spans"]:
        attrs = s.get("attributes", {})
        if "tool_calls" in attrs:
            attrs["tool_calls"] = [c for c in attrs["tool_calls"]
                                   if c.get("function", {}).get("name") not in names - remaining_names]
    changed["spans"] = [s for s in changed["spans"] if s["seq"] not in seqs]
    return changed


def audit_task(job):
    task, trace, tools, golden_path, root, executable = job
    access = {t["name"]: t["access"] for t in tools}
    reads = [s for s in trace["spans"] if s["kind"] == "tool" and access.get(s["name"]) == "read"]
    cases = []
    for name in sorted({s["name"] for s in reads}):
        seqs = {s["seq"] for s in reads if s["name"] == name}
        cases.append({"case": "remove_tool", "tool": name, "removed_seqs": sorted(seqs),
                      **grade(task, remove_reads(trace, seqs), tools)})
    for span in reads:
        if sum(s["name"] == span["name"] for s in reads) > 1:
            cases.append({"case": "remove_one_read", "tool": span["name"], "removed_seqs": [span["seq"]],
                          **grade(task, remove_reads(trace, {span["seq"]}), tools)})
        try:
            body = json.loads(span.get("tool_result", ""))
        except (TypeError, ValueError):
            continue
        if isinstance(body, dict) and isinstance(body.get("items"), list):
            for index, record in enumerate(body["items"]):
                changed = copy.deepcopy(trace)
                target = next(s for s in changed["spans"] if s["seq"] == span["seq"])
                partial = copy.deepcopy(body)
                del partial["items"][index]
                target["tool_result"] = json.dumps(partial, ensure_ascii=False)
                cases.append({"case": "remove_one_record", "tool": span["name"], "span_seq": span["seq"],
                              "record_index": index, "record": record, **grade(task, changed, tools)})
    cases.append({"case": "remove_all_reads", "removed_seqs": [s["seq"] for s in reads],
                  **grade(task, remove_reads(trace, {s["seq"] for s in reads}), tools)})
    required, optional = requirements(task)
    observed = {s["name"] for s in reads}
    issues = []
    for name in sorted(required - observed):
        issues.append({"tool": name, "issue": "required_source_missing_from_reference"})
    for name in sorted(observed - required - optional.keys()):
        issues.append({"tool": name, "issue": "unreviewed_read_source"})
    read_gates = {c["seq"] for c in task["conditions"]
                  if c["kind"] in {"link", "calls"} and condition_gate(c["kind"], c["spec"])}
    for case in cases:
        if case["case"] == "remove_tool":
            name = case["tool"]
            case["required"] = name in required
            case["review_reason"] = ("공개 업무 규칙에 필요한 원본 조회다." if name in required else optional.get(name))
            if name in required and (case["success"] or not read_gates.intersection(case["failed_conditions"])):
                issues.append({"tool": name, "issue": "required_read_not_blocked_by_link_or_calls"})
        elif case["case"] == "remove_one_record":
            case["diagnostic_only"] = True  # not necessarily an executable response of the fixed public tool
    live = []
    if executable:
        from build_pack_next_types import run_reference
        from repair_dev8_priority58 import plan_from

        plan = plan_from(trace, set())
        trial = run_reference(root, {"task": task}, "single", plan)
        baseline = grade(task, trial["trace"], tools)
        live.append({"case": "reference", **baseline})
        if not baseline["success"]:
            issues.append({"issue": "executable_reference_failed"})
        for case in cases:
            if case["case"] not in {"remove_tool", "remove_all_reads", "remove_one_read"}:
                continue
            removed = set(case["removed_seqs"])
            kept_trace = remove_reads(trace, removed)
            changed_plan = plan_from(kept_trace, set())
            trial = run_reference(root, {"task": task}, "single", changed_plan)
            actual = grade(task, trial["trace"], tools)
            live.append({"case": case["case"], "tool": case.get("tool"), "removed_seqs": case["removed_seqs"], **actual})
            if ((case["case"] == "remove_all_reads" or case.get("required"))
                    and (actual["success"] or not read_gates.intersection(actual["failed_conditions"]))):
                issues.append({"tool": case.get("tool"), "issue": "executable_required_read_omission_passed"})
    return {"task_code": task["code"], "template": task["template"], "golden": golden_path,
            "trace_hash": canonical_hash(trace), "baseline": grade(task, trace, tools),
            "read_tools": sorted(observed), "required_read_groups": sorted(required),
            "optional_read_reasons": {name: optional[name] for name in sorted(observed & optional.keys())},
            "read_gate_seqs": [c["seq"] for c in task["conditions"]
                               if c["kind"] in {"link", "calls"} and condition_gate(c["kind"], c["spec"])],
            "cases": cases, "executable_cases": live, "issues": issues}


def audit(root, workers=4, executable=False):
    pack = read(root / "pack.json")
    tools = read(root / "practice/servers.json")["tools"]
    split = {t["code"]: t["split"] for t in pack["templates"]}
    selected = [t for t in pack["tasks"] if not requires_truth_judge(t["conditions"])]
    goldens = {}
    for g in pack["golden"]:
        if g["kind"] == "success":
            goldens.setdefault(g["task_code"], g["trace"])
    jobs = [(t, read(root / goldens[t["code"]]), tools, goldens[t["code"]], root, executable) for t in selected]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(audit_task, jobs, chunksize=5))
    for row in rows:
        row["split"] = split[row["template"]]
    manifest = read(root / "practice/servers.json")
    return {"pack_content_hash": pack_content_hash(pack), "fixture_hash": manifest["fixture_hash"],
            "server_version": manifest["version"], "rule_only_tasks": len(rows),
            "review_inventory_hash": canonical_hash({t["code"]: [sorted(requirements(t)[0]), requirements(t)[1]] for t in selected}),
            "split_counts": dict(Counter(r["split"] for r in rows)),
            "mutations": sum(len(r["cases"]) for r in rows), "new_api_calls": 0, "db_modified": False,
            "executable_cases": sum(len(r["executable_cases"]) for r in rows),
            "required_source_groups": sum(len(r["required_read_groups"]) for r in rows),
            "issues": [{"task_code": r["task_code"], **issue} for r in rows for issue in r["issues"]],
            "method": "public-rule source inventory + link/calls checks + saved-trace mutations + optional fixed-engine replay",
            "limitations": ["AI review, not an independent human audit; reference path per task, not every possible path.",
                            "Record-removal diagnostics can fabricate responses unavailable through the public tool and are not proof of a reachable omission.",
                            "No claim that link proves use of the evidence, exhaustive reasoning, or correct arithmetic on arbitrary inputs.",
                            "Inventory names describe reference source groups; equivalent tools and reads remain allowed by existing pack conditions."],
            "tasks": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, default=ROOT / "packs/it_ops/v0.5-350-1223-draft")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--executable", action="store_true", help="also replay omission plans in the real engine with FakeModel")
    args = parser.parse_args()
    result = audit(args.pack.resolve(), executable=args.executable)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "tasks"}, ensure_ascii=False), flush=True)
    if result["issues"]:
        raise SystemExit(1)
