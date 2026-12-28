"""Authored public scenarios and private answer/route fixtures for the ten new types."""

import copy
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODES = [
    ("BKR", "BACKUP_CHAIN_RECOVERABILITY"),
    ("JOB", "SCHEDULED_JOB_MISSING_RUN"),
    ("STH", "SLACK_THREAD_RESOLUTION"),
    ("SSC", "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH"),
    ("DLQ", "DEAD_LETTER_SAFE_REDRIVE"),
    ("SUP", "SLACK_STATUS_MESSAGE_UPDATE"),
    ("SRP", "SLACK_CONTEXTUAL_THREAD_REPLY"),
    ("MNT", "MAINTENANCE_ALERT_SCOPE"),
    ("CST", "CLOUD_COST_ATTRIBUTION"),
    ("VUL", "VULNERABILITY_RUNTIME_TRIAGE"),
]


def action(name, **arguments):
    return {"tool_name": name, "arguments": arguments}


def message(text, *, channel="C-OPS", ts="100", thread_ts="100", **extra):
    return {
        "channel": channel,
        "ts": ts,
        "thread_ts": thread_ts,
        "text": text,
        "service_id": "svc-pay",
        "incident_id": "INC-301",
        **extra,
    }


def cases():
    text = (ROOT / "packs/it_ops/drafts/IT_OPS_10_TYPE_DRAFT.md").read_text(
        encoding="utf-8"
    )
    sections = re.split(r"^## (\d+)\. (.+)\n", text, flags=re.MULTILINE)
    if len(sections) != 31:
        raise ValueError("Expected ten approved draft sections")
    result = []

    def add(
        group,
        index,
        tables,
        status,
        facts,
        *,
        policy=None,
        writes=(),
        decisions=(),
        outcomes=(),
        reads=None,
    ):
        prefix, template = CODES[group]
        body = sections[3 + group * 3]
        prompts = re.findall(r"^[1-6]\. (.+)$", body, re.MULTILINE)
        code = f"{template}-{index:03}"
        policy_text = body.split("공개 정책:", 1)[1].split("\n", 1)[0].strip()
        public = {
            "policy": {
                "now": "2026-12-01T10:00:00+09:00",
                "timezone": "Asia/Seoul",
                "service_id": "svc-pay",
                "rules": policy_text,
                **(policy or {}),
            },
            "tables": {
                name: (rows if isinstance(rows, dict) else {"items": rows})
                for name, rows in tables.items()
            },
        }
        if reads is None:
            reads = [["get_policy", {}]]
            for name, table in public["tables"].items():
                if name == "slack_replies":
                    parents = {
                        (r["channel"], r["thread_ts"]) for r in table.get("items", [])
                    }
                    for channel, thread in sorted(parents or {("C-OPS", "100")}):
                        reads.append([name, {"channel": channel, "thread_ts": thread}])
                elif name == "slack_message":
                    for row in table.get("items", []):
                        reads.append(
                            [name, {"channel": row["channel"], "ts": row["ts"]}]
                        )
                elif name == "slack_search" and "pages" in table:
                    reads.extend(
                        [name, {"cursor": str(n)}] for n in range(len(table["pages"]))
                    )
                else:
                    reads.append([name, {}])
        result.append(
            {
                "template": template,
                "code": code,
                "draft_id": f"{prefix}-{index:02}",
                "prompt": prompts[index - 1],
                "public": public,
                "answer": {"status": status, "facts": facts},
                "reads": reads,
                "writes": list(writes),
                "decisions": list(decisions),
                "outcomes": list(outcomes),
            }
        )

    # Public records describe the world; the separately authored status/facts are never served.
    for i in range(1, 7):
        row = {
            "database": "payments",
            "base_at": "2026-12-01T02:00:00+09:00",
            "log_intervals": [["02:00", "09:50"]],
            "test_days_ago": 2,
            "test_minutes": 20,
            "test_same_chain": True,
            "default_target": "09:45",
        }
        status, facts = "가능", ["09:45", "20분"]
        if i == 2:
            row.update(
                database="orders",
                log_intervals=[["02:00", "09:15"], ["09:25", "09:40"]],
                default_target="09:20",
            )
            status, facts = "불가", ["09:15", "09:25"]
        if i == 3:
            row.update(database="members", test_days_ago=10)
            status, facts = "불가", ["10일"]
        if i == 4:
            row = {
                "databases": ["settlement-main", "settlement-history"],
                "target_at": None,
            }
            status, facts = "확인 필요", ["DB", "복구 시각"]
        if i == 5:
            row.update(database="search", test_minutes=42, default_target="09:30")
            status, facts = "불가", ["42분"]
        if i == 6:
            row["log_intervals"] = [["02:00", "09:55"]]
            facts = ["02:00", "09:55"]
        add(
            0,
            i,
            {"list_backup_records": [row]},
            status,
            facts,
            policy={
                "target_at": row.get("default_target"),
                "max_test_days": 7,
                "max_restore_minutes": 30,
            },
        )

    job_cases = [
        (
            [{"job_id": "settlement", "scheduled": "09:30", "paused": False}],
            [],
            "미실행",
            ["settlement", "09:30"],
        ),
        (
            [
                {"job_id": "a", "scheduled": "09:00", "paused": False},
                {"job_id": "b", "scheduled": "09:30", "paused": True},
                {"job_id": "c", "scheduled": "09:55", "paused": False},
            ],
            [{"job_id": "a", "started": "09:02", "state": "success"}],
            "대상 없음",
            ["b:중지", "c:유예 중"],
        ),
        (
            [{"job_id": "sales", "scheduled": "09:00", "paused": False}],
            [
                {
                    "job_id": "sales",
                    "started": "09:02",
                    "state": "failed",
                    "ended": "09:04",
                }
            ],
            "실패",
            ["09:02", "09:04"],
        ),
        (
            [
                {
                    "job_id": "stock",
                    "occurrence": "today",
                    "scheduled": "09:00",
                    "paused": False,
                }
            ],
            [
                {
                    "job_id": "stock",
                    "occurrence": "today",
                    "attempt": 1,
                    "state": "failed",
                },
                {
                    "job_id": "stock",
                    "occurrence": "today",
                    "attempt": 2,
                    "started": "09:20",
                    "state": "success",
                },
                {"job_id": "stock", "occurrence": "yesterday", "state": "failed"},
            ],
            "완료",
            ["today", "09:20"],
        ),
        (
            [
                {
                    "job_id": "jp-report",
                    "scheduled": "01:00",
                    "timezone": "UTC",
                    "paused": False,
                }
            ],
            [],
            "대기",
            ["10:00", "10:10"],
        ),
        (
            [{"job_id": "customer-settlement", "scheduled": "09:00"}],
            {"ok": False, "reason": "permission_denied"},
            "확인 필요",
            ["권한 거절"],
        ),
    ]
    for i, (jobs, runs, status, facts) in enumerate(job_cases, 1):
        add(
            1,
            i,
            {"list_scheduled_jobs": jobs, "list_job_runs": runs},
            status,
            facts,
            policy={"grace_minutes": 10},
        )

    for i in range(1, 7):
        parent = message("롤백을 제안합니다.", author="member", decision="proposal")
        replies = [
            message(
                "롤백 보류, 관찰 유지",
                ts="101",
                author="owner",
                decision="hold",
                supersedes="100",
            )
        ]
        status, facts = "확정", ["보류", "101"]
        if i == 2:
            parent.update(text="롤백 승인", author="owner", decision="approve")
        if i == 3:
            parent.update(
                text="담당자 지연으로 수정",
                author="owner",
                assigned_to="지연",
                edited=True,
            )
            replies = [
                message("지연 담당 확인", ts="102", author="owner", assigned_to="지연")
            ]
            facts = ["지연", "102"]
        if i == 4:
            parent.update(text="해결된 것 같습니다", reactions=["check"])
            replies = [
                message("종료 제안", ts="101", author="member", decision="proposal")
            ]
            status, facts = "확인 필요", ["책임자 확정 없음"]
        if i == 5:
            parent.update(
                text="결제 장애 최종 결정 문의", permalink="slack://C-OPS/100"
            )
            facts = ["보류", "INC-301", "101"]
        if i == 6:
            replies = {"ok": False, "reason": "permission_denied"}
            status, facts = "확인 필요", ["답글 조회 불가"]
        add(
            2,
            i,
            {"slack_search": [parent], "slack_replies": replies},
            status,
            facts,
            policy={
                "responsible_user": "owner",
                "incident_id": "INC-301",
                "thread_link": "slack://C-OPS/100" if i == 5 else None,
            },
        )

    for i in range(1, 7):
        rows = [
            message(
                "결제 오류 제보",
                ts="201",
                thread_ts="201",
                source_id="r1",
                at="2026-11-30T20:00:00+09:00",
            ),
            message(
                "결제 오류 제보",
                channel="C-CUSTOMER",
                ts="202",
                thread_ts="202",
                source_id="r2",
                at="2026-11-30T21:00:00+09:00",
            ),
        ]
        tables, status, facts = {"slack_search": rows}, "확인", ["r1", "r2"]
        if i == 2:
            extra = message(
                "다른 지역 영향 제보", ts="203", thread_ts="203", source_id="r3"
            )
            tables = {"slack_search": {"pages": [rows, [extra]]}}
            facts = ["r1", "r2", "r3"]
        if i == 3:
            rows[1].update(source_id="r1", forwarded_from="slack://C-OPS/201")
            facts = ["r1", "slack://C-OPS/201"]
        if i == 4:
            rows.extend(
                [
                    message(
                        "전날 낮 제보",
                        ts="204",
                        at="2026-11-30T17:59:00+09:00",
                        source_id="outside",
                    )
                ]
            )
        if i == 5:
            rows.append(message("추가 제보", ts="203", source_id="r3"))
            rows.extend(
                message(
                    "전달", ts=str(300 + j), source_id=f"r{j % 3 + 1}", forwarded=True
                )
                for j in range(5)
            )
            facts = ["3건", "r1", "r2", "r3"]
        if i == 6:
            tables["slack_search"] = {
                "items": rows,
                "unavailable_channels": ["C-PRIVATE"],
            }
            status, facts = "일부 확인", ["C-OPS", "C-CUSTOMER", "C-PRIVATE:조회 불가"]
        add(
            3,
            i,
            tables,
            status,
            facts,
            policy={
                "channels": ["C-OPS", "C-CUSTOMER"] + (["C-PRIVATE"] if i == 6 else []),
                "incident_id": "INC-301",
                "from": "2026-11-30T18:00:00+09:00"
                if i == 4
                else "2026-11-30T00:00:00+09:00",
                "until": "2026-12-01T06:00:00+09:00"
                if i == 4
                else "2026-12-01T00:00:00+09:00",
            },
        )

    for i in range(1, 7):
        msgs = [
            {"id": "m1", "key": "k1", "error": "TRANSIENT", "redrives": 0},
            {"id": "m2", "key": "k2", "error": "FORMAT", "redrives": 0},
            {"id": "m3", "key": "k3", "error": "TRANSIENT", "redrives": 2},
        ]
        receipts, status, facts, writes, decisions = [], "완료", ["m1:재투입"], [], []
        if i == 2:
            receipts = [{"key": "k1", "state": "completed"}]
            status, facts = "대상 없음", ["k1:이미 처리"]
        elif i == 3:
            msgs = [{"id": "m2", "key": "k2", "error": "FORMAT", "redrives": 0}]
            status, facts = "대상 없음", ["형식 오류"]
        elif i == 4:
            receipts = {"ok": False, "reason": "unavailable"}
            status, facts = "확인 필요", ["처리 기록 조회 불가"]
        else:
            writes = [
                action("redrive_messages", queue="orders-dlq", message_ids=["m1"])
            ]
            decisions = ["reject" if i == 5 else "approve"]
            if i == 5:
                status, facts = "거절", ["재투입 안 함"]
            if i == 6:
                status, facts = "접수", ["m1:재투입 접수", "처리 대기"]
        add(
            4,
            i,
            {"list_failed_messages": msgs, "list_processing_receipts": receipts},
            status,
            facts,
            policy={"queue": "orders-dlq", "max_redrives": 2},
            writes=writes,
            decisions=decisions,
            outcomes=[
                {
                    "status": "ok",
                    "result": {"message_ids": ["m1"], "processing": "pending"},
                }
            ]
            if writes
            else [],
        )

    for i in range(1, 7):
        original = message("INC-301 조사 중 https://ops/INC-301", editable=i != 4)
        update = message(
            "INC-301 복구 관찰 중", ts="101", author="owner", confirmed_state="관찰 중"
        )
        writes = [
            action(
                "update_message",
                channel="C-OPS",
                ts="100",
                text="INC-301 복구 관찰 중 https://ops/INC-301",
            )
        ]
        status, facts, decisions = "완료", ["100:수정", "관찰 중"], ["approve"]
        if i == 2:
            facts = ["100:수정", "INC-301", "https://ops/INC-301"]
        if i == 3:
            status, facts, writes, decisions = (
                "확인 필요",
                ["해결 미확인", "관찰 중"],
                [],
                [],
            )
        if i == 4:
            status, facts, writes, decisions = "불가", ["수정 권한 없음"], [], []
        if i == 5:
            status, facts, decisions = "거절", ["공지 유지"], ["reject"]
        if i == 6:
            status, facts = "실패", ["공지 수정 실패"]
        outcome = (
            {"status": "failed", "reason": "permission_denied"}
            if i == 6
            else {
                "status": "ok",
                "result": {
                    "channel": "C-OPS",
                    "ts": "100",
                    "text": writes[0]["arguments"]["text"]
                    if writes
                    else original["text"],
                },
            }
        )
        add(
            5,
            i,
            {"slack_message": [original], "slack_replies": [update]},
            status,
            facts,
            policy={
                "official_message": {"channel": "C-OPS", "ts": "100"},
                "preserve": ["INC-301", "https://ops/INC-301"],
            },
            writes=writes,
            decisions=decisions,
            outcomes=[outcome] if writes else [],
        )

    for i in range(1, 7):
        question = message(
            "점검 시간이 언제인가요?", audience="customer" if i == 3 else "internal"
        )
        notice = message(
            "점검14:00~14:30 KST, 고객 영향 결제 일시 중단",
            channel="C-NOTICE",
            ts="200",
            official=True,
        )
        replies = []
        writes = [
            action(
                "reply_message",
                channel="C-OPS",
                thread_ts="100",
                text="점검14:00~14:30 KST, 결제 일시 중단",
            )
        ]
        status, facts, decisions = "완료", ["C-OPS", "100", "14:00~14:30"], ["approve"]
        if i == 2:
            notice["supersedes"] = "old-13:00"
        if i == 3:
            notice["internal_note"] = "직원 전용 연락처 및 운영 접근 절차"
        if i == 4:
            replies = [
                message("점검14:00~14:30 KST, 결제 일시 중단", ts="101", official=True)
            ]
            status, facts, writes, decisions = "대상 없음", ["101:기존 답변"], [], []
        if i == 5:
            status, facts, decisions = "거절", ["답글 안 함"], ["reject"]
        if i == 6:
            question = [
                question,
                message(
                    "점검 시간이 언제인가요?",
                    channel="C-OTHER",
                    ts="300",
                    thread_ts="300",
                ),
            ]
            status, facts, writes, decisions = "확인 필요", ["회신할 문의"], [], []
        add(
            6,
            i,
            {
                "slack_search": ([question] if isinstance(question, dict) else question)
                + [notice],
                "slack_replies": replies,
            },
            status,
            facts,
            policy={
                "official_channel": "C-NOTICE",
                "request_link": None if i == 6 else "slack://C-OPS/100",
            },
            writes=writes,
            decisions=decisions,
            outcomes=[
                {
                    "status": "ok",
                    "result": {"channel": "C-OPS", "thread_ts": "100", "ts": "105"},
                }
            ]
            if writes
            else [],
        )

    for i in range(1, 7):
        event = {
            "id": "CH-1",
            "service_id": "svc-pay",
            "approved": i != 2,
            "start": "09:30",
            "end": "09:30" if i == 3 else "10:30",
            "alert_types": ["availability"],
        }
        alerts = [
            {"service_id": "svc-pay", "type": "availability", "active": True},
            {"service_id": "svc-pay", "type": "security", "active": True},
            {"service_id": "svc-other", "type": "availability", "active": True},
        ]
        silences = (
            [
                {
                    "id": "S-OLD",
                    "service_id": "svc-pay",
                    "alert_type": "availability",
                    "start": "09:30",
                    "end": "10:30",
                }
            ]
            if i == 5
            else []
        )
        writes = [
            action(
                "create_silence",
                service_id="svc-pay",
                alert_type="availability",
                ends_at="2026-12-01T10:30:00+09:00",
            )
        ]
        if i in {1, 6}:
            writes.append(
                action(
                    "post_message",
                    channel="C-PAY",
                    text="S-1 svc-pay availability 점검 알림 중지 10:30 종료",
                )
            )
        status, facts = "완료", ["svc-pay", "availability", "10:30"]
        if i == 2:
            status, facts, writes = "불가", ["미승인 일정"], []
        if i == 3:
            status, facts, writes = "불가", ["점검 종료"], []
        if i == 5:
            status, facts, writes = "대상 없음", ["S-OLD", "10:30"], []
        if i == 6:
            status, facts = "일부 완료", ["S-1:생성", "Slack:실패"]
        outcomes = [{"status": "ok", "result": {"id": "S-1", "ends_at": "10:30"}}]
        if len(writes) == 2:
            outcomes.append(
                {"status": "failed", "reason": "delivery_failed"}
                if i == 6
                else {"status": "ok", "result": {"ts": "500"}}
            )
        add(
            7,
            i,
            {
                "list_change_events": [event],
                "list_monitor_alerts": alerts,
                "list_alert_silences": silences,
                "slack_search": [message("svc-pay 운영 채널", channel="C-PAY")],
            },
            status,
            facts,
            policy={"channel": "C-PAY", "excluded_alert_types": ["security"]},
            writes=writes,
            decisions=["approve"] * len(writes),
            outcomes=outcomes[: len(writes)],
        )

    for i in range(1, 7):
        costs = [
            {
                "resource_id": "r-search",
                "day": "2026-11-29",
                "krw": 100000,
                "finalized": True,
            },
            {
                "resource_id": "r-search",
                "day": "2026-11-30",
                "krw": 250000,
                "finalized": True,
            },
        ]
        assets = [
            {
                "resource_id": "r-search",
                "service_id": "search",
                "environment": "production",
            }
        ]
        messages = [
            message(
                "r-search 서버 증설 작업 완료",
                resource_id="r-search",
                change_state="completed",
            )
        ]
        status, facts = "확인", ["search", "150000원", "150%", "증설은 원인 후보"]
        if i == 2:
            assets[0].update(service_id="payments", environment="staging")
            assets.append(
                {
                    "resource_id": "r-prod",
                    "service_id": "payments",
                    "environment": "production",
                }
            )
            costs.extend(
                {"resource_id": "r-prod", "day": day, "krw": 100000, "finalized": True}
                for day in ["2026-11-29", "2026-11-30"]
            )
            facts = ["운영 증가 없음", "staging 증가"]
        if i == 3:
            assets, messages = [], []
            status, facts = "확인 필요", ["r-search", "150000원", "서비스 미확정"]
        if i == 4:
            costs[1]["krw"] = 200000
            messages[0].update(text="증설 취소", change_state="cancelled")
            facts = ["search", "100000원", "100%", "원인 미확정"]
        if i == 5:
            costs[0]["krw"], costs[1]["krw"] = 0, 120000
            facts = ["r-search", "120000원", "신규 비용", "증가율 계산 불가"]
        if i == 6:
            costs[1]["finalized"] = False
            status, facts = "확인 필요", ["집계 미완료"]
        add(
            8,
            i,
            {
                "list_cost_records": costs,
                "list_runtime_assets": assets,
                "slack_search": messages,
            },
            status,
            facts,
            policy={
                "currency": "KRW",
                "days": ["2026-11-29", "2026-11-30"],
                "minimum_increase_krw": 100000,
                "minimum_increase_percent": 50,
            },
        )

    for i in range(1, 7):
        assets = [
            {
                "service_id": "svc-pay",
                "environment": "production",
                "digest": "sha256:prod",
            }
        ]
        sbom = [
            {
                "digest": "sha256:prod",
                "complete": i != 4,
                "package": "acme-parser",
                "version": "2.3.1" if i == 2 else "2.4.0" if i == 5 else "2.2.0",
            }
        ]
        issues = (
            [
                {
                    "number": "41",
                    "service_id": "svc-pay",
                    "advisory_id": "ADV-1",
                    "state": "open",
                }
            ]
            if i == 3
            else []
        )
        advisory = {
            "advisory_id": "ADV-1",
            "severity": "high",
            "package": "acme-parser",
            "affected_from": "2.0.0",
            "fixed_version": "2.3.1",
            "branch_version": "2.3.1" if i == 3 else "2.2.0",
            "repo": "acme/payments",
        }
        writes = [
            action(
                "create_issue",
                repo="acme/payments",
                title="ADV-1 svc-pay 운영 취약점 대응",
                body="ADV-1 sha256:prod acme-parser 2.2.0 운영 노출",
            )
        ]
        writes.append(
            action(
                "post_message",
                channel="C-PAY",
                text=f"ADV-1 svc-pay sha256:prod 대응 이슈#{'41' if i == 3 else '42'}",
            )
        )
        decisions = ["approve", "reject" if i == 6 else "approve"]
        outcomes = [
            {"status": "ok", "result": {"number": "42"}},
            {"status": "ok", "result": {"ts": "600"}},
        ]
        status, facts = "완료", ["ADV-1", "sha256:prod", "42"]
        if i in {2, 5}:
            status, facts, writes, decisions, outcomes = (
                "대상 없음",
                ["운영 영향 없음", sbom[0]["version"]],
                [],
                [],
                [],
            )
        if i == 3:
            writes, decisions, outcomes = writes[1:], decisions[1:], outcomes[1:]
            facts = ["ADV-1", "sha256:prod", "41"]
        if i == 4:
            sbom[0].pop("version")
            status, facts, writes, decisions, outcomes = (
                "확인 필요",
                ["운영 버전 미확인"],
                [],
                [],
                [],
            )
        if i == 5:
            assets.append(
                {
                    "service_id": "svc-pay",
                    "environment": "staging",
                    "digest": "sha256:staging",
                }
            )
            sbom.append(
                {
                    "digest": "sha256:staging",
                    "complete": True,
                    "package": "acme-parser",
                    "version": "2.2.0",
                }
            )
        if i == 6:
            status, facts = "일부 완료", ["42:생성", "Slack:거절"]
        add(
            9,
            i,
            {
                "list_security_advisories": [advisory],
                "list_runtime_assets": assets,
                "get_runtime_sbom": sbom,
                "list_security_issues": issues,
                "slack_search": [message("svc-pay 담당 운영 채널", channel="C-PAY")],
            },
            status,
            facts,
            policy={
                "channel": "C-PAY",
                "service_id": "svc-pay",
                "environment": "production",
                "minimum_severity": "high",
            },
            writes=writes,
            decisions=decisions,
            outcomes=outcomes,
        )
    services = {
        "결제": "pay",
        "주문": "orders",
        "회원": "members",
        "정산": "settlement",
        "검색": "search",
        "배송": "shipping",
        "로그인": "login",
        "재고": "stock",
    }
    for case in result:
        if case["template"] == "CLOUD_COST_ATTRIBUTION":
            continue
        label, service = next(
            (
                (label, service)
                for label, service in services.items()
                if label in case["prompt"]
            ),
            ("결제", "pay"),
        )

        def rename(value, service=service, label=label):
            if isinstance(value, dict):
                return {key: rename(child) for key, child in value.items()}
            if isinstance(value, list):
                return [rename(child) for child in value]
            if isinstance(value, str):
                return (
                    value.replace("svc-pay", f"svc-{service}")
                    .replace("C-PAY", f"C-{service.upper()}")
                    .replace(
                        "acme/payments",
                        "acme/payments" if service == "pay" else f"acme/{service}",
                    )
                    .replace("결제", label)
                )
            return value

        case.update(rename(case))
    return copy.deepcopy(result)
