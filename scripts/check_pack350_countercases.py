"""Wrong solutions that must fail, and requests that must agree with the business data (12/19 review findings).

Each counter case runs the real engine with FakeModel: no paid model calls, no DB.
    .venv/Scripts/python.exe scripts/check_pack350_countercases.py packs/it_ops/v0.5-350-1219
"""

import argparse
import copy
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend/src")]
from build_pack_next_types import run_reference
from pack70_scenarios import make
from pack70_variants import variant
from prepare_pack70_authoring import build as inventory
from revise_pack_v03 import final_expectation, read

COUNT = re.compile(r"\d+건")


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


def scenarios():
    rows = [r for r in inventory()["types"] if r["status"] != "existing_runnable_dev"]
    for index, row in enumerate(rows, 1):
        yield f"{row['template']}-X001", make(row, index)
        for number in range(2, 6):
            yield f"{row['template']}-X{number:03}", variant(row, index, number)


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


def check(root):
    root = Path(root)
    tasks = {t["code"]: t for t in read(root / "pack.json")["tasks"]}
    mismatches = request_mismatches(tasks, read(root / "data/business_materials.json"))
    assert not mismatches, mismatches
    cases = countercases(root, tasks, read(root / "practice/servers.json")["tools"])
    unexpected = [c for c in cases if c["success"] != (c["case"] == "reference")]
    assert not unexpected, unexpected
    return {"checked_by": "scripts/check_pack350_countercases.py", "request_mismatches": [], "cases": cases}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    print(json.dumps(check(parser.parse_args().pack.resolve()), ensure_ascii=False, indent=1))
