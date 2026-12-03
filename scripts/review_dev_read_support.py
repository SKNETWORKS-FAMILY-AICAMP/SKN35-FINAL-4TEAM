"""Audit dev-only read dispatch and schema-valid argument variation; no API, DB, or writes."""

# ruff: noqa: E402

import argparse
import copy
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.2"
sys.path.insert(0, str(ROOT / "backend/src"))
from pack_scope_v02 import read, write


def result_kind(result):
    if isinstance(result, dict) and result.get("ok") is False:
        return result.get("error", result.get("reason", "business_failure"))
    return "data"


def variations(arguments, schema, table=None):
    required = set(schema.get("required", []))
    for key, value in arguments.items():
        if key not in required:
            changed = copy.deepcopy(arguments)
            del changed[key]
            yield "omit_optional:" + key, changed
        if isinstance(value, str):
            yield "different_value:" + key, {**arguments, key: value + "__AUDIT_NO_MATCH__"}
    table = table or {}
    rows = table.get("items", [])
    rows = [r for page in table.get("pages", [rows]) for r in page]
    for key in schema.get("properties", {}):
        if key in arguments:
            continue
        value = next((r[key] for r in rows if key in r), None)
        if key == "cursor":
            value = "0"
        elif key == "query":
            text = next((r.get("text") for r in rows if r.get("text")), "")
            value = text.split()[0] if text else None
        if value is not None:
            yield "public_value:" + key, {**arguments, key: value}


def build():
    spec = importlib.util.spec_from_file_location("dev_read_support_server", PACK / "practice/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    pack = read(PACK / "pack.json")
    dev = {t["code"] for t in pack["templates"] if t["split"] == "dev"}
    tasks = [t for t in pack["tasks"] if t["template"] in dev]
    legacy, new = read(PACK / "data/legacy_reads.json"), read(PACK / "data/new_tasks.json")
    plans = read(PACK / "reference/plans.json")
    rows = []
    for task in tasks:
        data = server.PackData(task["code"])
        is_new = task["code"] in new
        baselines, probes, problems = [], [], []
        if is_new:
            calls = [(name, args, None) for name, args in plans[task["code"]]["calls"]
                     if name in data.tools and data.tools[name]["access"] == "read"]
        else:
            calls = [(json.loads(key)[0], json.loads(key)[1], expected)
                     for key, outcomes in legacy[task["code"]].items() for expected in outcomes]
        seen = set()
        for name, args, expected in calls:
            schema = data.tools[name]["parameters"]
            validator = Draft202012Validator(schema)
            validator.validate(args)
            result = data.call(name, args)
            matches = result == expected if not is_new else result_kind(result) != "unsupported_task_query"
            baselines.append({"tool": name, "args": args, "result_kind": result_kind(result), "matched": matches})
            if not matches:
                problems.append("baseline_dispatch_mismatch:" + name)
            table = new.get(task["code"], {}).get("tables", {}).get(name, {})
            if table.get("items") and isinstance(result, dict) and result.get("items") == []:
                problems.append("nonempty_table_filtered_to_empty:" + name)
            for mode, changed in variations(args, schema, table):
                key = json.dumps([name, changed], sort_keys=True)
                if key in seen or not validator.is_valid(changed):
                    continue
                seen.add(key)
                try:
                    response = data.call(name, changed)
                    kind = result_kind(response)
                    if is_new and name != "slack_search" and isinstance(response, dict) and kind == "data":
                        expected_rows = [r for r in table.get("items", [])
                                         if all(r.get(k) == v for k, v in changed.items())]
                        if response.get("items") != expected_rows:
                            problems.append("field_filter_mismatch:" + name)
                except (ValueError, KeyError, TypeError) as exc:
                    kind = "request_rejected:" + type(exc).__name__
                probes.append({"tool": name, "variation": mode, "args": changed, "result_kind": kind})
        optional_gap = sum(p["variation"].startswith("omit_optional:") and p["result_kind"] == "unsupported_task_query"
                           for p in probes)
        recommendation = "small_dev_pilot_with_documented_query_limits" if is_new else (
            "clarify_required_optional_arguments_before_live_pilot" if optional_gap else "fixed_scope_pilot_only")
        rows.append({"task_code": task["code"], "template": task["template"],
                     "adapter": "bounded_query" if is_new else "exact_replay",
                     "baseline_calls": baselines, "schema_valid_probes": probes, "problems": sorted(set(problems)),
                     "optional_omission_unsupported": optional_gap,
                     "recommendation": "repair_baseline_or_filter_before_pilot" if problems else recommendation})
    templates = []
    for code in sorted(dev):
        members = [r for r in rows if r["template"] == code]
        templates.append({"template": code, "tasks": len(members), "adapter": members[0]["adapter"],
                          "baseline_calls": sum(len(r["baseline_calls"]) for r in members),
                          "baseline_matches": sum(c["matched"] for r in members for c in r["baseline_calls"]),
                          "schema_valid_probes": sum(len(r["schema_valid_probes"]) for r in members),
                          "probe_results": dict(Counter(c["result_kind"] for r in members for c in r["schema_valid_probes"])),
                          "optional_omission_unsupported": sum(r["optional_omission_unsupported"] for r in members),
                          "recommendations": sorted({r["recommendation"] for r in members}),
                          "problems": sorted({p for r in members for p in r["problems"]})})
    return {"date": "2026-12-03", "kind": "dev_read_dispatch_audit_not_live_model_or_full_api_certification",
            "model_api_calls": 0, "held_tasks_probed": 0, "database_modified": False,
            "summary": {"templates": len(templates), "tasks": len(rows),
                        "template_adapters": dict(Counter(t["adapter"] for t in templates)),
                        "task_adapters": dict(Counter(r["adapter"] for r in rows)),
                        "baseline_calls": sum(t["baseline_calls"] for t in templates),
                        "baseline_matches": sum(t["baseline_matches"] for t in templates),
                        "schema_valid_probes": sum(t["schema_valid_probes"] for t in templates),
                        "task_recommendations": dict(Counter(r["recommendation"] for r in rows)),
                        "tasks_with_optional_contract_gap": sum(r["optional_omission_unsupported"] > 0 for r in rows),
                        "tasks_with_problems": sum(bool(r["problems"]) for r in rows)},
            "source_sha256": {name: hashlib.sha256((PACK / name).read_bytes()).hexdigest() for name in
                              ("pack.json", "practice/servers.json", "practice/server.py", "reference/runtime.py",
                               "data/legacy_reads.json", "data/new_tasks.json", "reference/plans.json")},
            "templates": templates, "tasks": rows,
            "limits": ["Internal authoring audit; never supply this report or plans/goldens to a candidate model.",
                       "Schema-valid variation does not prove an alternative query is semantically required by the task.",
                       "Invalid opaque cursors may satisfy the string schema and still be legitimately rejected.",
                       "An exact replay adapter may accept variations already registered as other exact routes.",
                       "New query adapters use task-scoped tables, exact field filters and JSON-substring Slack search, not full service APIs.",
                       "Successful dispatch includes expected business failures and empty results; it is not task success.",
                       "Uses direct PackData calls; no MCP timing, real model performance, output-rubric approval or write-path certification."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/role2_dev_read_support_1203.json")
    args = parser.parse_args()
    report = build()
    write(args.output, report)
    print(json.dumps(report["summary"], ensure_ascii=True))
