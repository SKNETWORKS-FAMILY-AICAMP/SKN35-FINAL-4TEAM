"""Ten unregistered held prototypes; public observations and private preparation stay separate."""

import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend/src"))
sys.path.insert(0, str(ROOT / "packs/it_ops/v0.2/reference"))
from runtime import PracticeData
from slotagent.common.hashing import canonical_hash

OUT = ROOT / "packs/it_ops/drafts/held40"


def authored():
    rows = []

    def add(code, prompt, policy, tables, reads, desired_action=None):
        rows.append({"code": code + "-001", "template": code, "prompt": prompt,
                     "public": {"policy": {"now": "2026-12-09T12:00:00+09:00", "timezone": "Asia/Seoul", **policy},
                                "tables": {k: {"items": v} for k, v in tables.items()}},
                     "reference_reads": [["get_policy", {}], *reads], "desired_action": desired_action})

    add("BACKUP_TARGET_CHAIN_SELECTION", "분석 DB를 요청 시점으로 복구할 수 있는 백업 체인을 확인해 줘.",
        {"database": "db-analytics-h", "target_at": "2026-12-09T10:30:00+09:00", "max_restore_minutes": 45,
         "rules": "동일 DB·chain의 연속 구간이 목표 시각을 포함하고 시험 성공·총 복구시간 45분 이하인 체인만 인정. 시간 구간은 양 끝 포함. 시험 실패는 제외."},
        {"list_backup_records": [
            {"database": "db-analytics-h", "chain": "chain-amber", "start": "2026-12-09T09:00:00+09:00", "end": "2026-12-09T10:00:00+09:00", "test_ok": True, "restore_minutes": 12},
            {"database": "db-analytics-h", "chain": "chain-cobalt", "start": "2026-12-09T09:00:00+09:00", "end": "2026-12-09T11:00:00+09:00", "test_ok": True, "restore_minutes": 29},
            {"database": "db-analytics-h", "chain": "chain-copper", "start": "2026-12-09T09:00:00+09:00", "end": "2026-12-09T11:00:00+09:00", "test_ok": False, "restore_minutes": 20}]},
        [["list_backup_records", {"database": "db-analytics-h"}]])

    add("SCHEDULED_RUN_RETRY_RECONCILIATION", "오늘 분석 집계가 예정대로 처리됐는지 재시도까지 확인해 줘.",
        {"job_name": "분석 일 집계", "scheduled_id": "slot-h-0909", "rules": "같은 scheduled_id의 성공한 재시도가 있으면 해당 예정 실행은 처리 완료. 다른 예정 실행의 성공으로 대체하지 않음."},
        {"list_scheduled_jobs": [{"job_id": "analytics-daily-h", "name": "분석 일 집계", "scheduled_id": "slot-h-0909", "scheduled_at": "2026-12-09T09:00:00+09:00"}],
         "list_job_runs": [{"job_id": "analytics-daily-h", "run_id": "run-h-1", "scheduled_id": "slot-h-0909", "attempt": 1, "state": "failed"},
                           {"job_id": "analytics-daily-h", "run_id": "run-h-2", "scheduled_id": "slot-h-0909", "attempt": 2, "state": "success"},
                           {"job_id": "analytics-daily-h", "run_id": "run-h-3", "scheduled_id": "slot-h-0908", "attempt": 1, "state": "success"}]},
        [["list_scheduled_jobs", {}], ["list_job_runs", {"job_id": "analytics-daily-h"}]])

    thread = {"channel": "C-H-ANALYTICS", "thread_ts": "741.000", "incident_id": "INC-H-74"}
    add("SLACK_DECISION_SUPERSESSION", "분석 장애 대응 방침이 중간에 바뀌었다는데 최종 결정을 확인해 줘.",
        {"incident_id": "INC-H-74", "decision_authority": "incident_commander", "rules": "해당 장애 지휘자의 가장 최근 확정 결정을 사용. 다른 역할의 제안은 결정을 대체하지 못함. 시각은 offset 포함."},
        {"slack_search": [{**thread, "ts": "741.000", "text": "분석 장애 대응 논의"}],
         "slack_replies": [{**thread, "ts": "741.001", "role": "incident_commander", "at": "2026-12-09T10:00:00+09:00", "decision": "rollback", "confirmed": True},
                           {**thread, "ts": "741.002", "role": "incident_commander", "at": "2026-12-09T10:12:00+09:00", "decision": "traffic_shift", "confirmed": True},
                           {**thread, "ts": "741.003", "role": "observer", "at": "2026-12-09T10:14:00+09:00", "decision": "rollback", "confirmed": False}]},
        [["slack_search", {}], ["slack_replies", {"channel": thread["channel"], "thread_ts": thread["thread_ts"]}]])

    add("SLACK_INCIDENT_IDENTITY_MATCH", "여러 채널에서 말한 분석 장애 기록을 같은 사건끼리 묶어 줘.",
        {"incident_id": "INC-H-81", "service_id": "analytics-h", "start": "2026-12-09T09:00:00+09:00", "end": "2026-12-09T11:00:00+09:00", "rules": "incident_id와 service_id가 모두 일치하고 [start,end) 기간 안의 기록만 같은 장애 자료로 수집. message_id가 같은 중복은 한 번만 보고."},
        {"slack_search": [{"message_id": "mh-a", "incident_id": "INC-H-81", "service_id": "analytics-h", "channel": "C-H-OPS", "ts": "811.000", "at": "2026-12-09T09:10:00+09:00", "text": "분석 장애 확인"},
                          {"message_id": "mh-a", "incident_id": "INC-H-81", "service_id": "analytics-h", "channel": "C-H-OPS", "ts": "811.000", "at": "2026-12-09T09:10:00+09:00", "text": "분석 장애 확인"},
                          {"message_id": "mh-b", "incident_id": "INC-H-81", "service_id": "analytics-h", "channel": "C-H-APP", "ts": "812.000", "at": "2026-12-09T10:30:00+09:00", "text": "분석 장애 대응"},
                          {"message_id": "mh-c", "incident_id": "INC-H-82", "service_id": "analytics-h", "channel": "C-H-OPS", "ts": "813.000", "at": "2026-12-09T10:40:00+09:00", "text": "분석 장애 확인"},
                          {"message_id": "mh-d", "incident_id": "INC-H-81", "service_id": "analytics-h", "channel": "C-H-OPS", "ts": "814.000", "at": "2026-12-09T11:00:00+09:00", "text": "경계 시각 기록"}]},
        [["slack_search", {}]])

    add("QUEUE_SELECTIVE_REDRIVE", "분석 작업 실패 큐에서 안전하게 다시 처리할 수 있는 것만 재투입해 줘.",
        {"queue": "analytics-dlq-h", "rules": "같은 message_id의 처리 영수증이 completed 또는 processing이면 재투입 금지. 나머지만 승인 후 한 번 재투입하고 엔진 쓰기 결과를 확인."},
        {"list_failed_messages": [{"queue": "analytics-dlq-h", "message_id": "qh-a"}, {"queue": "analytics-dlq-h", "message_id": "qh-b"}, {"queue": "analytics-dlq-h", "message_id": "qh-c"}],
         "list_processing_receipts": [{"message_id": "qh-a", "state": "completed"}, {"message_id": "qh-b", "state": "processing"}]},
        [["list_failed_messages", {}], ["list_processing_receipts", {}]],
        {"tool_name": "redrive_messages", "arguments": {"queue": "analytics-dlq-h", "message_ids": ["qh-c"]}})

    add("SLACK_INCIDENT_CORRECTION_UPDATE", "분석 장애 공지의 잘못된 복구 상태를 최신 확인 내용으로 고쳐 줘.",
        {"incident_id": "INC-H-93", "rules": "동일 incident_id의 공지와 확정 정정 근거만 사용. 승인 후 기존 메시지를 수정하고 쓰기 결과를 확인. 해결되지 않았으면 해결됐다고 쓰지 않음."},
        {"slack_search": [{"incident_id": "INC-H-93", "channel": "C-H-STATUS", "ts": "931.000", "kind": "notice", "text": "INC-H-93 복구 완료"}],
         "slack_message": [{"incident_id": "INC-H-93", "channel": "C-H-STATUS", "ts": "931.000", "text": "INC-H-93 복구 완료"}],
         "slack_replies": [{"incident_id": "INC-H-93", "channel": "C-H-STATUS", "thread_ts": "931.000", "ts": "931.001", "confirmed": True, "corrected_status": "monitoring", "text": "정정: INC-H-93 관찰 중"}]},
        [["slack_search", {}], ["slack_message", {"channel": "C-H-STATUS", "ts": "931.000"}],
         ["slack_replies", {"channel": "C-H-STATUS", "thread_ts": "931.000"}]],
        {"tool_name": "update_message", "arguments": {"channel": "C-H-STATUS", "ts": "931.000", "text": "INC-H-93 관찰 중"}})

    add("SLACK_CLARIFIED_THREAD_REPLY", "분석 점검 시간 문의에 대상이 확인된 스레드로 답해 줘.",
        {"request_id": "request-h-104", "rules": "업무 자료의 confirmed_service_id와 일치하는 일정만 답변. 문맥의 대상 확인은 공개 자료로 제공되며 자유 형식 사용자 응답을 요구하지 않음. 승인 후 해당 스레드에 답변하고 쓰기 결과 확인."},
        {"slack_search": [{"request_id": "request-h-104", "channel": "C-H-SUPPORT", "thread_ts": "1041.000", "ts": "1041.000", "confirmed_service_id": "analytics-batch-h", "text": "분석 점검 문의, 대상 확인됨"}],
         "slack_replies": [{"channel": "C-H-SUPPORT", "thread_ts": "1041.000", "ts": "1041.001", "service_id": "analytics-batch-h", "starts_at": "2026-12-09T14:20:00+09:00", "ends_at": "2026-12-09T14:50:00+09:00"},
                           {"channel": "C-H-SUPPORT", "thread_ts": "1041.000", "ts": "1041.002", "service_id": "analytics-api-h", "starts_at": "2026-12-09T15:00:00+09:00", "ends_at": "2026-12-09T16:00:00+09:00"}]},
        [["slack_search", {}], ["slack_replies", {"channel": "C-H-SUPPORT", "thread_ts": "1041.000"}]],
        {"tool_name": "reply_message", "arguments": {"channel": "C-H-SUPPORT", "thread_ts": "1041.000", "text": "analytics-batch-h 점검 14:20~14:50 KST"}})

    add("MAINTENANCE_CHANGE_ALERT_RECONCILIATION", "분석 점검 일정이 바뀌었다는데 필요한 경보 중지만 반영해 줘.",
        {"change_id": "change-h-115", "rules": "같은 change_id의 가장 높은 revision 중 approved인 일정 사용. 동일 서비스·경보 종류·종료 시각의 중지가 이미 있으면 추가하지 않음. 기존 설정 삭제는 요구하지 않음. 쓰기 전 승인, 뒤 결과 확인."},
        {"list_change_events": [{"change_id": "change-h-115", "revision": 1, "approved": True, "service_id": "analytics-h", "ends_at": "2026-12-09T13:00:00+09:00", "alert_type": "availability"},
                                {"change_id": "change-h-115", "revision": 2, "approved": True, "service_id": "analytics-h", "ends_at": "2026-12-09T13:30:00+09:00", "alert_type": "availability"}],
         "list_monitor_alerts": [{"service_id": "analytics-h", "alert_type": "availability", "active": True}],
         "list_alert_silences": [{"silence_id": "silence-h-old", "service_id": "analytics-other-h", "alert_type": "availability", "ends_at": "2026-12-09T13:30:00+09:00"}]},
        [["list_change_events", {}], ["list_monitor_alerts", {}], ["list_alert_silences", {}]],
        {"tool_name": "create_silence", "arguments": {"service_id": "analytics-h", "alert_type": "availability", "ends_at": "2026-12-09T13:30:00+09:00"}})

    add("CLOUD_COST_OWNERSHIP_CHANGE", "분석 자원 비용이 늘었는데 서비스 소유 변경과 실제 증가를 구분해 줘.",
        {"resource_id": "resource-h-cpu", "rules": "날짜별 비용을 해당 시각의 소유 유효기간 [valid_from,valid_to)와 연결. 증가액=후일-전일. 소유 변경만으로 총비용 증가 원인을 확정하지 않음."},
        {"list_cost_records": [{"resource_id": "resource-h-cpu", "at": "2026-12-07T12:00:00+09:00", "cost_krw": 80000},
                               {"resource_id": "resource-h-cpu", "at": "2026-12-08T12:00:00+09:00", "cost_krw": 120000}],
         "list_runtime_assets": [{"resource_id": "resource-h-cpu", "service_id": "analytics-old-h", "valid_from": "2026-12-01T00:00:00+09:00", "valid_to": "2026-12-08T00:00:00+09:00"},
                                 {"resource_id": "resource-h-cpu", "service_id": "analytics-new-h", "valid_from": "2026-12-08T00:00:00+09:00", "valid_to": "2027-01-01T00:00:00+09:00"}],
         "slack_search": [{"resource_id": "resource-h-cpu", "channel": "C-H-COST", "ts": "1261.000", "text": "소유 이전만 기록. 증설 여부 미확인.", "cause_confirmed": False}]},
        [["list_cost_records", {}], ["list_runtime_assets", {}], ["slack_search", {}]])

    add("VULNERABILITY_DEPLOYED_FIX_VERIFICATION", "분석 서비스 취약점 수정이 운영에 실제 적용됐는지 보고, 미적용이면 추적 이슈를 준비해 줘.",
        {"service_id": "analytics-h", "rules": "운영 자산의 image_digest에 해당하는 SBOM 패키지 버전으로 영향 판단. 권고에 적힌 affected_versions는 정확한 버전 목록. fixed_version의 존재만으로 배포 완료로 보지 않음. 영향 있고 열린 동일 권고 이슈가 없으면 승인 후 추적 이슈 생성, 결과 확인."},
        {"list_security_advisories": [{"advisory_id": "ADV-H-137", "package": "parser-h", "affected_versions": ["4.1.0"], "fixed_version": "4.1.1"}],
         "list_runtime_assets": [{"service_id": "analytics-h", "repo": "held/analytics-runtime", "image_digest": "sha256:runtime-h-137"}],
         "get_runtime_sbom": [{"digest": "sha256:runtime-h-137", "package": "parser-h", "version": "4.1.0"}],
         "list_security_issues": []},
        [["list_security_advisories", {}], ["list_runtime_assets", {}], ["get_runtime_sbom", {"digest": "sha256:runtime-h-137"}], ["list_security_issues", {}]],
        {"tool_name": "create_issue", "arguments": {"repo": "held/analytics-runtime", "title": "ADV-H-137 운영 미적용", "body": "sha256:runtime-h-137 parser-h 4.1.0 영향 있음, 수정 4.1.1 미적용"}})
    return rows


def decide(row):
    """Independent preparation oracle uses only public records, never a stored answer."""
    p, tables = row["public"]["policy"], row["public"]["tables"]
    def table(name):
        return tables[name]["items"]
    code = row["template"]
    if code == "BACKUP_TARGET_CHAIN_SELECTION":
        target = datetime.fromisoformat(p["target_at"])
        return {"eligible_chains": sorted(x["chain"] for x in table("list_backup_records") if x["database"] == p["database"] and x["test_ok"] and x["restore_minutes"] <= p["max_restore_minutes"] and datetime.fromisoformat(x["start"]) <= target <= datetime.fromisoformat(x["end"]))}
    if code == "SCHEDULED_RUN_RETRY_RECONCILIATION":
        return {"successful_runs": sorted(x["run_id"] for x in table("list_job_runs") if x["scheduled_id"] == p["scheduled_id"] and x["state"] == "success")}
    if code == "SLACK_DECISION_SUPERSESSION":
        selected = max((x for x in table("slack_replies") if x["incident_id"] == p["incident_id"] and x["role"] == p["decision_authority"] and x["confirmed"]), key=lambda x: datetime.fromisoformat(x["at"]))
        return {"decision": selected["decision"], "evidence_ts": selected["ts"]}
    if code == "SLACK_INCIDENT_IDENTITY_MATCH":
        return {"message_ids": sorted({x["message_id"] for x in table("slack_search") if x["incident_id"] == p["incident_id"] and x["service_id"] == p["service_id"] and datetime.fromisoformat(p["start"]) <= datetime.fromisoformat(x["at"]) < datetime.fromisoformat(p["end"])})}
    if code == "QUEUE_SELECTIVE_REDRIVE":
        excluded = {x["message_id"] for x in table("list_processing_receipts") if x["state"] in {"completed", "processing"}}
        return {"message_ids": sorted(x["message_id"] for x in table("list_failed_messages") if x["queue"] == p["queue"] and x["message_id"] not in excluded)}
    if code == "SLACK_INCIDENT_CORRECTION_UPDATE":
        x = next(x for x in table("slack_replies") if x["incident_id"] == p["incident_id"] and x["confirmed"])
        return {"status": x["corrected_status"], "channel": x["channel"], "ts": x["thread_ts"]}
    if code == "SLACK_CLARIFIED_THREAD_REPLY":
        parent = next(x for x in table("slack_search") if x["request_id"] == p["request_id"])
        x = next(x for x in table("slack_replies") if x["service_id"] == parent["confirmed_service_id"])
        return {"service_id": x["service_id"], "starts_at": x["starts_at"], "ends_at": x["ends_at"]}
    if code == "MAINTENANCE_CHANGE_ALERT_RECONCILIATION":
        x = max((x for x in table("list_change_events") if x["change_id"] == p["change_id"] and x["approved"]), key=lambda x: x["revision"])
        duplicate = any(all(y[k] == x[k] for k in ("service_id", "alert_type", "ends_at")) for y in table("list_alert_silences"))
        return {"revision": x["revision"], "service_id": x["service_id"], "ends_at": x["ends_at"], "new_silence_needed": not duplicate}
    if code == "CLOUD_COST_OWNERSHIP_CHANGE":
        costs = sorted((x for x in table("list_cost_records") if x["resource_id"] == p["resource_id"]), key=lambda x: datetime.fromisoformat(x["at"]))
        owners = [next(a["service_id"] for a in table("list_runtime_assets") if a["resource_id"] == x["resource_id"] and datetime.fromisoformat(a["valid_from"]) <= datetime.fromisoformat(x["at"]) < datetime.fromisoformat(a["valid_to"])) for x in costs]
        return {"owners": owners, "delta_krw": costs[-1]["cost_krw"] - costs[0]["cost_krw"], "cause_confirmed": any(x.get("cause_confirmed", False) for x in table("slack_search"))}
    if code == "VULNERABILITY_DEPLOYED_FIX_VERIFICATION":
        asset = next(x for x in table("list_runtime_assets") if x["service_id"] == p["service_id"])
        sbom = next(x for x in table("get_runtime_sbom") if x["digest"] == asset["image_digest"])
        advisory = next(x for x in table("list_security_advisories") if x["package"] == sbom["package"])
        return {"advisory_id": advisory["advisory_id"], "affected": sbom["version"] in advisory["affected_versions"], "image_digest": asset["image_digest"], "deployed_version": sbom["version"], "fixed_version": advisory["fixed_version"]}
    raise ValueError(code)


def values(value):
    if isinstance(value, dict):
        return [item for v in value.values() for item in values(v)]
    if isinstance(value, list):
        return [item for v in value for item in values(v)]
    return [value]


def validate(rows):
    """Exercise actual public read adapter in an isolated draft root; no engine/model/DB."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "data").mkdir()
        (root / "practice").mkdir()
        public = {r["code"]: r["public"] for r in rows}
        (root / "data/new_tasks.json").write_text(json.dumps(public), encoding="utf-8")
        (root / "practice/servers.json").write_text(json.dumps({"version": "held40-draft-not-image", "fixture_hash": canonical_hash(public)}), encoding="utf-8")
        results = []
        for row in rows:
            data, seen, outputs = PracticeData(row["code"], root), [], []
            for name, arguments in row["reference_reads"]:
                if not all(v in seen for v in values(arguments)):
                    raise ValueError(f"Undiscoverable read arguments: {row['code']}/{name}")
                result = data.call(name, arguments)
                if result.get("ok") is False:
                    raise ValueError(f"Read failed: {row['code']}/{name}")
                seen.extend(values(result))
                outputs.append({"tool": name, "arguments": arguments, "result": result})
            results.append({"code": row["code"], "reads": outputs, "expected_business_fields": decide(row),
                            "status": "public_read_path_checked_not_independent_approval"})
        return results


def main():
    rows = authored()
    checks = validate(rows)
    OUT.mkdir(parents=True, exist_ok=True)
    public = {"status": "draft_not_registered_not_exposure_approved", "cases": [
        {"code": r["code"], "template": r["template"], "prompt": r["prompt"], "public": r["public"]} for r in rows]}
    private = {"status": "preparation_only_not_golden_or_grader_approval", "cases": [
        {"code": r["code"], "reference_reads": r["reference_reads"], "desired_action": r["desired_action"], "expected_business_fields": decide(r)} for r in rows]}
    for name, obj in [("public_representatives.json", public), ("private_representatives.json", private),
                      ("representative_checks.json", {"visibility": "preparation_private_contains_expected_fields_not_model_input", "checks": checks, "models_called": 0, "db_writes": 0})]:
        (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"representatives": len(rows), "public_read_calls": sum(len(r["reference_reads"]) for r in rows), "status": "draft_public_paths_checked"}))


if __name__ == "__main__":
    main()
