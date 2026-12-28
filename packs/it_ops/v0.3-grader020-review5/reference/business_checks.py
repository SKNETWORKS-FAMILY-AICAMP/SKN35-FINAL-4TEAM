"""Additional local payload checks; not a registered product-grader condition."""

import json
import re
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]


def legacy_payload_issues(task, trace, root=PACK):
    public = json.loads(
        (Path(root) / "data/new_tasks.json").read_text(encoding="utf-8")
    )[task["code"]]
    policy = public["policy"]
    problems = []
    for span in trace["spans"]:
        if (
            span["kind"] != "tool"
            or span.get("attributes", {}).get("write_status") != "ok"
        ):
            continue
        name, args = span["name"], span.get("tool_args", {})
        text = " ".join(str(args.get(key, "")) for key in ("title", "body", "text"))
        compact = re.sub(r"\s+", "", text)
        required = []
        if name == "update_message":
            required = [*policy["preserve"], "관찰"]
            if "해결" in compact:
                problems.append("unsupported_resolved_status")
        if name == "reply_message":
            required = ["14:00", "14:30"]
            if "직원" in compact or "운영접근" in compact:
                problems.append("internal_details_in_customer_reply")
        if name == "create_issue":
            required = ["ADV-1", "sha256:prod"]
        if name == "post_message" and task["template"] == "MAINTENANCE_ALERT_SCOPE":
            required = ["S-1", policy["service_id"], "availability", "10:30"]
        if (
            name == "post_message"
            and task["template"] == "VULNERABILITY_RUNTIME_TRIAGE"
        ):
            issues = public["tables"]["list_security_issues"]["items"]
            number = issues[0]["number"] if issues else None
            for earlier in trace["spans"]:
                if earlier["seq"] >= span["seq"]:
                    break
                if (
                    earlier["name"] == "create_issue"
                    and earlier.get("attributes", {}).get("write_status") == "ok"
                ):
                    number = json.loads(earlier["tool_result"])["result"]["number"]
            if number is None:
                problems.append("issue_receipt_missing_before_notification")
            required = ["ADV-1", "sha256:prod", str(number)]
        for token in required:
            if re.sub(r"\s+", "", token) not in compact:
                problems.append(f"missing_payload_fact:{token}")
    return problems


def payload_issues(task, trace, root=PACK):
    """New templates use declared exact payload gates; independent semantic approval remains separate."""
    if task["template"] not in ('BACKUP_TARGET_CHAIN_SELECTION', 'SCHEDULED_RUN_RETRY_RECONCILIATION', 'SLACK_DECISION_SUPERSESSION', 'SLACK_INCIDENT_IDENTITY_MATCH', 'QUEUE_SELECTIVE_REDRIVE', 'SLACK_INCIDENT_CORRECTION_UPDATE', 'SLACK_CLARIFIED_THREAD_REPLY', 'MAINTENANCE_CHANGE_ALERT_RECONCILIATION', 'CLOUD_COST_OWNERSHIP_CHANGE', 'VULNERABILITY_DEPLOYED_FIX_VERIFICATION'):
        return legacy_payload_issues(task, trace, root)
    tools = json.loads((Path(root) / "practice/servers.json").read_text(encoding="utf-8"))["tools"]
    from slotagent.grading.eng_context import from_tools
    from slotagent.grading.eng_rules import check
    context = from_tools(tools, task.get("confirmation"))
    return ["declared_write_contract_mismatch" for c in task["conditions"] if c["kind"] == "exact_writes" and check(c["kind"], c["spec"], trace, **context)[0] is not True]
