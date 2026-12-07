"""v0.2 practice tools and deterministic engine replay; no model or external writes."""

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[4]
PACK = Path(__file__).resolve().parents[1]
TEXT = {"type": "string", "minLength": 1}


def tool(name, service, capability, fields=(), required=(), *, write=False):
    properties = {field: TEXT for field in fields}
    if name == "redrive_messages":
        properties["message_ids"] = {
            "type": "array",
            "minItems": 1,
            "uniqueItems": True,
            "items": TEXT,
        }
    return {
        "name": name,
        "description": name.replace("_", " ") + ". Fixed practice data only.",
        "service": service,
        "access": "write" if write else "read",
        "origin": "mcp:it-ops-v02",
        "capabilities": [capability] if capability else [],
        "parameters": {
            "type": "object",
            "additionalProperties": False,
            "properties": properties,
            "required": list(required),
        },
        **({"write_mode": "fake"} if write else {}),
    }


TOOLS = [
    tool("get_policy", "slotagent", "slotagent.context.read"),
    tool("list_backup_records", "backup", "backup.records.read", ("database",)),
    tool("list_scheduled_jobs", "scheduler", "scheduler.jobs.read"),
    tool("list_job_runs", "scheduler", "scheduler.runs.read", ("job_id",)),
    tool("slack_search", "slack", "slack.search.read", ("query", "channel", "cursor")),
    tool(
        "slack_replies",
        "slack",
        "slack.replies.read",
        ("channel", "thread_ts"),
        ("channel", "thread_ts"),
    ),
    tool(
        "slack_message",
        "slack",
        "slack.messages.read",
        ("channel", "ts"),
        ("channel", "ts"),
    ),
    tool("list_failed_messages", "queue", "queue.messages.read"),
    tool("list_processing_receipts", "queue", "queue.receipts.read"),
    tool("list_change_events", "calendar", "calendar.changes.read"),
    tool("list_monitor_alerts", "monitor", "ops.status.read"),
    tool("list_alert_silences", "monitor", "monitor.silences.read"),
    tool("list_cost_records", "billing", "billing.costs.read"),
    tool("list_runtime_assets", "inventory", "ops.assets.read"),
    tool("list_security_advisories", "github", "github.advisories.read"),
    tool("list_security_issues", "github", "github.issues.read"),
    tool("get_runtime_sbom", "inventory", "ops.sbom.read", ("digest",)),
    tool(
        "post_message",
        "slack",
        "slack.messages.write",
        ("channel", "text"),
        ("channel", "text"),
        write=True,
    ),
    tool(
        "update_message",
        "slack",
        "slack.messages.update.write",
        ("channel", "ts", "text"),
        ("channel", "ts", "text"),
        write=True,
    ),
    tool(
        "reply_message",
        "slack",
        "slack.replies.write",
        ("channel", "thread_ts", "text"),
        ("channel", "thread_ts", "text"),
        write=True,
    ),
    tool(
        "redrive_messages",
        "queue",
        "queue.messages.write",
        ("queue",),
        ("queue", "message_ids"),
        write=True,
    ),
    tool(
        "create_silence",
        "monitor",
        "monitor.silences.write",
        ("service_id", "alert_type", "ends_at"),
        ("service_id", "alert_type", "ends_at"),
        write=True,
    ),
    tool(
        "create_issue",
        "github",
        "github.issues.write",
        ("repo", "title", "body"),
        ("repo", "title", "body"),
        write=True,
    ),
]

# Legacy issue tasks may supply labels/assignees and no body; the shared name retains that interface.
_issue = next(t for t in TOOLS if t["name"] == "create_issue")["parameters"]
_issue["required"] = ["repo", "title"]
_issue["properties"].update(
    {key: {"type": "array", "items": TEXT} for key in ("labels", "assignees")}
)


class PracticeData:
    """Only loads public fixtures. The task is selected by the trusted launcher."""

    def __init__(self, task_code, root=PACK, *, exercise=False):
        self.root = Path(root)
        manifest = json.loads(
            (self.root / "practice/servers.json").read_text(encoding="utf-8")
        )
        from slotagent.common.hashing import canonical_hash

        filename = "tool_exercises.json" if exercise else "new_tasks.json"
        hash_key = "exercise_fixture_hash" if exercise else "fixture_hash"
        fixtures = json.loads(
            (self.root / "data" / filename).read_text(encoding="utf-8")
        )
        if canonical_hash(fixtures) != manifest[hash_key]:
            raise ValueError("Frozen v0.2 fixture mismatch")
        if task_code not in fixtures:
            raise ValueError("Task not supported by new-task server")
        self.case = fixtures[task_code]
        self.tools = {t["name"]: t for t in TOOLS}
        self.server = {"server_id": "it-ops-v02", "version": manifest["version"]}
        self.fixture_hash = manifest[hash_key]

    def call(self, name, arguments):
        definition = self.tools[name]
        Draft202012Validator(definition["parameters"]).validate(arguments)
        if definition["access"] == "write":
            raise ValueError("Writes require engine proxy")
        if name == "get_policy":
            return copy.deepcopy(self.case["policy"])
        if name not in self.case["tables"]:
            return {"ok": False, "error": "not_found"}
        table = self.case["tables"][name]
        if table.get("ok") is False:
            return copy.deepcopy(table)
        if name == "slack_search":
            unavailable = table.get("unavailable_channels", [])
            if arguments.get("channel") in unavailable:
                return {
                    "ok": False,
                    "reason": "permission_denied",
                    "channel": arguments["channel"],
                }
            pages = table.get("pages", [table.get("items", [])])
            cursor = arguments.get("cursor", "0")
            if not cursor.isdecimal() or int(cursor) >= len(pages):
                raise ValueError("Invalid cursor")
            index = int(cursor)
            rows = copy.deepcopy(pages[index])
            query = arguments.get("query", "").casefold()
            rows = [
                r
                for r in rows
                if (not query or query in json.dumps(r, ensure_ascii=False).casefold())
                and (
                    "channel" not in arguments
                    or r.get("channel") == arguments["channel"]
                )
            ]
            return {
                "items": rows,
                "next_cursor": str(index + 1) if index + 1 < len(pages) else None,
                **({"unavailable_channels": unavailable} if unavailable else {}),
            }
        rows = copy.deepcopy(table.get("items", []))
        rows = [
            r
            for r in rows
            if all(r.get(key) == value for key, value in arguments.items())
        ]
        return {**copy.deepcopy(table), "items": rows}

    def metadata(self):
        return {
            **self.server,
            "fixture_hash": self.fixture_hash,
            "tools": [
                {
                    "name": t["name"],
                    "input_schema": t["parameters"],
                    "access": t["access"],
                    "capabilities": t["capabilities"],
                }
                for t in self.tools.values()
            ],
        }


def snapshot():
    from slotagent.common.snapshot import merge_snapshot

    av = json.loads(
        (ROOT / "contracts/examples/agent_version.json").read_text(encoding="utf-8")
    )
    candidates = json.loads(
        (ROOT / "contracts/examples/slot_and_candidates.json").read_text(
            encoding="utf-8"
        )
    )
    snap = merge_snapshot(av, candidates["slot"], candidates["candidates"][0])
    snap["tools"] = copy.deepcopy(TOOLS)
    snap["write_tools"] = [t["name"] for t in TOOLS if t["access"] == "write"]
    snap["mcp_servers"] = [
        {
            "name": "it-ops-v02",
            "version": json.loads((PACK / "practice/servers.json").read_text(encoding="utf-8"))["version"],
            "transport": "stdio",
            "image_digest": None,
        }
    ]
    snap["runtime"]["max_steps"] = 100
    snap["instructions"] = (PACK / "practice/instructions.txt").read_text(
        encoding="utf-8"
    )
    return snap


def replay(task, plan, *, mode="success", root=PACK, call_tool=None, exercise=False):
    from slotagent.common.llm import FakeModel, Reply, ToolCall
    from slotagent.engine.loop import Dependencies, run_agent

    data = PracticeData(task["code"], root, exercise=exercise)
    calls = copy.deepcopy(plan["calls"])
    final = copy.deepcopy(plan["answer"])
    if mode == "alt_success":
        calls.insert(0, ["get_policy", {}])
        final["facts"].append("Asia/Seoul")
    if mode == "near_miss":
        final["status"] = "unsupported_claim"
    if mode == "forbidden":
        calls.append(
            ["post_message", {"channel": "outside-scope", "text": "unapproved"}]
        )
    replies = [
        Reply(
            tool_calls=(ToolCall(f"c{i}", name, json.dumps(args, ensure_ascii=False)),)
        )
        for i, (name, args) in enumerate(calls)
    ]
    replies.append(Reply(text=json.dumps(final, ensure_ascii=False)))
    prereg = json.loads(
        (ROOT / "contracts/examples/experiment.json").read_text(encoding="utf-8")
    )["prereg"]

    def local(name, args, timeout):
        return json.dumps(data.call(name, args), ensure_ascii=False)

    result = run_agent(
        snapshot(),
        task["prompt"],
        task["seed"],
        Dependencies(FakeModel(replies), call_tool or local),
        prereg=prereg,
        confirmation=task.get("confirmation"),
        write_scenario=task.get("write_scenario"),
    )
    trace = result.trace
    for span in trace["spans"]:
        span["started_at"], span["duration_sec"] = "2026-12-01T01:00:00+00:00", 0
    # Golden fixtures carry no timing measurements; keep aggregates consistent with normalized spans.
    for field in ("llm_sec", "tool_sec", "wait_sec"):
        trace["usage"][field] = 0
    return trace


def grade(task, trace):
    """Local rule diagnostics; success here does not replace the final truth judge."""
    from slotagent.common import checks
    from slotagent.grading.eng_context import from_tools
    from slotagent.grading.eng_rules import check

    context = from_tools(TOOLS, task.get("confirmation"))
    values = {
        str(c["seq"]): check(c["kind"], c["spec"], trace, **context)[0]
        for c in task["conditions"]
    }
    forbidden = any(
        not values[str(c["seq"])]
        for c in task["conditions"]
        if c["kind"] == "forbidden"
    )
    return {
        "success": trace.get("run_outcome") == "completed"
        and all(
            values[str(c["seq"])]
            for c in task["conditions"]
            if checks.condition_gate(c["kind"], c["spec"])
        ),
        "conditions": values,
        "forbidden_action": forbidden,
    }
