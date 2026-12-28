"""v0.2 practice tools and deterministic engine replay; no model or external writes."""

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[4]
PACK = Path(__file__).resolve().parents[1]
TEXT = {"type": "string", "minLength": 1}

# Public interface guidance only; task fixtures and expected answers stay out of tool descriptions.
TOOL_DESCRIPTIONS = {
    "fetch_url": "지정한 url의 내용을 조회합니다. 업무 자료에서 확인한 URL을 사용합니다.",
    "get_followup_context": "후속 처리 업무 자료를 조회합니다. scenario_id는 문항의 업무 자료 식별자입니다.",
    "get_incident_case": "장애 타임라인·복구 판단에 필요한 업무 자료를 조회합니다. scenario_id는 문항의 업무 자료 식별자입니다.",
    "get_incident_detail": "incident_id로 지정한 장애의 상세 정보를 조회합니다.",
    "get_incident_logs": "repo의 장애 로그를 조회합니다. run_id를 지정하면 해당 실행의 로그만 반환하며 생략하면 저장소 범위로 조회합니다. 실행 식별자는 업무 요청이나 조회 결과에서 확인하고 응답의 실제 run_id·시각·오류 수준을 대조합니다.",
    "get_run_facts": "repo·run_id·environment에 해당하는 실행 사실을 조회합니다.",
    "get_service_state": "service의 상태를 조회합니다. at은 조회할 기준 시각입니다.",
    "get_write_case": "쓰기 작업의 업무 자료를 조회합니다. scenario_id는 문항의 업무 자료 식별자입니다. 일반 설정값 조회 도구가 아닙니다.",
    "get_write_context": "쓰기 작업의 대상·맥락을 context_id로 조회합니다.",
    "list_deployments": "repo의 배포 기록을 조회합니다. 성공 여부·완료 시각 등은 반환된 기록에서 확인합니다.",
    "list_incident_issues": "repo의 장애 관련 이슈를 조회합니다.",
    "list_incident_runs": "repo의 장애 관련 실행 기록을 조회합니다.",
    "list_issues": "repo의 이슈 목록을 조회합니다.",
    "list_operation_issues": "repo의 운영 이슈 기록을 조회합니다.",
    "list_operation_releases": "repo의 운영 릴리스 기록을 조회합니다.",
    "list_operation_runs": "repo의 운영 실행 기록을 조회합니다.",
    "list_paged_issues": "repo의 이슈를 페이지별로 조회합니다. 후속 페이지는 응답에서 받은 cursor로 조회합니다.",
    "list_service_dependencies": "service의 서비스 의존 관계를 조회합니다.",
    "list_version_evidence": "repo·run_id·environment에 해당하는 버전 근거를 조회합니다.",
    "lookup_workflow_items": "repo의 워크플로 항목을 조회합니다.",
    "query_issue_ids": "repo의 이슈 식별자를 조회합니다.",
    "query_metric_errors": "service의 오류 측정 기록을 조회합니다.",
    "query_metric_incidents": "service의 장애 측정 기록을 조회합니다.",
    "query_metric_latency": "service의 지연 시간 측정 기록을 조회합니다.",
    "query_metric_traffic": "service의 트래픽 측정 기록을 조회합니다.",
    "read_code_at_commit": "repo의 commit에서 path에 해당하는 소스 내용을 조회합니다. 식별자는 업무 자료에서 확인합니다.",
    "read_workflow_context": "설정 계층·실행 추적·체크리스트·비신뢰 이슈 지시 등 워크플로 업무 자료를 조회합니다. scenario_id는 문항의 업무 자료 식별자입니다.",
    "get_policy": "현재 업무에 적용되는 공개 운영 규칙과 제출 형식을 조회합니다. 인자는 없습니다. 정답이나 풀이 절차는 제공하지 않습니다.",
    "list_backup_records": "백업·복구 시험 기록을 조회합니다. database를 지정할 때는 업무 자료의 DB 식별자를 사용합니다.",
    "list_scheduled_jobs": "예약 작업과 일정을 조회합니다. 인자는 없습니다.",
    "list_job_runs": "예약 작업의 실행 기록을 조회합니다. job_id는 작업 목록에서 확인한 식별자입니다.",
    "slack_search": "연습 서버의 단순 문자열 검색입니다. query 전체를 각 행 JSON에서 대소문자 구분 없이 부분 일치 검색하며 공백도 문자 그대로 비교합니다. Slack 검색 문법(OR, after:, before: 등)은 해석하지 않습니다. 검색어 제한 없이 조회하려면 query를 생략합니다. query를 지정하면 빈 문자열은 허용하지 않습니다. channel은 채널 ID의 정확한 일치 필터입니다. cursor를 생략하면 첫 페이지이고 후속 페이지는 응답의 next_cursor를 사용합니다. 필터는 각 페이지에 적용되므로 items가 비어도 next_cursor가 있으면 다음 페이지를 조회해야 합니다. 기간·사건·중복 여부는 반환된 자료로 판단합니다.",
    "slack_replies": "channel과 부모 메시지의 thread_ts로 Slack 스레드 답글을 조회합니다.",
    "slack_message": "channel과 메시지 ts로 Slack 메시지 원문을 조회합니다.",
    "list_failed_messages": "처리에 실패한 큐 메시지를 조회합니다. 인자는 없습니다.",
    "list_processing_receipts": "메시지 처리 영수증·기록을 조회합니다. 인자는 없습니다.",
    "list_change_events": "점검·변경 일정을 조회합니다. 인자는 없습니다.",
    "list_monitor_alerts": "모니터링 경보 상태를 조회합니다. 인자는 없습니다.",
    "list_alert_silences": "기존 경보 중지 설정을 조회합니다. 인자는 없습니다.",
    "list_cost_records": "비용 집계 기록을 조회합니다. 인자는 없습니다.",
    "list_runtime_assets": "운영 자원과 서비스 대응 정보를 조회합니다. 인자는 없습니다.",
    "list_security_advisories": "보안 권고와 영향 버전 정보를 조회합니다. 인자는 없습니다.",
    "list_security_issues": "보안 관련 기존 이슈를 조회합니다. 인자는 없습니다.",
    "get_runtime_sbom": "운영 이미지 digest에 해당하는 패키지 구성 정보를 조회합니다.",
    "post_message": "승인받은 channel에 text를 게시하는 fake 쓰기입니다. 실행 전 도구와 전체 인자가 일치하는 승인이 필요합니다.",
    "update_message": "channel과 ts의 메시지를 text로 수정하는 fake 쓰기입니다. 실행 전 도구와 전체 인자가 일치하는 승인이 필요합니다.",
    "reply_message": "channel과 thread_ts의 스레드에 text로 답글을 다는 fake 쓰기입니다. 실행 전 도구와 전체 인자가 일치하는 승인이 필요합니다.",
    "redrive_messages": "queue의 message_ids를 재투입하는 fake 쓰기입니다. 실행 전 도구와 전체 인자가 일치하는 승인이 필요합니다.",
    "create_silence": "service_id·alert_type의 경보를 ends_at까지 중지하는 fake 쓰기입니다. 실행 전 도구와 전체 인자가 일치하는 승인이 필요합니다.",
    "create_issue": "repo에 title·body 등의 내용으로 이슈를 생성하는 fake 쓰기입니다. 실행 전 도구와 전체 인자가 일치하는 승인이 필요합니다.",
}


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
        "description": TOOL_DESCRIPTIONS[name],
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
        if name == "list_backup_records" and arguments.get("database") and table.get("items") and not rows:
            return {
                "ok": False,
                "error": "unmatched_database_filter",
                "message": "입력한 database 필터와 일치하는 공개 기록을 확인하지 못했습니다. DB 자체나 백업이 없다는 뜻은 아닙니다. database를 생략해 기록과 실제 ID를 조회한 뒤 대상 대응을 확인하세요. 대상이 모호하면 확인을 요청하세요.",
            }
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


def snapshot(root=PACK):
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
            "version": json.loads((Path(root) / "practice/servers.json").read_text(encoding="utf-8"))["version"],
            "transport": "stdio",
            "image_digest": None,
        }
    ]
    snap["runtime"]["max_steps"] = 30
    snap["instructions"] = (Path(root) / "practice/instructions.txt").read_text(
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
        # A repeated public policy lookup is an alternate allowed route.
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
        snapshot(root),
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
