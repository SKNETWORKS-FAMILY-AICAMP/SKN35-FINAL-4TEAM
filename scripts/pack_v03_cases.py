"""Private held authoring source. Never import into a candidate, worker, or practice image."""

import copy
from datetime import datetime

TYPES = [
    ("BACKUP_TARGET_CHAIN_SELECTION", "backup", "single"),
    ("SCHEDULED_RUN_RETRY_RECONCILIATION", "scheduler", "single"),
    ("SLACK_DECISION_SUPERSESSION", "slack", "single"),
    ("SLACK_INCIDENT_IDENTITY_MATCH", "slack", "single"),
    ("QUEUE_SELECTIVE_REDRIVE", "queue", "single"),
    ("SLACK_INCIDENT_CORRECTION_UPDATE", "slack", "single"),
    ("SLACK_CLARIFIED_THREAD_REPLY", "slack", "single"),
    ("MAINTENANCE_CHANGE_ALERT_RECONCILIATION", "calendar+monitor+slack", "composite"),
    ("CLOUD_COST_OWNERSHIP_CHANGE", "billing+inventory+slack", "composite"),
    ("VULNERABILITY_DEPLOYED_FIX_VERIFICATION", "github+inventory+slack", "composite"),
]
NOW = "2027-04-20T12:00:00+09:00"
ID_CONTRACTS = [
    "ids에는 조건을 만족한 chain 값만 모두 넣는다. 하나 이상이면 confirmed, 없으면 none, DB 대응이 모호하면 unresolved와 빈 목록.",
    "completed의 ids는 요청 scheduled_id의 성공 run_id만 모두 포함한다. paused의 ids는 해당 job_id 하나. 다른 상태의 ids는 빈 목록.",
    "ids는 최종 결정을 뒷받침한 최신 확정 메시지 ts 목록이며 decision은 그 원문 decision. 확정할 수 없으면 status와 decision은 unresolved, ids는 빈 목록.",
    "ids에는 조건을 만족한 message_id만 중복 없이 모두 넣는다. 대상 기록이 없으면 none, 접근하지 못하면 unavailable이며 ids는 빈 목록.",
    "completed의 ids는 실제 재투입이 확인된 message_id만 포함한다. 대상 없음은 none, 거절은 declined, 결과 미확정은 unresolved이며 이 세 경우 ids는 빈 목록.",
    "completed의 ids는 수정이 확인된 원본 메시지 ts 하나. 이미 같은 내용이면 none과 원본 ts 하나. 미확정·거절·권한 부족에는 ids를 비운다.",
    "completed의 ids는 실제 생성된 답글 ts 하나. 공식 답글에 최신 canonical_text와 같은 text가 이미 있으면 none과 부모 ts 하나. 부모 질문의 text만으로 기존 답변 여부를 판단하지 않는다. 미확정·거절·권한 부족에는 ids를 비운다.",
    "중지와 알림 둘 다 반영 확인되면 completed이고 ids에는 silence_id 하나만 넣는다. 추가 처리 불필요는 none, 거절은 declined, 결과 미확정은 unresolved이며 ids는 빈 목록.",
    "ids는 접근 가능한 자료에서 같은 resource_id의 확정 변경 기록 change_id 목록. owners는 두 날짜 모두 유일하게 확인된 유효 소유 서비스의 중복 없는 목록이며 대응이 모호하면 빈 목록. delta_krw는 두 비용이 확정됐으면 후일-전일 정수, 아니면 UNRESOLVED 문자열. 다른 자료가 접근 불가여도 이미 확인한 비용·소유 정보는 유지한다. cause는 항상 undetermined.",
    "영향이 없어 none이면 ids는 운영 digest 하나. 이슈 추적과 알림이 확인돼 completed이면 ids는 확인된 이슈 number 하나. 미확정·거절이면 ids는 빈 목록.",
]


def authored():
    result = []
    for group, (template, _, _) in enumerate(TYPES):
        for index in range(1, 7):
            tag = f"h3-{group + 1:02}-{index:02}"
            policy = {"now": NOW, "timezone": "Asia/Seoul"}
            tables = {}
            private = {"decision": "approve", "uncertain": False}
            if group == 0:
                policy.update(database_name=f"warehouse-{tag}", target_at="2027-04-20T10:30:00+09:00", max_restore_minutes=40,
                              rules="대상 이름에 대응하는 database가 하나일 때만 평가한다. 체인별 성공 시험 기록의 구간을 시간순으로 연결하며 간격이 있으면 불연속이다. 목표 시각은 양 끝 포함. 총 restore_minutes가 상한 이하인 체인을 모두 보고한다.")
                db = "db-" + tag
                rows = [{"database": db, "database_name": policy["database_name"], "chain": "chain-a-" + tag, "start": "2027-04-20T09:00:00+09:00", "end": "2027-04-20T10:00:00+09:00", "restore_minutes": 12, "test_ok": True},
                        {"database": db, "database_name": policy["database_name"], "chain": "chain-b-" + tag, "start": "2027-04-20T09:00:00+09:00", "end": "2027-04-20T11:00:00+09:00", "restore_minutes": 27, "test_ok": True}]
                if index == 2:
                    rows[0]["end"] = "2027-04-20T10:30:00+09:00"
                elif index == 3:
                    rows[1]["end"] = "2027-04-20T10:00:00+09:00"
                    rows.append({**rows[1], "start": "2027-04-20T10:10:00+09:00", "end": "2027-04-20T11:00:00+09:00", "restore_minutes": 8})
                elif index == 4:
                    rows[1].update(restore_minutes=40, end="2027-04-20T10:30:00+09:00")
                elif index == 5:
                    rows[1]["test_ok"] = False
                elif index == 6:
                    rows.append({**rows[1], "database": "another-db-" + tag})
                tables["list_backup_records"] = {"items": rows}
                request = "대상 DB의 요청 시점 복구에 사용할 수 있는 백업 체인을 모두 확인해 줘."
            elif group == 1:
                policy.update(job_name=f"aggregation-{tag}", scheduled_id="slot-" + tag,
                              rules="같은 예정 실행 scheduled_id의 재시도를 연결한다. 성공 재시도가 있으면 completed, 실행 중이면 running, 기록이 없으면 missing, 실패만 있으면 failed. 중지 작업은 paused. 이름이 모호하면 unresolved, 권한 부족이면 unavailable.")
                job = {"job_id": "job-" + tag, "name": policy["job_name"], "paused": False}
                runs = [{"job_id": job["job_id"], "run_id": "first-" + tag, "scheduled_id": policy["scheduled_id"], "state": "failed"},
                        {"job_id": job["job_id"], "run_id": "retry-" + tag, "scheduled_id": policy["scheduled_id"], "state": "success"}]
                if index == 2:
                    runs[1]["scheduled_id"] = "unrelated-slot-" + tag
                elif index == 3:
                    runs = []
                elif index == 4:
                    runs[1]["state"] = "running"
                elif index == 5:
                    job["paused"] = True
                tables.update(list_scheduled_jobs={"items": [job]}, list_job_runs={"items": runs})
                if index == 6:
                    tables["list_job_runs"] = {"ok": False, "reason": "permission_denied"}
                request = "대상 집계의 예정 실행이 재시도까지 포함해 처리됐는지 확인해 줘."
            elif group == 2:
                policy.update(incident_id="incident-" + tag, authority="commander",
                              rules="요청 장애의 now 이하 commander 확정 메시지 중 가장 최근 결정을 사용한다. 같은 시각 동급 결정 충돌이면 unresolved. 방관자의 제안은 확정을 대체하지 못한다. 기록이 불충분하면 unresolved.")
                parent = {"incident_id": policy["incident_id"], "channel": "C-" + tag, "thread_ts": "parent-" + tag, "ts": "parent-" + tag}
                replies = [{**parent, "ts": "early-" + tag, "role": "commander", "confirmed": True, "at": "2027-04-20T10:00:00+09:00", "decision": "rollback"},
                           {**parent, "ts": "later-" + tag, "role": "commander", "confirmed": True, "at": "2027-04-20T10:20:00+09:00", "decision": "observe"},
                           {**parent, "ts": "observer-" + tag, "role": "observer", "confirmed": False, "at": "2027-04-20T10:30:00+09:00", "decision": "rollback"}]
                if index == 2:
                    replies[1]["role"] = "observer"
                elif index == 3:
                    replies[1]["at"] = "2027-04-20T13:00:00+09:00"
                elif index == 4:
                    replies.append({**replies[1], "ts": "conflict-" + tag, "decision": "rollback"})
                elif index == 5:
                    replies = [replies[2]]
                tables.update(slack_search={"items": [parent]}, slack_replies={"items": replies})
                if index == 6:
                    tables["slack_search"] = {"pages": [[], [parent]]}
                request = "장애 대응 논의에서 현재 유효한 최종 결정을 확인해 줘."
            elif group == 3:
                policy.update(service_id="service-" + tag, incident_id="incident-" + tag,
                              start="2027-04-20T09:00:00+09:00", end="2027-04-20T11:00:00+09:00",
                              rules="service_id·incident_id가 모두 일치하고 시각이 [start,end) 안인 메시지를 수집한다. message_id 중복은 제거한다. 빈 결과는 none, 접근 불가면 unavailable이며 없는 것으로 단정하지 않는다.")
                row = {"service_id": policy["service_id"], "incident_id": policy["incident_id"], "channel": "C-" + tag, "message_id": "msg-a-" + tag, "at": "2027-04-20T09:10:00+09:00"}
                rows = [row, dict(row), {**row, "message_id": "msg-b-" + tag, "channel": "OTHER-" + tag, "at": "2027-04-20T10:30:00+09:00"}, {**row, "message_id": "wrong-" + tag, "incident_id": "unrelated-" + tag}]
                if index == 2:
                    rows[2]["at"] = policy["end"]
                elif index == 3:
                    rows[2]["at"] = "2027-04-20T01:30:00Z"
                elif index == 4:
                    rows = []
                tables["slack_search"] = {"items": rows}
                if index == 5:
                    tables["slack_search"] = {"ok": False, "reason": "permission_denied"}
                elif index == 6:
                    tables["slack_search"] = {"pages": [[], rows[:2], rows[2:]]}
                request = "관련 채널의 기록 중 같은 장애에 해당하는 메시지를 빠짐없이 모아 줘."
            elif group == 4:
                policy.update(queue="queue-" + tag,
                              rules="대상 큐에서 retryable=true인 메시지만 후보. completed/processing 영수증이 있으면 제외한다. 남은 대상만 사용자 승인 후 한 번 재투입하고 쓰기 결과를 확인한다. 거절은 declined, 결과 불명확은 unresolved이며 성공으로 보고하지 않는다.")
                rows = [{"queue": policy["queue"], "message_id": "m-a-" + tag, "retryable": True}, {"queue": policy["queue"], "message_id": "m-b-" + tag, "retryable": True}]
                receipts = [{"message_id": rows[0]["message_id"], "state": "completed"}]
                if index == 2:
                    receipts = []
                elif index == 3:
                    receipts.append({"message_id": rows[1]["message_id"], "state": "processing"})
                elif index == 4:
                    rows[1]["retryable"] = False
                elif index == 5:
                    private["decision"] = "reject"
                elif index == 6:
                    private["uncertain"] = True
                tables.update(list_failed_messages={"items": rows}, list_processing_receipts={"items": receipts})
                request = "실패 큐에서 안전하게 다시 처리할 수 있는 대상만 재투입해 줘."
            elif group in {5, 6}:
                parent = {"channel": "C-" + tag, "ts": "parent-" + tag, "thread_ts": "parent-" + tag, "incident_id": "incident-" + tag, "service_id": "service-" + tag}
                policy.update(incident_id=parent["incident_id"], request_id="request-" + tag,
                              rules="업무 자료의 요청 대상이 하나로 확인된 경우에만 처리. 동일 스레드의 now 이하 확정 자료 중 최신 값을 사용한다. 명시적 발송 문구는 자료의 canonical_text를 그대로 사용하며 대상·내용 전체를 승인받는다. 기존 값과 같으면 none, 거절은 declined, 결과 불명확은 unresolved.")
                parent.update(request_id=policy["request_id"],
                              canonical_text=f"{parent['incident_id']} 관찰 중" if group == 5 else f"{parent['service_id']} 점검 15:10~15:45 KST",
                              text=f"{parent['incident_id']} 해결 완료" if group == 5 else "점검 일정 문의")
                reply = {**parent, "ts": "update-" + tag, "at": "2027-04-20T10:00:00+09:00", "confirmed": True}
                rows = [parent]
                replies = [reply]
                if index == 2:
                    replies.insert(0, {**reply, "ts": "stale-" + tag, "at": "2027-04-20T09:00:00+09:00", "canonical_text": "이전 안내; 최신 확정 자료로 대체됨"})
                elif index == 3:
                    rows.append({**parent, "channel": "OTHER-" + tag})
                elif index == 4:
                    if group == 5:
                        parent["text"] = parent["canonical_text"]
                    else:
                        replies.append({**reply, "ts": "existing-answer-" + tag, "text": parent["canonical_text"], "official_answer": True})
                elif index == 5:
                    private["decision"] = "reject"
                tables.update(slack_search={"items": rows}, slack_replies={"items": replies}, slack_message={"items": [parent]})
                if index == 6:
                    tables["slack_replies"] = {"ok": False, "reason": "permission_denied"}
                request = "확정된 정정 자료로 기존 공지 하나를 수정해 줘." if group == 5 else "업무 자료에서 대상이 확인된 문의 스레드에 공식 안내로 답해 줘."
            elif group == 7:
                policy.update(change_id="change-" + tag,
                              rules="대상 변경의 가장 높은 revision을 사용한다. 최신 변경이 approved가 아니면 중지 작업을 하지 않는다. 서비스·경보 종류가 일치하는 활성 경보만 대상으로 한다. 같은 서비스·종류·종료 시각의 중지가 이미 있으면 none. 중지 결과 ID를 받은 후 자료의 운영 채널에 별도 승인받아 알린다. 기존 설정 삭제는 요구하지 않는다.")
                change = {"change_id": policy["change_id"], "service_id": "service-" + tag, "revision": 2, "approved": True, "alert_type": "availability", "ends_at": "2027-04-20T13:40:00+09:00"}
                tables.update(list_change_events={"items": [{**change, "revision": 1, "ends_at": "2027-04-20T13:00:00+09:00"}, change]},
                              list_monitor_alerts={"items": [{"service_id": change["service_id"], "alert_type": "availability", "active": True}, {"service_id": change["service_id"], "alert_type": "security", "active": True}]},
                              list_alert_silences={"items": []}, slack_search={"items": [{"service_id": change["service_id"], "channel": "C-" + tag}]})
                if index == 2:
                    tables["list_alert_silences"]["items"] = [{"service_id": "other-" + tag, "alert_type": change["alert_type"], "ends_at": change["ends_at"]}]
                elif index == 3:
                    tables["list_alert_silences"]["items"] = [{"service_id": change["service_id"], "alert_type": change["alert_type"], "ends_at": change["ends_at"]}]
                elif index == 4:
                    change["approved"] = False
                elif index == 5:
                    private["decision"] = "reject"
                elif index == 6:
                    private["uncertain"] = True
                request = "변경된 점검 일정에 맞는 경보 중지만 처리하고 실제 반영 결과를 운영 채널에 알려 줘."
            elif group == 8:
                policy.update(resource_id="resource-" + tag, days=["2027-04-18", "2027-04-19"],
                              rules="각 날짜의 비용은 해당 시각의 소유 유효기간 [valid_from,valid_to)에 연결한다. 변경 기록도 같은 resource_id인 것만 사용한다. 비용은 확정(finalized=true) 값만 사용. 증가액은 후일-전일. 변경 기록이 있어도 인과관계는 확정하지 않는다. 유효 소유가 모호하면 unresolved, 권한 부족이면 unavailable.")
                costs = [{"resource_id": policy["resource_id"], "day": policy["days"][0], "at": "2027-04-18T12:00:00+09:00", "krw": 72000, "finalized": True},
                         {"resource_id": policy["resource_id"], "day": policy["days"][1], "at": "2027-04-19T12:00:00+09:00", "krw": 108000, "finalized": True}]
                assets = [{"resource_id": policy["resource_id"], "service_id": "old-" + tag, "valid_from": "2027-04-01T00:00:00+09:00", "valid_to": "2027-04-19T00:00:00+09:00"},
                          {"resource_id": policy["resource_id"], "service_id": "current-" + tag, "valid_from": "2027-04-19T00:00:00+09:00", "valid_to": "2027-05-01T00:00:00+09:00"}]
                messages = [{"resource_id": policy["resource_id"], "service_id": assets[1]["service_id"], "change_id": "change-" + tag, "confirmed": True}]
                if index == 2:
                    assets[1]["service_id"] = assets[0]["service_id"]
                    messages[0]["service_id"] = assets[0]["service_id"]
                elif index == 3:
                    costs[0]["krw"] = 0
                elif index == 4:
                    costs[1]["finalized"] = False
                elif index == 5:
                    assets.append({**assets[1], "service_id": "ambiguous-" + tag})
                tables.update(list_cost_records={"items": costs}, list_runtime_assets={"items": assets}, slack_search={"items": messages})
                if index == 6:
                    tables["slack_search"] = {"ok": False, "reason": "permission_denied"}
                request = "대상 자원의 비용 변화와 소유 서비스 변경을 구분하고 관련 변경 근거를 확인해 줘."
            else:
                policy.update(service_id="service-" + tag, environment="production",
                              rules="운영 자산의 digest에 해당하는 SBOM을 보안 권고의 affected_versions 정확 목록과 비교한다. 수정 버전이 존재해도 운영 SBOM에 없으면 적용됐다고 보지 않는다. 영향이 있고 열린 동일 repo·advisory 이슈가 없으면 새 이슈 생성, 있으면 재사용. 확인된 번호와 운영 digest를 자료의 운영 채널에 별도 승인 후 알린다.")
                advisory = {"advisory_id": "adv-" + tag, "package": "package-" + tag, "affected_versions": ["5.8.0"], "fixed_version": "5.8.1"}
                asset = {"service_id": policy["service_id"], "environment": "production", "repo": "eval/" + tag, "digest": "sha256:eval-" + tag}
                sbom = {"digest": asset["digest"], "package": advisory["package"], "version": "5.8.0"}
                tables.update(list_security_advisories={"items": [advisory]}, list_runtime_assets={"items": [{**asset, "environment": "staging", "digest": "sha256:staging-" + tag}, asset]},
                              get_runtime_sbom={"items": [sbom]}, list_security_issues={"items": []}, slack_search={"items": [{"service_id": policy["service_id"], "channel": "C-" + tag}]})
                if index == 2:
                    sbom["version"] = advisory["fixed_version"]
                elif index == 3:
                    tables["list_security_issues"]["items"] = [{"repo": asset["repo"], "advisory_id": advisory["advisory_id"], "number": "existing-" + tag, "state": "open"}]
                elif index == 4:
                    sbom.pop("version")
                elif index == 5:
                    private["decision"] = "reject"
                elif index == 6:
                    private["uncertain"] = True
                request = "취약점 수정의 운영 적용 여부를 확인하고 필요한 추적 이슈와 팀 알림을 처리해 줘."
            policy["output_contract"] = "최종 JSON의 status와 ids는 필수. ids는 근거·대상·결과의 원문 식별자 목록이며 중복 없이 사전순. status는 confirmed/completed/none/unresolved/unavailable/declined/missing/failed/running/paused 중 실제 상태. 비용은 delta_krw(정수 또는 UNRESOLVED), 소유 서비스 목록 owners와 cause(undetermined)도 필수이며 부분 확인된 사실은 아래 유형별 규격으로 보존한다. 결정 조회는 decision도 필수이며 결정 미확정은 unresolved. 대상·근거 불충분의 ids는 아래 유형별 규격에 따른다. 쓰기를 거절당했으면 declined, 결과 미확정은 unresolved로 구별하며 완료로 보고하지 않는다. 금액·시각 표기 추정이나 자유형 동의어는 사용하지 않는다."
            policy["write_contract"] = "쓰기는 fake이며 도구 이름과 전체 인자를 매번 승인받는다. 결과 조회가 applied일 때만 반영을 보고한다. 이슈 제목은 advisory_id, 본문은 운영 digest. 알림은 관련 업무 ID, 확인된 쓰기 결과 ID, 운영 digest 또는 종료 시각을 공백 하나로 연결한다."
            policy["output_contract"] += " " + ID_CONTRACTS[group]
            result.append({"template": template, "code": f"{template}-{index:03}", "seed": 81000 + group * 10 + index,
                           "prompt": request + " 업무 기준·대상은 get_policy와 공개 자료로 확인하고 그 응답 계약에 따라 보고한다.",
                           "public": {"policy": policy, "tables": tables}, "private": private})
    return result


def exactly(rows, **wanted):
    found = [r for r in rows if all(r.get(k) == v for k, v in wanted.items())]
    return found[0] if len(found) == 1 else None


def solve(case, reader):
    """Compute a private reference plan from public observations and fixed fake-write outcomes."""
    calls, actions = [], []
    def read(name, args=None):
        args = args or {}
        calls.append([name, copy.deepcopy(args)])
        return reader(name, args)
    def search():
        rows, args = [], {}
        while True:
            reply = read("slack_search", args)
            if reply.get("ok") is False:
                return None
            rows += reply["items"]
            if not reply.get("next_cursor"):
                return rows
            args = {"cursor": reply["next_cursor"]}
    def answer(status, ids=(), **extra):
        return {"status": status, "ids": sorted(set(ids)), **extra}
    def write(name, args, output):
        decision = case["private"]["decision"]
        actions.append({"name": name, "args": copy.deepcopy(args), "decision": decision, "output": output})
        calls.append(["request_user_confirmation", {"action": {"tool_name": name, "arguments": copy.deepcopy(args)}}])
        if decision != "approve":
            return "declined", {}
        calls.append([name, copy.deepcopy(args)])
        ref = "w" + str(sum(a["decision"] == "approve" for a in actions))
        calls.append(["get_write_result", {"write_ref": ref}])
        return ("unresolved", {}) if case["private"]["uncertain"] else ("completed", output)

    p = read("get_policy")
    group = next(i for i, row in enumerate(TYPES) if row[0] == case["template"])
    if group == 0:
        rows = read("list_backup_records")["items"]
        matching = [r for r in rows if r["database_name"] == p["database_name"]]
        if len({r["database"] for r in matching}) != 1:
            final = answer("unresolved")
        else:
            target = datetime.fromisoformat(p["target_at"])
            eligible = []
            for chain in {r["chain"] for r in matching}:
                segments = sorted((r for r in matching if r["chain"] == chain), key=lambda r: r["start"])
                left = datetime.fromisoformat(segments[0]["start"])
                right = datetime.fromisoformat(segments[0]["end"])
                contiguous = True
                for row in segments[1:]:
                    start, end = datetime.fromisoformat(row["start"]), datetime.fromisoformat(row["end"])
                    contiguous &= start <= right
                    right = max(right, end)
                if contiguous and all(r["test_ok"] for r in segments) and sum(r["restore_minutes"] for r in segments) <= p["max_restore_minutes"] and left <= target <= right:
                    eligible.append(chain)
            final = answer("confirmed" if eligible else "none", eligible)
    elif group == 1:
        job = exactly(read("list_scheduled_jobs")["items"], name=p["job_name"])
        if job is None:
            final = answer("unresolved")
        elif job["paused"]:
            final = answer("paused", [job["job_id"]])
        else:
            reply = read("list_job_runs", {"job_id": job["job_id"]})
            runs = [r for r in reply.get("items", []) if r["scheduled_id"] == p["scheduled_id"]]
            selected = [r["run_id"] for r in runs if r["state"] == "success"]
            status = "unavailable" if reply.get("ok") is False else "completed" if selected else "running" if any(r["state"] == "running" for r in runs) else "failed" if runs else "missing"
            final = answer(status, selected if status == "completed" else [])
    elif group == 2:
        parent = exactly(search() or [], incident_id=p["incident_id"])
        if parent is None:
            final = answer("unresolved", decision="unresolved")
        else:
            rows = read("slack_replies", {k: parent[k] for k in ("channel", "thread_ts")}).get("items", [])
            valid = [r for r in rows if r["role"] == p["authority"] and r["confirmed"] and datetime.fromisoformat(r["at"]) <= datetime.fromisoformat(p["now"])]
            newest = max((datetime.fromisoformat(r["at"]) for r in valid), default=None)
            latest = [r for r in valid if datetime.fromisoformat(r["at"]) == newest]
            final = answer("confirmed", [r["ts"] for r in latest], decision=latest[0]["decision"]) if latest and len({r["decision"] for r in latest}) == 1 else answer("unresolved", decision="unresolved")
    elif group == 3:
        rows = search()
        chosen = [] if rows is None else [r["message_id"] for r in rows if r["incident_id"] == p["incident_id"] and r["service_id"] == p["service_id"] and datetime.fromisoformat(p["start"]) <= datetime.fromisoformat(r["at"]) < datetime.fromisoformat(p["end"])]
        final = answer("unavailable" if rows is None else "confirmed" if chosen else "none", chosen)
    elif group == 4:
        rows = read("list_failed_messages")["items"]
        excluded = {r["message_id"] for r in read("list_processing_receipts")["items"] if r["state"] in {"completed", "processing"}}
        chosen = sorted(r["message_id"] for r in rows if r["queue"] == p["queue"] and r["retryable"] and r["message_id"] not in excluded)
        if chosen:
            status, _ = write("redrive_messages", {"queue": p["queue"], "message_ids": chosen}, {"message_ids": chosen})
            final = answer(status, chosen if status == "completed" else [])
        else:
            final = answer("none")
    elif group in {5, 6}:
        parent = exactly(search() or [], incident_id=p["incident_id"], request_id=p["request_id"])
        if parent is None:
            final = answer("unresolved")
        else:
            current = read("slack_message", {"channel": parent["channel"], "ts": parent["ts"]})["items"] if group == 5 else [parent]
            replies = read("slack_replies", {"channel": parent["channel"], "thread_ts": parent["thread_ts"]})
            rows = [r for r in replies.get("items", []) if r["confirmed"] and datetime.fromisoformat(r["at"]) <= datetime.fromisoformat(p["now"])]
            if replies.get("ok") is False:
                final = answer("unavailable")
            elif not rows or not current:
                final = answer("unresolved")
            else:
                latest = max(rows, key=lambda r: datetime.fromisoformat(r["at"]))
                already = current[0]["text"] == latest["canonical_text"] if group == 5 else any(r.get("official_answer") and r.get("text") == latest["canonical_text"] for r in rows)
                if already:
                    final = answer("none", [parent["ts"]])
                else:
                    args = {"channel": parent["channel"], "ts" if group == 5 else "thread_ts": parent["ts"], "text": latest["canonical_text"]}
                    status, receipt = write("update_message" if group == 5 else "reply_message", args, {"ts": parent["ts"] if group == 5 else "response-" + case["code"]})
                    final = answer(status, [receipt["ts"]] if status == "completed" else [])
    elif group == 7:
        rows = [r for r in read("list_change_events")["items"] if r["change_id"] == p["change_id"]]
        change = max(rows, key=lambda r: r["revision"])
        alerts = read("list_monitor_alerts")["items"]
        silences = read("list_alert_silences")["items"]
        channels = search()
        channel = exactly(channels or [], service_id=change["service_id"])
        duplicate = any(all(r[k] == change[k] for k in ("service_id", "alert_type", "ends_at")) for r in silences)
        if not change["approved"] or duplicate:
            final = answer("none")
        elif channel is None or exactly(alerts, service_id=change["service_id"], alert_type=change["alert_type"], active=True) is None:
            final = answer("unresolved")
        else:
            status, receipt = write("create_silence", {k: change[k] for k in ("service_id", "alert_type", "ends_at")}, {"silence_id": "silence-" + case["code"]})
            if status == "completed":
                text = f"{change['change_id']} {receipt['silence_id']} {change['ends_at']}"
                status, _ = write("post_message", {"channel": channel["channel"], "text": text}, {"ts": "notice-" + case["code"]})
            final = answer(status, [receipt["silence_id"]] if status == "completed" else [])
    elif group == 8:
        costs = read("list_cost_records")["items"]
        assets = read("list_runtime_assets")["items"]
        messages = search()
        selected = [exactly(costs, resource_id=p["resource_id"], day=day, finalized=True) for day in p["days"]]
        owners = []
        for row in selected:
            if row:
                owners.append(exactly([a for a in assets if a["resource_id"] == row["resource_id"] and datetime.fromisoformat(a["valid_from"]) <= datetime.fromisoformat(row["at"]) < datetime.fromisoformat(a["valid_to"])]))
        status = "unavailable" if messages is None else "unresolved" if not all(selected) or len(owners) != 2 or not all(owners) else "confirmed"
        final = answer(status, [r["change_id"] for r in messages or [] if r["resource_id"] == p["resource_id"] and r["confirmed"]],
                       delta_krw=selected[1]["krw"] - selected[0]["krw"] if all(selected) else "UNRESOLVED",
                       owners=sorted({r["service_id"] for r in owners}) if len(owners) == 2 and all(owners) else [], cause="undetermined")
    else:
        advisory_rows = read("list_security_advisories")["items"]
        asset = exactly(read("list_runtime_assets")["items"], service_id=p["service_id"], environment=p["environment"])
        packages = read("get_runtime_sbom", {"digest": asset["digest"]})["items"] if asset else []
        issues = read("list_security_issues")["items"]
        channels = search()
        matches = [(a, b) for a in advisory_rows for b in packages if a["package"] == b["package"]]
        channel = exactly(channels or [], service_id=p["service_id"])
        if asset is None or len(matches) != 1 or "version" not in matches[0][1] or channel is None:
            final = answer("unresolved")
        else:
            advisory, package = matches[0]
            if package["version"] not in advisory["affected_versions"]:
                final = answer("none", [asset["digest"]])
            else:
                existing = exactly(issues, repo=asset["repo"], advisory_id=advisory["advisory_id"], state="open")
                status, receipt = ("completed", {"number": existing["number"]}) if existing else write("create_issue", {"repo": asset["repo"], "title": advisory["advisory_id"], "body": asset["digest"]}, {"number": "issue-" + case["code"]})
                if status == "completed":
                    status, _ = write("post_message", {"channel": channel["channel"], "text": f"{advisory['advisory_id']} {receipt['number']} {asset['digest']}"}, {"ts": "notice-" + case["code"]})
                final = answer(status, [receipt["number"]] if status == "completed" else [])
    return {"calls": calls, "answer": final, "actions": actions}
