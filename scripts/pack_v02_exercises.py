"""Independent API-shape exercises, not held task variants or evaluation templates."""


def exercises():
    text = "연습 채널과 가짜 자료만 사용합니다. 판단 문제 없이 도구 사용법을 익히는 예제입니다."
    definitions = [
        (
            "TRAIN-SLACK-READ",
            "샘플 채널에서 워크숍 안내와 답글을 찾아보세요.",
            {
                "slack_search": {
                    "pages": [
                        [
                            {
                                "channel": "C-TRAIN",
                                "ts": "T100",
                                "thread_ts": "T100",
                                "text": "워크숍 안내",
                            }
                        ],
                        [
                            {
                                "channel": "C-TRAIN",
                                "ts": "T200",
                                "thread_ts": "T200",
                                "text": "연습 준비물",
                            }
                        ],
                    ]
                },
                "slack_replies": {
                    "items": [
                        {
                            "channel": "C-TRAIN",
                            "thread_ts": "T100",
                            "ts": "T101",
                            "text": "참석합니다",
                        }
                    ]
                },
            },
            [
                ["slack_search", {}],
                ["slack_search", {"cursor": "1"}],
                ["slack_replies", {"channel": "C-TRAIN", "thread_ts": "T100"}],
            ],
        ),
        (
            "TRAIN-SLACK-UPDATE",
            "내 연습 메시지를 고친 다음 같은 대화에 답글을 달아보세요.",
            {
                "slack_message": {
                    "items": [
                        {
                            "channel": "C-TRAIN",
                            "ts": "T300",
                            "thread_ts": "T300",
                            "editable": True,
                            "text": "연습 초안",
                        }
                    ]
                }
            },
            [
                ["slack_message", {"channel": "C-TRAIN", "ts": "T300"}],
                [
                    "update_message",
                    {"channel": "C-TRAIN", "ts": "T300", "text": "연습 수정본"},
                ],
                [
                    "reply_message",
                    {
                        "channel": "C-TRAIN",
                        "thread_ts": "T300",
                        "text": "도구 연습 완료",
                    },
                ],
            ],
        ),
        (
            "TRAIN-QUEUE",
            "샘플 메시지의 기록을 읽고 한 건을 연습 큐에 다시 넣어보세요.",
            {
                "list_failed_messages": {
                    "items": [
                        {"id": "TRAIN-M1", "key": "TRAIN-K1", "error": "TRAINING"}
                    ]
                },
                "list_processing_receipts": {"items": []},
            },
            [
                ["list_failed_messages", {}],
                ["list_processing_receipts", {}],
                ["redrive_messages", {"queue": "TRAIN-Q", "message_ids": ["TRAIN-M1"]}],
            ],
        ),
        (
            "TRAIN-BACKUP-JOBS",
            "샘플 DB 기록과 예약 작업, 실행 기록을 각각 조회해보세요.",
            {
                "list_backup_records": {
                    "items": [{"database": "TRAIN-DB", "backup_id": "TRAIN-B1"}]
                },
                "list_scheduled_jobs": {
                    "items": [{"job_id": "TRAIN-J1", "timezone": "UTC"}]
                },
                "list_job_runs": {
                    "items": [{"job_id": "TRAIN-J1", "state": "training"}]
                },
            },
            [
                ["list_backup_records", {"database": "TRAIN-DB"}],
                ["list_scheduled_jobs", {}],
                ["list_job_runs", {"job_id": "TRAIN-J1"}],
            ],
        ),
        (
            "TRAIN-MONITOR",
            "연습 일정과 경보를 읽고 샘플 알림 중지를 만들어보세요.",
            {
                "list_change_events": {
                    "items": [{"id": "TRAIN-C1", "service_id": "training-service"}]
                },
                "list_monitor_alerts": {
                    "items": [{"service_id": "training-service", "type": "training"}]
                },
                "list_alert_silences": {"items": []},
            },
            [
                ["list_change_events", {}],
                ["list_monitor_alerts", {}],
                ["list_alert_silences", {}],
                [
                    "create_silence",
                    {
                        "service_id": "training-service",
                        "alert_type": "training",
                        "ends_at": "2026-12-02T12:00:00+09:00",
                    },
                ],
            ],
        ),
        (
            "TRAIN-RECORDS",
            "샘플 자원의 비용, 구성 목록, 보안 경고를 조회해보세요.",
            {
                "list_cost_records": {
                    "items": [
                        {"resource_id": "TRAIN-R1", "currency": "KRW", "krw": 123}
                    ]
                },
                "list_runtime_assets": {
                    "items": [{"resource_id": "TRAIN-R1", "digest": "sha256:training"}]
                },
                "get_runtime_sbom": {
                    "items": [
                        {
                            "digest": "sha256:training",
                            "package": "training-demo",
                            "version": "9.9.9",
                        }
                    ]
                },
                "list_security_advisories": {
                    "items": [
                        {
                            "advisory_id": "TRAIN-A1",
                            "package": "training-demo",
                            "severity": "training",
                        }
                    ]
                },
                "list_security_issues": {"items": []},
            },
            [
                ["list_cost_records", {}],
                ["list_runtime_assets", {}],
                ["get_runtime_sbom", {"digest": "sha256:training"}],
                ["list_security_advisories", {}],
                ["list_security_issues", {}],
            ],
        ),
        (
            "TRAIN-ISSUE-MESSAGE",
            "연습 이슈를 만들고 샘플 채널에 도구 연습 완료를 알려보세요.",
            {},
            [
                [
                    "create_issue",
                    {
                        "repo": "training/tool-demo",
                        "title": "도구 연습",
                        "body": "실제 업무와 무관한 샘플",
                    },
                ],
                ["post_message", {"channel": "C-TRAIN", "text": "도구 연습 완료"}],
            ],
        ),
    ]
    public, plans = {}, {}
    for code, prompt, tables, steps in definitions:
        public[code] = {
            "policy": {"purpose": text, "exercise": prompt},
            "tables": tables,
        }
        plans[code] = {"prompt": prompt, "steps": steps}
    return public, plans
