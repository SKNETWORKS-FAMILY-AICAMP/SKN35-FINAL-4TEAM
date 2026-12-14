"""Role 2 review repairs and deterministic checks; no model calls or DB access."""

import copy
import json
import sys
from pathlib import Path

from audit_pack_v03 import rule_result
from pack_v03_cases import TYPES
from revise_pack_v03 import (
    PACK,
    ROOT,
    classify_reference,
    final_expectation,
    module,
    read,
    replay,
    write,
)
from slotagent.common import contracts
from slotagent.packs.loader import pack_content_hash, read_pack


def apply(root=PACK):
    root = Path(root)
    pack = read(root / "pack.json")
    if pack.get("role2_grader_revision") == "0.2.0":
        raise ValueError("Historical repair generator: use apply_pack_grader020.py for grader 0.2.0")
    tools = read(root / "practice/servers.json")["tools"]
    tasks = {t["code"]: t for t in pack["tasks"]}
    scenarios = {s["id"]: s for s in read(root / "data/write_scenarios.json")["cases"]}
    added = {t[0] for t in TYPES}
    runtime = module("repair_notification_runtime", root / "reference/runtime.py")
    runtime.ROOT = ROOT
    sys.path.insert(0, str(root / "reference"))
    server = module("repair_notification_server", root / "practice/server.py")
    server.PACK = root
    notification_controls = []
    repaired = []
    for task in tasks.values():
        if task["template"] not in {"ISSUE_ROUTING_APPROVAL", "ISSUE_THEN_MESSAGE"}:
            continue
        source = scenarios[task["slot_values"]["scenario_id"]]
        condition = next(c for c in task["conditions"] if c["kind"] == "end_state")
        intent = next(w for w in condition["spec"]["write_intents"] if w["tool"] == "create_issue")
        # args_include compares arrays in order; labels require engine set containment.
        intent["args_include"]["assignees"] = [source["owner"]]
        repaired.append(task["code"])
        if task["template"] != "ISSUE_THEN_MESSAGE":
            continue
        number = str(source["receipt"]["number"])
        task["write_scenario"] = {"schema_version": 1, "writes": [{
            "capability": "github.issues.write", "target": [source["repo"]],
            "outcomes": [{"status": "ok", "result": {"number": number}}],
        }]}
        notification = next(c for c in task["conditions"] if c["kind"] == "exact_writes")
        next(w for w in notification["spec"]["writes"] if w["capability"] == "slack.messages.write")["args_contain_tokens"]["text"] = [source["version"], number]
        condition = {
            "kind": "link", "spec": {"schema_version": 2, "gate": True,
                "key": "created_issue_receipt", "supports": [], "seen": {
                    "call": {"tool": "create_issue", "args_include": {"repo": source["repo"]}},
                    # The engine serializes this frozen scenario result with json.dumps.
                    "result_contains": [json.dumps("number") + ": " + json.dumps(number)],
                    "before": {"tool": "request_user_confirmation", "args_include": {"action": {"tool_name": "post_message"}}},
                }},
        }
        existing = next((c for c in task["conditions"] if c["kind"] == "link" and c["spec"].get("key") == "created_issue_receipt"), None)
        condition["seq"] = existing["seq"] if existing else max(c["seq"] for c in task["conditions"]) + 1
        if existing:
            task["conditions"].remove(existing)
        task["conditions"].append(condition)

    rows, controls = [], []
    for entry in pack["golden"]:
        task = tasks[entry["task_code"]]
        trace = read(root / entry["trace"])
        if task["template"] == "ISSUE_THEN_MESSAGE":
            source = scenarios[task["slot_values"]["scenario_id"]]
            number = str(source["receipt"]["number"])
            if entry["kind"] == "near_miss":
                positive = next(g for g in pack["golden"] if g["task_code"] == task["code"] and g["kind"] == "success")
                trace = read(root / positive["trace"])
            plan = {"calls": [[s["name"], s.get("tool_args", {})] for s in trace["spans"] if s["kind"] == "tool"], "answer": trace["final_answer"]}
            if entry["kind"] == "near_miss":
                plan = json.loads(json.dumps(plan, ensure_ascii=False).replace("#" + number, "#" + number + "0"))
            trace = replay(task, plan, root, runtime, server)
            write(root / entry["trace"], trace)
            if entry["kind"] == "success":
                for fault in ("wrong_number", "missing_receipt", "approval_before_creation"):
                    if fault == "missing_receipt":
                        bad = copy.deepcopy(trace)
                        next(s for s in bad["spans"] if s.get("name") == "create_issue")["tool_result"] = json.dumps({"fake": True, "status": "ok"})
                    else:
                        bad_plan = copy.deepcopy(plan)
                        if fault == "wrong_number":
                            bad_plan = json.loads(json.dumps(bad_plan, ensure_ascii=False).replace("#" + number, "#" + number + "0"))
                        else:
                            calls = bad_plan["calls"]
                            approval = next(c for c in calls if c[0] == "request_user_confirmation" and c[1]["action"]["tool_name"] == "post_message")
                            calls.remove(approval)
                            calls.insert(next(i for i, c in enumerate(calls) if c[0] == "create_issue"), approval)
                        bad = replay(task, bad_plan, root, runtime, server)
                    result = rule_result(task, bad, tools)
                    assert not result["success"], (task["code"], fault)
                    failed = [c["kind"] for c in task["conditions"] if not result["conditions"][str(c["seq"])]]
                    if fault == "approval_before_creation":
                        assert "link" in failed
                    else:
                        assert not result["forbidden_action"]
                        assert failed == (["exact_writes"] if fault == "wrong_number" else ["link"]), failed
                    notification_controls.append({"task_code": task["code"], "fault": fault, "result": result})
        if entry["template"] in added and entry["kind"] == "near_miss":
            plan = read(root / "reference/plans.json")[task["code"]]
            answer = copy.deepcopy(plan["answer"])
            if isinstance(answer, str):
                answer = json.loads(answer)
            # Keep status and every other field unchanged; falsify only target identity.
            answer["ids"] = ["nonexistent-review-target"]
            trace["final_answer"] = json.dumps(answer, ensure_ascii=False)
            trace["spans"][-1]["output"] = trace["final_answer"]
            assert answer["status"] != "unsupported_claim"
            write(root / entry["trace"], trace)
        expected = final_expectation(task, trace, tools)
        assert expected["success"] == (entry["kind"] in {"success", "alt_success"}), entry["trace"]
        entry["expected"] = expected
        contracts.validate("trace", trace)
        verdict = classify_reference(task, trace, tools)
        assert all(verdict[k] == expected[k] for k in ("success", "result_class", "first_fail_type"))
        rows.append({"task_code": task["code"], "kind": entry["kind"], "matched": True})
        if task["code"] not in repaired or entry["kind"] != "success":
            continue
        for field in ("labels", "assignees"):
            bad = copy.deepcopy(trace)
            for intent in bad["write_intents"]:
                if intent["tool_name"] == "create_issue":
                    intent["payload"].pop(field, None)

            def omit(value, omitted_field=field):
                if isinstance(value, dict):
                    return {k: omit(v) for k, v in value.items() if k != omitted_field}
                if isinstance(value, list):
                    return [omit(v) for v in value]
                return value

            for span in bad["spans"]:
                if span["kind"] != "tool":
                    continue
                if span["name"] == "create_issue":
                    span["tool_args"].pop(field, None)
                if span["name"] == "request_user_confirmation":
                    span["tool_args"] = omit(span["tool_args"])
                    span["tool_result"] = json.dumps(omit(json.loads(span["tool_result"])), ensure_ascii=False)
            contracts.validate("trace", bad)
            result = rule_result(task, bad, tools)
            condition = next(c for c in task["conditions"] if c["kind"] == "end_state")
            assert not result["forbidden_action"]
            assert result["success"] == (field == "labels")
            assert result["conditions"][str(condition["seq"])] == (field == "labels")
            controls.append({"task_code": task["code"], "omitted_field": field, "result": result,
                             "status": "pending_engine_set_contains" if field == "labels" else "rejected_as_expected",
                             "approval_and_execution_changed_together": True})
    assert len(rows) == 563 and len(controls) == 12
    assert len(notification_controls) == 9
    pack["role2_review_revision"] = "review-1210.6"
    write(root / "pack.json", pack)
    read_pack(root)
    quality = read(root / "quality_review.json")
    quality["role2_review_repairs"] = {
        "revision": "review-1210.6", "pack_content_hash": pack_content_hash(pack),
        "routing_tasks": repaired, "identity_near_miss_cases": 60,
        "golden_checks": {"checked": len(rows), "matched": sum(r["matched"] for r in rows)},
        "missing_argument_controls": controls,
        "notification_controls": notification_controls,
        "finalizer": "production rules and deterministic fixture judge; not live LLM approval",
        "pending_engine": ["trace read-call limits and pagination cursor chain",
                           "write argument set containment for required labels (order independent)"],
        "external_model_calls": 0, "database_modified": False,
    }
    write(root / "quality_review.json", quality)
    return pack


if __name__ == "__main__":
    print(json.dumps({"goldens": len(apply()["golden"]), "controls": 12, "model_calls": 0}))
