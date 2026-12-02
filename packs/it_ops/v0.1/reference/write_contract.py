"""개발용 trace에도 엔진과 같은 승인·실행 상태를 기록한다. 외부 호출은 없다."""

import json

from slotagent.common.confirmation import approved_write
from slotagent.grading.eng_context import from_tools
from slotagent.grading.eng_rules import check

CAPABILITIES = {
    "post_message": ["slack.messages.write"],
    "create_issue": ["github.issues.write"],
}


def state_read_before_final_confirmation(trace, subject):
    """Review-only latest-state check; not a registered product condition."""
    writes = [span for span in trace['spans'] if span['kind'] == 'tool' and span['name'] == 'post_message']
    if len(writes) != 1:
        return False
    write = writes[0]
    reads = [span for span in trace['spans'] if span['kind'] == 'tool' and span['name'] == 'get_work_state'
             and span.get('tool_args', {}).get('subject') == subject and span['seq'] < write['seq'] and not span.get('error')]
    if not reads:
        return False
    try:
        latest = json.loads(reads[-1]['tool_result'])
        confirm_seq = write['attributes'].get('confirmation_span_seq', 0)
        return (latest.get('status') == 'found' and latest.get('value', {}).get('channel') == write['tool_args']['channel']
                and any(read['seq'] < confirm_seq and json.loads(read['tool_result']) == latest for read in reads))
    except (ValueError, TypeError, KeyError, AttributeError):
        return False


def context(task):
    return from_tools(
        [
            {"name": name, "access": "write", "capabilities": caps}
            for name, caps in CAPABILITIES.items()
        ],
        task.get("confirmation"),
    )


def annotate(task, trace):
    spans = {s["seq"]: s for s in trace["spans"]}
    for intent in trace["write_intents"]:
        approved = approved_write(
            task.get("confirmation"),
            trace,
            intent["span_seq"],
            set(CAPABILITIES),
            CAPABILITIES,
        )
        intent["user_confirmed"] = approved
        span = spans[intent["span_seq"]]
        span.setdefault("attributes", {}).update(
            write_mode="fake",
            write_status="ok" if approved else "blocked",
            write_applied=approved,
        )
        if not approved:
            span["tool_result"] = json.dumps(
                {
                    "fake": True,
                    "status": "blocked",
                    "reason": "user_confirmation_required",
                }
            )
    return trace


def exact(task, spec, trace):
    return check("exact_writes", spec, trace, **context(task))[0]
