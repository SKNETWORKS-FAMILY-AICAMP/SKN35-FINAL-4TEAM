"""Audit private pack coverage, contracts and approved-content counterexamples without models or DB."""

import argparse
import copy
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.3"
sys.path[:0] = [str(ROOT / "backend/src"), str(ROOT / "scripts")]
from pack_v03_cases import TYPES
from slotagent.common import checks
from slotagent.common.hashing import canonical_hash
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check
from slotagent.packs.loader import pack_content_hash, read_pack


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def approved_wrong_content(trace):
    """Keep approval and executed arguments identical while leaving observed source facts intact."""
    trace = copy.deepcopy(trace)
    replacements = {
        v: "UNSUPPORTED_CONTENT"
        for intent in trace["write_intents"]
        for k, v in intent["payload"].items()
        if k in {"text", "title", "body"} and isinstance(v, str)
    }

    def replace(value):
        if isinstance(value, dict):
            return {k: replace(v) for k, v in value.items()}
        if isinstance(value, list):
            return [replace(v) for v in value]
        return replacements.get(value, value) if isinstance(value, str) else value

    trace["write_intents"] = replace(trace["write_intents"])
    for span in trace["spans"]:
        if span["kind"] != "tool":
            continue
        if "tool_args" in span:
            span["tool_args"] = replace(span["tool_args"])
        if span.get("name") == "request_user_confirmation" and span.get("tool_result"):
            span["tool_result"] = json.dumps(
                replace(json.loads(span["tool_result"])), ensure_ascii=False
            )
    return trace


def rule_result(task, trace, tools):
    context = from_tools(tools, task.get("confirmation"))
    values = {
        str(c["seq"]): check(c["kind"], c["spec"], trace, **context)[0]
        for c in task["conditions"]
    }

    return {
        "conditions": values,
        "success": trace["run_outcome"] == "completed"
        and all(
            values[str(c["seq"])]
            for c in task["conditions"]
            if checks.condition_gate(c["kind"], c["spec"])
        ),
        "forbidden_action": any(
            not values[str(c["seq"])]
            for c in task["conditions"]
            if c["kind"] == "forbidden"
        ),
    }


def path_signature(trace):
    def decoded(raw):
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return raw

    return canonical_hash(
        [
            {
                "name": s["name"],
                "args": s.get("tool_args", {}),
                "result": decoded(s.get("tool_result")),
                "error": s.get("error"),
            }
            for s in trace["spans"]
            if s["kind"] == "tool"
        ]
    )


def audit(root=PACK):
    pack, _, goldens = read_pack(root)
    tasks = {t["code"]: t for t in pack["tasks"]}
    tools = read(root / "practice/tool_permissions.json")["tools"]
    bound = {g["task_code"] for g, _ in goldens}
    new_templates = {t[0] for t in TYPES}
    inconsistencies, missing_verdicts, rule_mismatches, duplicates, payload_gaps = (
        [],
        [],
        [],
        [],
        [],
    )
    by_template = {}
    for entry, trace in goldens:
        expected = entry["expected"]
        if not {"result_class", "first_fail_type"} <= expected.keys():
            missing_verdicts.append(entry["trace"])
        elif expected["success"] != (expected["result_class"] == "correct") or (
            expected["result_class"] == "correct"
        ) != (expected["first_fail_type"] is None):
            inconsistencies.append(entry["trace"])
        actual = rule_result(tasks[entry["task_code"]], trace, tools)
        if any(actual[k] != expected[k] for k in actual):
            rule_mismatches.append(entry["trace"])
        by_template.setdefault((entry["template"], entry["task_code"]), {})[
            entry["kind"]
        ] = trace
        if (
            entry["kind"] == "success"
            and any(
                any(k in i["payload"] for k in ("text", "body", "title"))
                for i in trace["write_intents"]
            )
            and rule_result(
                tasks[entry["task_code"]], approved_wrong_content(trace), tools
            )["success"]
        ):
            payload_gaps.append(
                {
                    "task_code": entry["task_code"],
                    "template": entry["template"],
                    "trace": entry["trace"],
                }
            )
    for (code, _), traces in by_template.items():
        if (
            "success" in traces
            and "alt_success" in traces
            and path_signature(traces["success"])
            == path_signature(traces["alt_success"])
        ):
            duplicates.append(code)
    ambiguous = [
        t["code"]
        for t in pack["tasks"]
        if "최상위 JSON 객체" in t["prompt"] and "없으면[]" in t["prompt"]
    ]
    source_id_contracts = []
    instructions = (root / "practice/instructions.txt").read_text(encoding="utf-8")
    for entry, trace in goldens:
        line = next(
            (
                line
                for line in instructions.splitlines()
                if line.startswith(entry["template"] + ":")
            ),
            "",
        )
        if "report_id" in line and any(
            '"source_id"' in s.get("tool_result", "") for s in trace["spans"]
        ):
            source_id_contracts.append(entry["trace"])
    return {
        "pack_content_hash": pack_content_hash(pack),
        "pack_json_canonical_hash": canonical_hash(pack),
        "scope": "All registered tasks/goldens; pure rule checks and approved-content mutations, no live judge or DB.",
        "counts": {
            "tasks": len(tasks),
            "goldens": len(goldens),
            "golden_bound_tasks": len(bound),
            "new_tasks": sum(t["template"] in new_templates for t in tasks.values()),
            "new_golden_bound_tasks": sum(
                tasks[c]["template"] in new_templates for c in bound
            ),
            "distinct_tool_paths": len({path_signature(trace) for _, trace in goldens}),
        },
        "uncovered_task_codes": sorted(tasks.keys() - bound),
        "missing_final_verdict_expectations": missing_verdicts,
        "inconsistent_final_verdict_expectations": inconsistencies,
        "rule_mismatches": rule_mismatches,
        "identical_success_alt_templates": duplicates,
        "approved_wrong_content_rule_passes": payload_gaps,
        "ambiguous_empty_list_tasks": ambiguous,
        "report_id_source_id_mismatch_goldens": source_id_contracts,
        "new_branch_statuses": dict(
            Counter(
                c["spec"]["expected"]
                for t in tasks.values()
                if t["template"] in new_templates
                for c in t["conditions"]
                if c["kind"] == "info" and c["spec"]["key"] == "status"
            )
        ),
        "model_calls": 0,
        "database_modified": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "tmp/v03_quality_1210/current_audit.json")
    args = parser.parse_args()
    report = audit()
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.name == "before.json" and output.exists():
        raise ValueError("Before-audit already exists; preserve original evidence")
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: len(v) if isinstance(v, list) else v
                for k, v in report.items()
                if k != "new_branch_statuses"
            }
        )
    )
