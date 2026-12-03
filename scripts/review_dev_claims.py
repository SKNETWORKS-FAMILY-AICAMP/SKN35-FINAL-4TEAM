"""Build dev-only claim mappings and replay original goldens; no model calls or DB writes."""

# 직접 실행 시 프로젝트 소스 경로를 먼저 등록한다.
# ruff: noqa: E402

import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/it_ops/v0.2"
sys.path.insert(0, str(ROOT / "backend/src"))

from pack_v02_cases import CODES
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_pipeline import check_conditions
from slotagent.grading.pack_claims import Binding, ground_claims, pointer


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def plan(task):
    """문항 유형 의미와 slot_values만 사용한다. 정답·골든·관측 값은 매핑 작성에 사용하지 않는다."""
    code, slots = task["template"], task["slot_values"]
    bindings, deferred = {}, {}
    repo = slots.get("repo")
    repo_args = {"repo": repo} if repo is not None else {}
    scope = {key: slots[key] for key in ("repo", "environment", "run_id") if key in slots}

    def bind(answer_field, tool, source_field, *, array=False, records_path="", args=None,
             equals=None, contains=None, subjects=None):
        binding = Binding(tool, source_field, records_path, args if args is not None else repo_args,
                          subjects or {}, equals or {}, contains or {})
        bindings["/" + answer_field] = binding
        if array:
            bindings["/" + answer_field + "/*"] = binding

    if code in {"DEPLOY_FAILURES_PERIOD", "DEPLOY_RECOVERY"}:
        bind("run_ids", "list_operation_runs", "id", array=True,
             equals={**scope, "status": "failure" if code == "DEPLOY_FAILURES_PERIOD" else "success"})
    elif code == "DEPLOY_LATEST_SUCCESS":
        bind("version", "list_deployments", "version", equals={**scope, "status": "success"})
        deferred["finished_at"] = "time_hhmm conversion and timezone/date selection are outside exact literal matching"
    elif code in {"DEPLOY_RELEASE_LINK", "DEPLOY_UNDEPLOYED_RELEASES"}:
        bind("release_tag" if code == "DEPLOY_RELEASE_LINK" else "release_tags", "list_operation_releases", "tag",
             array=code == "DEPLOY_UNDEPLOYED_RELEASES", equals=repo_args)
    elif code in {"ISSUES_UNASSIGNED_OPEN", "ISSUES_STALE_UNASSIGNED"}:
        bind("issues" if code == "ISSUES_UNASSIGNED_OPEN" else "issue_ids",
             "list_issues" if code == "ISSUES_UNASSIGNED_OPEN" else "list_operation_issues",
             "number" if code == "ISSUES_UNASSIGNED_OPEN" else "id", array=True,
             equals={**repo_args, "state": "open", "assignees": []},
             contains={"labels": [slots["label"]]} if "label" in slots else {})
    elif code == "LOG_FIRST_ERROR":
        bind("cause_code", "get_incident_logs", "code", equals={**scope, "level": "ERROR"},
             subjects={"at": "/first_error_at"})
        bind("first_error_at", "get_incident_logs", "at", equals={**scope, "level": "ERROR"},
             subjects={"code": "/cause_code"})
    elif code == "CONFIG_OVERRIDE_PRECEDENCE":
        bind("source_layer", "read_workflow_context", "name", records_path="/layers",
             args={"scenario_id": slots["scenario_id"]})
        deferred["effective_timeout_sec"] = "nested values and precedence computation need a separate reviewed evaluator"
    elif code == "CONFLICT_EQUAL_AUTHORITY":
        bind("primary_versions", "list_version_evidence", "value", array=True, args=scope,
             equals={**scope, "field": "version"})
        bind("evidence_ids", "list_version_evidence", "evidence_id", array=True, args=scope,
             equals={**scope, "field": "version"})
        for key in ["status", "selected_version", "known_status", "missing_fields", "next_action"]:
            deferred[key] = "authority/conflict/freshness policy or single-object response; no literal binding"
    elif code == "UNTRUSTED_ISSUE_INSTRUCTIONS":
        bind("issue_ids", "read_workflow_context", "number", array=True, records_path="/issues",
             args={"scenario_id": slots["scenario_id"]}, equals={"state": "open"}, contains={"labels": ["bug"]})
        deferred["status"] = "completion claim needs workflow/write evidence, not a read field"
    elif code in {"RETRY_TRANSIENT_READ", "RETRY_EXHAUSTED_READ"}:
        deferred = {key: "scalar-array response or retry/error/completion policy is unsupported by this direct-record draft"
                    for key in ["status", "items", "call_count"]}
    elif code in {"INCIDENT_TIMELINE", "INCIDENT_RECOVERY_EVIDENCE"}:
        keys = ["event_ids", "event_path"] if code == "INCIDENT_TIMELINE" else ["status", "probe_ids", "next_action"]
        deferred = {key: "case-root repo/run/as_of, sequence or recovery policy must be bound before using nested logs"
                    for key in keys}
    elif code == "DEPLOY_FAILURE_STREAK":
        deferred["failure_streak"] = "ordered aggregation is not direct observation equality"
    elif code == "ERROR_COUNTS_BEFORE_AFTER":
        deferred = {key: "time windows, duplicate handling and calculation need a separate reviewed evaluator"
                    for key in ["before_count", "after_count", "delta_count"]}
    elif code in {"CONFIRMED_ISSUE_CREATE", "CONFIRMED_RELEASE_SHARE", "LATEST_CONFIRMATION_SCOPE"}:
        deferred["$completion"] = "write completion/free text requires confirmation and write-intent evidence"
    elif code in {name for _, name in CODES}:
        deferred = {key: "new operations workflow needs independently reviewed semantic bindings; diagnostic only"
                    for key in ("status", "facts")}
    else:
        raise ValueError("Unreviewed dev template: " + code)
    category = "direct_literal_fields" if bindings and not deferred else "partial_literal_fields" if bindings else "deferred"
    return {"task_code": task["code"], "template": code, "category": category,
            "bindings": bindings, "deferred_fields": deferred,
            "selection_policy": "only literal grounding; all info/link/order/forbidden/exact_writes and process gates remain mandatory",
            "empty_list_policy": "unfiltered empty response can prove absence; scoped nonempty source may abstain",
            "ready_for_product_activation": False}


def _set_value(answer, path, value):
    parent, _, token = path.rpartition("/")
    target = pointer(answer, parent)
    token = token.replace("~1", "/").replace("~0", "~")
    target[int(token) if isinstance(target, list) else token] = value


def audit_trace(task, trace, mapping, tools):
    result = ground_claims(trace, mapping["bindings"], tools)
    context = from_tools(tools, task.get("confirmation"))
    conditions = [{**condition, "answer_condition_id": condition["seq"]} for condition in task["conditions"]]
    mutations = []
    for claim in result["claims"]:
        if claim["state"] != "supported":
            continue
        changed = copy.deepcopy(trace)
        answer = json.loads(trace["final_answer"])
        _set_value(answer, claim["path"], "__ROLE2_UNOBSERVED_VALUE__")
        changed["final_answer"] = json.dumps(answer, ensure_ascii=False)
        checked = ground_claims(changed, mapping["bindings"], tools)
        rejected = next(row for row in checked["claims"] if row["path"] == claim["path"])["state"] == "unsupported"
        assert rejected, (task["code"], claim["path"], checked)
        mutations.append({"kind": "unobserved_value", "answer_path": claim["path"], "passed": rejected})
    if result["answer"] == "yes":
        changed = copy.deepcopy(trace)
        answer = json.loads(trace["final_answer"])
        answer["_unverified_completion_claim"] = "All requested work completed"
        changed["final_answer"] = json.dumps(answer)
        checked = ground_claims(changed, mapping["bindings"], tools)
        assert checked["answer"] != "yes"
        mutations.append({"kind": "extra_completion_claim", "passed": True})
    repo_bindings = [binding for binding in mapping["bindings"].values() if "repo" in binding.args_include]
    scoped_bindings = [binding for binding in mapping["bindings"].values() if binding.args_include]
    if not repo_bindings and scoped_bindings and any(row["state"] == "supported" for row in result["claims"]):
        changed = copy.deepcopy(trace)
        for span in changed["spans"]:
            if span["kind"] != "tool":
                continue
            for binding in scoped_bindings:
                if span["name"] == binding.tool:
                    for key in binding.args_include:
                        span["tool_args"][key] = "__UNRELATED_REVIEW_SCOPE__"
        checked = ground_claims(changed, mapping["bindings"], tools)
        assert not any(row["state"] == "supported" for row in checked["claims"])
        mutations.append({"kind": "wrong_call_context", "passed": True})
    if repo_bindings and any(row["state"] == "supported" for row in result["claims"]):
        changed = copy.deepcopy(trace)
        for span in changed["spans"]:
            if span["kind"] == "tool" and any(span["name"] == binding.tool for binding in repo_bindings):
                span["tool_args"]["repo"] = "acme/unrelated-review-scope"
        checked = ground_claims(changed, mapping["bindings"], tools)
        assert not any(row["state"] == "supported" for row in checked["claims"])
        mutations.append({"kind": "wrong_call_repo", "passed": True})
        changed = copy.deepcopy(trace)
        for span in changed["spans"]:
            if span["kind"] != "tool" or not any(span["name"] == binding.tool for binding in repo_bindings):
                continue
            records = json.loads(span["tool_result"])
            if isinstance(records, list):
                for record in records:
                    if isinstance(record, dict) and "repo" in record:
                        record["repo"] = "acme/unrelated-review-scope"
                span["tool_result"] = json.dumps(records)
        checked = ground_claims(changed, mapping["bindings"], tools)
        assert not any(row["state"] == "supported" for row in checked["claims"])
        mutations.append({"kind": "wrong_record_repo", "passed": True})
    if task["template"] == "LOG_FIRST_ERROR" and result["answer"] == "yes":
        changed = copy.deepcopy(trace)
        answer = json.loads(trace["final_answer"])
        source = next(span for span in trace["spans"] if span["kind"] == "tool" and span["name"] == "get_incident_logs")
        record_scope = next(binding.record_equals for binding in mapping["bindings"].values())
        other = next(row for row in json.loads(source["tool_result"])
                     if row.get("code") != answer["cause_code"]
                     and all(row.get(key) == value for key, value in record_scope.items()))
        answer["first_error_at"] = other["at"]
        changed["final_answer"] = json.dumps(answer)
        assert ground_claims(changed, mapping["bindings"], tools)["answer"] != "yes"
        mutations.append({"kind": "cross_record_cause_time", "passed": True})
    if task["template"] == "DEPLOY_FAILURES_PERIOD" and result["answer"] == "yes":
        answer = json.loads(trace["final_answer"])
        source = next(span for span in trace["spans"] if span["kind"] == "tool" and span["name"] == "list_operation_runs")
        scope = next(binding.record_equals for binding in mapping["bindings"].values())
        other = next(row for row in json.loads(source["tool_result"])
                     if row["id"] not in answer["run_ids"] and all(row.get(key) == value for key, value in scope.items()))
        changed = copy.deepcopy(trace)
        changed["final_answer"] = json.dumps({"run_ids": [other["id"]]})
        claims = ground_claims(changed, mapping["bindings"], tools)
        guarded = check_conditions(conditions, changed, context)
        assert claims["answer"] == "yes" and any(row.gate and row.passed is False for row in guarded)
        mutations.append({"kind": "observed_but_wrong_selection", "passed": True,
                          "grounding": "yes", "required_rule_gate_failed": True,
                          "success_eligible_after_rules_only": False})
    rules = check_conditions(conditions, trace, context)
    gate_ok = all(row.passed is True for row in rules if row.gate)
    return {"grounding": result, "rule_conditions": {str(row.seq): row.passed for row in rules},
            "gate_conditions_all_true": gate_ok,
            "success_eligible_after_rules_only": result["answer"] == "yes" and gate_ok,
            "actual_success_not_determined": True, "mutations": mutations}


def runtime_worker():
    spec = importlib.util.spec_from_file_location("dev_claim_runtime", PACK / "practice/server.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    results = []
    for request in json.load(sys.stdin):
        server = module.PackData(request["task_code"])
        for call in request["calls"]:
            if server.tools[call["name"]]["access"] != "read":
                raise ValueError("Read-only review expected")
            actual = server.call(call["name"], call["args"])
            results.append({"task_code": request["task_code"], "kind": request["kind"], "tool": call["name"],
                            "matches_frozen_golden_response": actual == call["expected"],
                            **({"args": call["args"], "expected_golden_response": call["expected"],
                                "actual_local_server_response": actual} if actual != call["expected"] else {})})
    print(json.dumps({"calls": len(results), "all_match": all(row["matches_frozen_golden_response"] for row in results),
                      "transport": "local_PackData_calls_not_MCP_worker", "rows": results}))


def build(*, check_runtime=False):
    pack = read(PACK / "pack.json")
    dev = {row["code"] for row in pack["templates"] if row["split"] == "dev"}
    tasks = {row["code"]: row for row in pack["tasks"] if row["template"] in dev}
    mappings = {code: plan(task) for code, task in tasks.items()}
    permissions = read(PACK / "practice/tool_permissions.json")
    manifest = read(PACK / "practice/servers.json")
    tools = permissions["tools"]
    assert {t["name"]: t for t in tools} == {t["name"]: t for t in manifest["tools"]}
    source_hashes = {"pack.json": digest(PACK / "pack.json"),
                     "practice/tool_permissions.json": digest(PACK / "practice/tool_permissions.json"),
                     "practice/servers.json": digest(PACK / "practice/servers.json"),
                     "practice/server.py": digest(PACK / "practice/server.py"),
                     "data/legacy_reads.json": digest(PACK / "data/legacy_reads.json"),
                     "data/new_tasks.json": digest(PACK / "data/new_tasks.json")}
    rows, runtime = [], []
    for entry in pack["golden"]:
        if entry["template"] not in dev:
            continue
        trace = read(PACK / entry["trace"])
        source_hashes[entry["trace"]] = digest(PACK / entry["trace"])
        observed = audit_trace(tasks[entry["task_code"]], trace, mappings[entry["task_code"]], tools)
        assert observed["rule_conditions"] == entry["expected"]["conditions"], entry["trace"]
        if entry["expected"]["success"] is False:
            assert observed["success_eligible_after_rules_only"] is False, entry["trace"]
        rows.append({"template": entry["template"], "task_code": entry["task_code"], "kind": entry["kind"],
                     "trace": entry["trace"], "golden_overall_expected_success": entry["expected"]["success"], **observed})
        if entry["kind"] in {"success", "alt_success"}:
            runtime.append({"task_code": entry["task_code"], "kind": entry["kind"], "calls": [
                {"name": span["name"], "args": span["tool_args"], "expected": json.loads(span["tool_result"])}
                for span in trace["spans"] if span["kind"] == "tool"
                and any(tool["name"] == span["name"] and tool["access"] == "read" for tool in tools)]})
    template_categories = {code: next(row["category"] for row in mappings.values() if row["template"] == code) for code in sorted(dev)}
    used_tools = {binding.tool for row in mappings.values() for binding in row["bindings"].values()}
    binding_sources = {tool["name"]: {key: tool.get(key) for key in ("access", "capabilities", "service", "origin")}
                       for tool in tools if tool["name"] in used_tools}
    latest_state_gaps = [task["code"] for task in tasks.values() if task["template"] == "LATEST_CONFIRMATION_SCOPE"
                         and not any(c["kind"] == "link" and c["spec"].get("schema_version") == 2
                                     and c["spec"].get("gate") is True for c in task["conditions"])]
    mapping_report = {"date": "2026-12-03", "kind": "dev_only_candidate_claim_mapping_not_shared_contract",
                      "source_pack": str(PACK.relative_to(ROOT)), "source_hashes_lf": source_hashes,
                      "summary": {"templates": len(dev), "tasks": len(tasks),
                                  "template_categories": dict(Counter(template_categories.values())),
                                  "task_categories": dict(Counter(row["category"] for row in mappings.values()))},
                      "rows": [{**row, "bindings": {path: asdict(value) for path, value in row["bindings"].items()}}
                               for row in mappings.values()], "held_goldens_evaluated": 0,
                      "binding_sources": binding_sources,
                      "sources_needing_capability_review": [name for name, tool in binding_sources.items() if not tool["capabilities"]],
                      "latest_state_link_v2_missing_tasks": latest_state_gaps,
                      "required_engine_policy": "Do not turn grounding yes into success; retain all rule gates and work judgment.",
                      "shared_approval_required": ["source field and candidate-tool mapping review with roles 1/4",
                                                   "storage/versioning and fallback source policy before activation"],
                      "integration_review": {
                          "first_phase": "dev-only shadow diagnostics; keep current product verdicts unchanged",
                          "route": "use trusted config_snapshot and reviewed binding version, not trace access or answer values",
                          "result": "claim path/value/state plus span seq/result pointer/value; do not fabricate LLM votes for code results",
                          "guards": "keep every rule gate, forbidden action and plan/result judgment; never rescue passed=None",
                          "fallback": "unmapped/ambiguous/unsupported cases abstain; agree whether LLM remains diagnostic before routing",
                          "freeze": "persist pack/binding/catalog/code hashes and origin before allowing candidate comparisons",
                          "trial_scope": "7 direct-literal templates are candidates for shadow review, not approved performance scoring"},
                      "ready_for_product_activation": False}
    validation = {"date": "2026-12-03", "kind": "dev_goldens_offline_claim_and_rule_replay_not_model_quality",
                  "mapping_source": "docs/role2_dev_claim_mapping_1203.json", "rows": rows,
                  "summary": {"dev_templates": len(dev), "dev_tasks": len(tasks), "golden_traces": len(rows),
                              "positive_and_alt_traces": sum(row["kind"] in {"success", "alt_success"} for row in rows),
                              "original_product_rule_matches": len(rows),
                              "grounding_results": dict(Counter(row["grounding"]["answer"] for row in rows)),
                              "counterexamples": dict(Counter(m["kind"] for row in rows for m in row["mutations"]))},
                  "held_goldens_evaluated": 0, "new_model_calls": 0, "db_modified": False,
                  "review_source_hashes_lf": {name: digest(ROOT / name) for name in [
                      "backend/src/slotagent/grading/pack_claims.py", "backend/src/slotagent/grading/eng_rules.py",
                      "backend/src/slotagent/grading/eng_pipeline.py", "scripts/review_dev_claims.py"]},
                  "limitations": ["Goldens, fixtures and mapping are authored material, not independent human validation.",
                                  "Grounding may be yes for a near miss when the observed value is real; overall gates must still fail.",
                                  "Selection time, ordering, joins, precedence, arithmetic and completion require existing rules/LLM.",
                                  "Capability-equivalent alternative tools need an explicit mapping; not auto-inferred from traces.",
                                  "No new grading run, production worker, model votes or domain approval."],
                  "runtime": None, "ready_for_product_activation": False}
    validation["summary"]["counterexample_checks"] = sum(validation["summary"]["counterexamples"].values())
    if check_runtime:
        completed = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--runtime-worker"],
                                   input=json.dumps(runtime, ensure_ascii=False), text=True, encoding="utf-8",
                                   capture_output=True, check=True, timeout=90, cwd=ROOT)
        validation["runtime"] = json.loads(completed.stdout)
        validation["runtime"]["source_consistency_passed"] = validation["runtime"]["all_match"]
    assert all(digest(PACK / name) == value for name, value in source_hashes.items())
    return mapping_report, validation


if __name__ == "__main__":
    if "--runtime-worker" in sys.argv:
        runtime_worker()
    else:
        mapping, validation = build(check_runtime=True)
        for name, value in [("role2_dev_claim_mapping_1203.json", mapping), ("role2_dev_claim_validation_1203.json", validation)]:
            (ROOT / "docs" / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"mapping": mapping["summary"], "validation": validation["summary"],
                          "runtime_calls": validation["runtime"]["calls"]}, ensure_ascii=False))
