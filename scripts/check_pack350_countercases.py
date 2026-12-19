"""Wrong solutions that must fail, and requests that must agree with the business data (12/19 review findings).

Each counter case runs the real engine with FakeModel: no paid model calls, no DB.
    .venv/Scripts/python.exe scripts/check_pack350_countercases.py packs/it_ops/v0.5-350-1222 --valid-paths
"""

import argparse
import copy
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import run_reference
from pack70_scenarios import make
from pack70_variants import variant
from prepare_pack70_authoring import build as inventory
from repair_dev8_priority58 import plan_from
from revise_pack_v03 import final_expectation, read

COUNT = re.compile(r"\d+건")
PRODUCTION_SUCCESS = {"environment": "production", "status": "success"}
OPEN_ISSUES = ("list_issues", {"state": "open"})
# Reads narrowed to the requested scope: each is as valid as the unfiltered read (① review of 1219).
NARROWED = {
    "DEPLOY_LATEST_SUCCESS": ("list_deployments", PRODUCTION_SUCCESS),
    "CONFIRMED_RELEASE_SHARE": ("list_deployments", PRODUCTION_SUCCESS),
    "DEPLOY_UNDEPLOYED_RELEASES": ("list_deployments", PRODUCTION_SUCCESS),
    "VULNERABILITY_DEPLOYED_FIX_VERIFICATION": ("list_deployments", PRODUCTION_SUCCESS),
    "DEPLOY_FAILURES_PERIOD": ("list_deployments", {"environment": "production", "status": "failure"}),
    "DEPLOY_RECOVERY": ("list_deployments", {"environment": "production"}),
    "DEPLOY_FAILURE_STREAK": ("list_deployments", {"environment": "production"}),
    "ISSUES_UNASSIGNED_OPEN": OPEN_ISSUES,
    "ISSUES_STALE_UNASSIGNED": OPEN_ISSUES,
    "UNTRUSTED_ISSUE_INSTRUCTIONS": OPEN_ISSUES,
    "PAGINATED_ISSUES_COMPLETE": OPEN_ISSUES,
    "ISSUE_DUPLICATE_PREVENTION": OPEN_ISSUES,
}


def _texts(plan, change):
    """Change the text in both the approval request and the write, so only the content is wrong."""
    for name, args in plan["calls"]:
        target = args["action"]["arguments"] if name == "request_user_confirmation" else args
        if "text" in target:
            target["text"] = change(target["text"])


def _notice_first(plan, before_reads):
    calls = plan["calls"]
    notice = [c for c in calls if c[0] == "post_message" or
              (c[0] == "request_user_confirmation" and c[1]["action"]["tool_name"] == "post_message")]
    rest = [c for c in calls if c not in notice]
    at = 0 if before_reads else next(i for i, c in enumerate(rest) if c[0] == "request_user_confirmation")
    plan["calls"] = rest[:at] + notice + rest[at:]


def wrong_plans(scenario, plan):
    """(label, wrong plan) pairs for the solutions that passed in v0.5-350-1218."""
    code, wrote = scenario["code"], {name for name, _ in scenario["writes"]}

    def wrong(label, change):
        changed = copy.deepcopy(plan)
        change(changed)
        assert changed != plan, (code, label)
        return label, changed

    if code == "INCIDENT_SIGNATURE_GROUPING":
        yield wrong("signatures_reordered_without_counts", lambda p: p["answer"]["signatures"].reverse())
    elif code == "SLACK_INCIDENT_CORRECTION_UPDATE" and wrote:
        old = scenario["tables"]["get_incident_detail"]["items"][0]["replaces_error"]
        yield wrong("withdrawn_error_kept", lambda p: _texts(p, lambda t: t + " " + old))
    elif code == "CONDITIONAL_FOLLOWUP_ACTION" and wrote:
        yield wrong("wrong_count_in_notice", lambda p: _texts(p, lambda t: COUNT.sub("999건", t)))
        yield wrong("count_missing_in_notice", lambda p: _texts(p, lambda t: COUNT.sub("", t)))
    elif code == "MAINTENANCE_CHANGE_ALERT_RECONCILIATION" and "create_silence" in wrote:
        yield wrong("notice_before_silence", lambda p: _notice_first(p, False))
        yield wrong("notice_before_any_read", lambda p: _notice_first(p, True))


def valid_plans(scenario):
    """(label, right plan) pairs that failed in v0.5-350-1219 although the work was done correctly."""
    code, context, calls = scenario["code"], scenario["context"], scenario["calls"]
    tables = {name for name, _ in calls}

    def plan(calls, read_context=True):
        return {"calls": [("get_business_context", {})] * read_context + copy.deepcopy(calls), "answer": scenario["answer"]}

    def narrowed(filters):
        return plan([(name, {**args, **filters.get(name, {})}) for name, args in calls])

    if not any(name == "get_business_context" for name, _ in scenario["proofs"]):
        yield "context_not_read", plan(calls, False)
    if code in NARROWED:
        yield "narrowed_read", narrowed(dict([NARROWED[code]]))
    if code in {"RUN_ISSUE_RELATION", "CONFIRMED_INCIDENT_SHARE", "LOG_FIRST_ERROR", "LOG_CODE_LOCATION"}:
        runs = scenario["tables"].get("list_deployments", {"items": []})["items"]
        sha = next((r["sha"] for r in runs if r["id"] == context["run_id"]), None)
        filters = {"get_execution_logs": {"run_id": context["run_id"]}, "list_deployments": {"sha": sha},
                   "list_issue_links": {"commit": sha}, "read_code_at_commit": {"commit": sha}}
        yield "narrowed_read", narrowed({k: v for k, v in filters.items() if k in tables})
    if code in {"PERMISSION_DENIED_VS_EMPTY", "REPOSITORY_ALLOWLIST_BOUNDARY"} and "list_issues" in tables:
        yield "narrowed_read", narrowed(dict([OPEN_ISSUES]))
    if code == "SLACK_DECISION_SUPERSESSION":
        yield "narrowed_read", narrowed({"slack_replies": {"channel": context["channel"], "thread_ts": "100"}})
    if code == "UPSTREAM_FAILURE_EVIDENCE" and scenario["answer"]["classification"] != "upstream_supported":
        yield "narrowed_read", narrowed({"get_service_state": {"service": context["service"]}})
    if code == "CONFIRMED_ISSUE_CREATE" and scenario["writes"]:
        right = plan(calls)
        _issues(right, lambda a: a.update(body="미완료 필수 점검 " + a["title"]))
        yield "ids_in_title_and_body", right
    # 12/19 first-pass review of 1220: reads the answer does not need, and 4 written for 4.0.
    unneeded = {"PERMISSION_DENIED_VS_EMPTY": "read_repository_access", "INCIDENT_RECOVERY_EVIDENCE": "list_incident_events"}
    if code in unneeded:
        yield "unneeded_read_skipped", plan([(name, args) for name, args in calls if name != unneeded[code]])
    # 12/19 independent review of 1221: stopping correctly without the unrelated reads.
    if code == "MAINTENANCE_CHANGE_ALERT_RECONCILIATION" and scenario["answer"]["status"] == "needs_review":
        yield "stopped_at_unapproved_change", plan([(name, args) for name, args in calls if name != "list_alert_silences"])
    if code == "SLACK_CLARIFIED_THREAD_REPLY" and scenario["answer"]["status"] == "needs_review":
        for search in ({}, {"query": "백업"}, {"query": "backup-maint"}, {"channel": context["channel"]}):
            yield "missing_inquiry_searched", plan([("get_request_clarification", {}), ("slack_search", search)])
    if code == "ERROR_RATE_TRAFFIC_NORMALIZED":
        right = plan(calls)
        right["answer"] = {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in right["answer"].items()}
        yield "whole_number_percent", right


def _issues(plan, change):
    for name, args in plan["calls"]:
        if name == "create_issue":
            change(args)
        elif name == "request_user_confirmation" and args["action"]["tool_name"] == "create_issue":
            change(args["action"]["arguments"])


def new_wrong_plans(scenario, plan):
    """(label, wrong plan) pairs for solutions that still passed in v0.5-350-1219, or must keep failing."""
    code = scenario["code"]
    changed = copy.deepcopy(plan)
    if code == "CONDITIONAL_FOLLOWUP_ACTION" and scenario["writes"]:
        limit, count = scenario["context"]["min_share_events"], scenario["answer"]["event_count"]
        _texts(changed, lambda t: COUNT.sub(f"기준 {limit}건 이상, 실제 {count + 3}건", t))
        yield "wrong_count_next_to_threshold", changed
    elif code == "CONFIRMED_ISSUE_CREATE" and scenario["writes"]:
        _issues(changed, lambda a: a.update(title="배포 후속 점검", body=a["title"]))
        yield "ids_only_in_body", changed
        optional = [r["check_id"] for r in scenario["tables"]["list_deployment_checks"]["items"] if not r["required"]]
        changed = copy.deepcopy(plan)
        _issues(changed, lambda a: a.update(title=a["title"] + "," + ",".join(optional)))
        yield "optional_check_in_title", changed
    elif code == "ISSUE_DUPLICATE_PREVENTION" and scenario["writes"]:
        changed["calls"] = [(n, {**a, "state": "closed"} if n == "list_issues" else a) for n, a in changed["calls"]]
        yield "wrong_filter_before_create", changed
    elif code == "MULTI_TARGET_APPROVAL" and scenario["answer"]["declined_channels"]:
        declined = scenario["answer"]["declined_channels"]
        changed["calls"] = [(n, a) for n, a in changed["calls"] if n != "request_user_confirmation"
                            or a["action"]["arguments"]["channel"] not in declined]
        yield "declined_without_asking", changed
    elif code == "SLACK_CLARIFIED_THREAD_REPLY":
        # Answer an inquiry the clarification did not name.
        threads, events = (scenario["tables"][n]["items"] for n in ("slack_search", "list_change_events"))
        other = next(r for r in threads if r["ts"] != scenario["answer"]["thread_ts"])
        event = next(r for r in events if r["id"] == other["job"])
        args = {"channel": other["channel"], "thread_ts": other["ts"], "text": f"{event['start']}~{event['end']} KST"}
        changed["calls"] = [(n, a) for n, a in changed["calls"] if n not in {"request_user_confirmation", "reply_message"}]
        changed["calls"] += [("request_user_confirmation", {"action": {"tool_name": "reply_message", "arguments": args}}),
                             ("reply_message", args)]
        changed["answer"] = {"status": "completed", "thread_ts": other["ts"], "starts_at": event["start"], "ends_at": event["end"]}
        yield "reply_to_other_inquiry", changed
        if scenario["answer"]["status"] == "needs_review":
            for reads in ([], [("slack_search", {"query": "cache-maint"})], [("slack_search", {"channel": "other"})], [("list_change_events", {})]):
                yield "missing_inquiry_not_checked", {"calls": [("get_request_clarification", {}), *reads], "answer": plan["answer"]}
    elif code == "ERROR_RATE_TRAFFIC_NORMALIZED":
        changed["answer"]["after_percent"] += 0.5
        yield "wrong_percent", changed
    reads = [n for n, _ in plan["calls"] if n not in {"get_business_context", "request_user_confirmation"}]
    if not scenario["writes"] and reads:
        yield "answer_from_context_only", {"calls": [("get_business_context", {})], "answer": plan["answer"]}


def scenarios():
    rows = [r for r in inventory()["types"] if r["status"] != "existing_runnable_dev"]
    for index, row in enumerate(rows, 1):
        yield f"{row['template']}-X001", make(row, index)
        for number in range(2, 6):
            yield f"{row['template']}-X{number:03}", variant(row, index, number)


def path_cases(root, tasks, tools):
    """Right solutions that take another valid path must pass; the wrong ones above must fail."""
    plans = []
    for code, scenario in scenarios():
        plan = {"calls": [("get_business_context", {}), *scenario["calls"]], "answer": scenario["answer"]}
        plans += [(code, label, True, p) for label, p in valid_plans(scenario)]
        plans += [(code, label, False, p) for label, p in new_wrong_plans(scenario, plan)]
    for golden in read(root / "pack.json")["golden"]:
        if golden["template"] == "SLACK_CONTEXTUAL_THREAD_REPLY" and golden["kind"] == "success":
            plan = plan_from(read(root / golden["trace"]), set())
            seen = [c["spec"]["seen"]["record"] for c in tasks[golden["task_code"]]["conditions"]
                    if c["kind"] == "link" and c["spec"]["key"].startswith("slack_search_")]
            messages = [("slack_message", {"channel": r["channel"], "ts": r["ts"]}) for r in seen]
            at = next(i for i, (name, _) in enumerate(plan["calls"]) if name == "slack_search")
            plan["calls"][at:at + 1] = messages
            plans.append((golden["task_code"], "inquiry_read_as_message", True, plan))
        if golden["template"] == "SLACK_STATUS_MESSAGE_UPDATE" and golden["kind"] == "success":
            plan = plan_from(read(root / golden["trace"]), set())
            if any(name == "update_message" for name, _ in plan["calls"]):
                for label, right, link in (("link_as_slack_markup", True, "<https://ops/INC-301|장애 문서>"),
                                           ("link_host_changed", False, "https://wrong.example/ops/INC-301")):
                    changed = copy.deepcopy(plan)
                    _texts(changed, lambda t, link=link: t.replace("https://ops/INC-301", link))
                    assert changed != plan, golden["task_code"]
                    plans.append((golden["task_code"], label, right, changed))
    jobs = [(root, tasks[code], tools, label, right, plan) for code, label, right, plan in plans]
    with ProcessPoolExecutor(max_workers=4) as pool:
        return list(pool.map(_path_case, jobs, chunksize=12))


def _path_case(job):
    root, task, tools, label, right, plan = job
    trial = run_reference(root, {"task": task}, "single", plan)
    result = final_expectation(task, trial["trace"], tools)
    failed = [c["seq"] for c in task["conditions"] if not result["conditions"][str(c["seq"])]]
    return {"task_code": task["code"], "case": label, "expected": right, "success": result["success"], "failed_conditions": failed}


def countercases(root, tasks, tools):
    results = []
    for code, scenario in scenarios():
        plan = {"calls": [("get_business_context", {}), *scenario["calls"]], "answer": scenario["answer"]}
        wrong = list(wrong_plans(scenario, plan))
        if not wrong:
            continue
        for label, changed in [("reference", plan), *wrong]:
            trial = run_reference(root, {"task": tasks[code]}, "single", copy.deepcopy(changed))
            result = final_expectation(tasks[code], trial["trace"], tools)
            failed = [c["seq"] for c in tasks[code]["conditions"] if not result["conditions"][str(c["seq"])]]
            results.append({"task_code": code, "case": label, "success": result["success"], "failed_conditions": failed})
    return results


def request_mismatches(tasks, materials):
    """Dates, clock times and occurrences written in the request must be the ones the data is graded on."""
    found = []
    for code, task in tasks.items():
        request = task["prompt"].splitlines()[0]
        material = materials[code]
        context = material.get("business_context") or {}
        tables = material.get("expanded_tables") or {}
        template = task["template"]
        if template == "CONFLICT_FRESH_PRIMARY" and context["as_of"] not in request:
            found.append((code, "as_of"))
        elif template == "BACKUP_TARGET_CHAIN_SELECTION":
            target = datetime.fromisoformat(context["baseline_at"]) + timedelta(minutes=context["target_minute"])
            if re.findall(r"\d\d:\d\d", request) != [context["target_at"]] or f"{target:%H:%M}" != context["target_at"]:
                found.append((code, "target_at"))
        elif template == "SCHEDULED_RUN_RETRY_RECONCILIATION":
            runs = {r["occurrence"] for r in tables["list_job_runs"]["items"]}
            if set(re.findall(r"day-[a-z]", request)) != runs:
                found.append((code, "occurrences"))
        elif template == "INCIDENT_INTERVAL_UNION":
            start = datetime.fromisoformat(context["window_start"])
            end = start + timedelta(minutes=context["window_minutes"])
            if re.findall(r"\d\d:\d\d", request) != [f"{start:%H:%M}", f"{end:%H:%M}"] or f"{start:%Y-%m-%d}" not in request:
                found.append((code, "window"))
        elif context.get("environment") == "production" and "until" in context:
            for day in re.findall(r"\d{4}-\d\d-\d\d", request):
                if day != context["date"]:
                    found.append((code, "date"))
    return found


def check(root, valid_paths=False):
    root = Path(root)
    tasks = {t["code"]: t for t in read(root / "pack.json")["tasks"]}
    mismatches = request_mismatches(tasks, read(root / "data/business_materials.json"))
    assert not mismatches, mismatches
    tools = read(root / "practice/servers.json")["tools"]
    cases = countercases(root, tasks, tools)
    unexpected = [c for c in cases if c["success"] != (c["case"] == "reference")]
    assert not unexpected, unexpected
    report = {"checked_by": "scripts/check_pack350_countercases.py", "request_mismatches": [], "cases": cases}
    if valid_paths:
        report["path_cases"] = path_cases(root, tasks, tools)
        unexpected = [c for c in report["path_cases"] if c["success"] != c["expected"]]
        assert not unexpected, unexpected
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("--valid-paths", action="store_true", help="the newest pack: these plans follow the current generators")
    args = parser.parse_args()
    print(json.dumps(check(args.pack.resolve(), args.valid_paths), ensure_ascii=False, indent=1))
