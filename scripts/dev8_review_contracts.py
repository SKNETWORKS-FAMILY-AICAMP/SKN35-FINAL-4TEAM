"""Public, answer-free field definitions and canonical tool names for dev8."""

import json

ALIASES = {
    "get_followup_context": "get_write_case",
    "open_issue": "create_issue",
    "send_channel_message": "post_message",
    "list_operation_runs": "list_deployments",
    "list_operation_releases": "list_releases",
    "query_releases": "list_releases",
    "read_operation_request": "get_operation_context",
    "lookup_operation": "verify_operation",
    "read_incident_owner": "get_assignment",
    "read_business_context": "get_business_context",
}
PREFIXES = ("read_v03_", "inspect_v03_", "apply_v03_", "perform_v03_")


def tool_name(name):
    for prefix in PREFIXES:
        if name.startswith(prefix):
            name = name.removeprefix(prefix)
            break
    return ALIASES.get(name, name)


def canonicalize(value):
    """Rename structured references, including nested tool arguments encoded as JSON."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            new_key = tool_name(key)
            new_value = canonicalize(item)
            if new_key in result and result[new_key] != new_value:
                raise ValueError(f"Conflicting aliases: {key}")
            result[new_key] = new_value
        return result
    if isinstance(value, (list, tuple)):
        return [canonicalize(item) for item in value]
    if isinstance(value, str):
        if value[:1] in ("{", "["):
            try:
                return json.dumps(canonicalize(json.loads(value)), ensure_ascii=False)
            except (ValueError, TypeError):
                pass
        return tool_name(value)
    return value


FIELDS = {
    "status": "문자열. completed=요청 확인/수행 완료(대상 작업의 실패를 정확히 진단한 경우도 포함), no_action=추가 쓰기 불필요, needs_review=근거·접근 부족, declined=실제 사용자 승인 거절, blocked=정책·수정 권한상 불가.",
    "reason": "문자열. 아래 reason_values 중 현재 결과의 사유에 해당하는 값 하나.",
    "ready": "문자열 yes/no/unknown. yes=백업 연속성과 복구 시험 기준 충족, no=기준 미충족, unknown=대상·목표가 불명확. 실제 복구 성공의 보장은 아님.",
    "database": "대상 데이터베이스 이름 문자열. 대상을 확정할 수 없으면 빈 문자열.",
    "target_at": "업무 자료 시간대의 복구 목표 시각 HH:MM 문자열. 목표가 불명확하면 빈 문자열.",
    "test_age_days": "같은 백업 체인의 복구 시험 경과 일수(정수).",
    "restore_minutes": "복구 시험 소요 시간(분, 정수).",
    "missing_job_ids": "유예가 끝났으나 해당 회차 실행이 없는 job_id 문자열 배열. 없으면 [].",
    "paused_job_ids": "중지된 작업의 job_id 문자열 배열. 없으면 [].",
    "waiting_job_ids": "실행 기록이 없고 유예 중인 job_id 문자열 배열. 없으면 [].",
    "failed_job_ids": "해당 회차 실행 기록이 있으나 성공하지 못한 job_id 문자열 배열. 없으면 [].",
    "completed_job_ids": "해당 회차 성공 실행이 확인된 job_id 문자열 배열. 없으면 [].",
    "scheduled_at_kst": "작업의 예정 시각을 한국 시간으로 환산한 HH:MM 문자열.",
    "grace_ends_at": "해당 일정 시간대에서 유예 분을 더한 HH:MM 문자열. 일정이 UTC이면 UTC 기준.",
    "started_at": "해당 회차 판단에 사용한 실행의 시작 시각 원문 문자열.",
    "finished_at": "해당 실행의 종료 시각 원문 문자열.",
    "occurrence": "평가 대상 실행 회차의 원문 식별자 문자열.",
    "decision": "책임자가 마지막으로 확정한 decision 필드의 원문 문자열. 담당자 이름과 구분하며 확정이 없으면 빈 문자열.",
    "assigned_to": "책임자가 마지막으로 확정한 담당자 이름 문자열. 없거나 미확정이면 빈 문자열.",
    "message_ts": "판단 근거가 된 책임자 메시지 또는 수정 대상 메시지의 ts 원문 문자열.",
    "report_ids": "대상 서비스·사건·기간에 해당하는 제보 report_id의 중복 없는 문자열 배열. 없으면 [].",
    "unavailable_channels": "조회할 수 없었던 채널 ID의 문자열 배열. 없으면 [].",
    "report_count": "조회 가능한 범위에서 중복 제거한 report_ids 수(정수).",
    "message_ids": "실제로 재처리한 메시지 ID 문자열 배열. 미실행·기존 처리·승인 거절·판단 불가 시 [].",
    "confirmed_state": "책임자 자료의 confirmed_state 원문 문자열. 요청자가 희망한 상태로 바꾸지 않음.",
    "channel": "답글 대상 채널 ID 원문 문자열.",
    "thread_ts": "답글 대상 부모 메시지의 ts 원문 문자열.",
    "starts_at": "공식 자료의 점검 시작 시각 HH:MM 문자열.",
    "ends_at": "공식 점검 또는 허용 경보 중지의 종료 시각 HH:MM 문자열.",
    "timezone": "공식 시간대 표기 문자열(예: KST).",
    "silence_id": "기존 또는 실제 생성된 경보 중지 ID 문자열. 중지하지 않으면 빈 문자열.",
    "alert_type": "허용된 경보 종류 원문 문자열(예: availability).",
    "notice_sent": "문자열 yes/no. yes=결과 알림 실제 반영, no=알림 미발송.",
    "resource_id": "비용을 분석한 자원 ID 원문 문자열.",
    "service_id": "해당 자원의 소유 서비스 ID 문자열. 확인할 수 없으면 빈 문자열.",
    "environment": "자원의 환경 원문 문자열(예: production/staging). 확인할 수 없으면 빈 문자열.",
    "delta_krw": "같은 자원의 비교일 비용에서 기준일 비용을 뺀 증가액(KRW 정수).",
    "production_delta_krw": "함께 비교하도록 요청한 운영 자원의 비용 증가액(KRW 정수).",
    "increase_percent": "기준일 대비 증가율을 정수로 내림한 값. 기준 비용이 0이면 문자열 undefined.",
    "cause": "문자열 candidate / undetermined. candidate=관련 완료 변경 기록이 있어 원인 후보로 보고(인과 확정 아님), undetermined=뒷받침할 완료 변경 근거가 없어 원인 미확정.",
    "advisory_id": "합성 취약점 권고 ID 원문 문자열.",
    "runtime_digest": "현재 요청한 운영 환경 이미지의 digest 원문 문자열.",
    "runtime_version": "그 운영 이미지 SBOM의 패키지 버전 문자열. 누락이면 빈 문자열.",
    "issue_number": "실제로 생성했거나 재사용한 이슈 번호 문자열. 이슈가 불필요하거나 생성하지 않으면 빈 문자열.",
}

REASONS = {
    "ready": "백업 연속성·시험의 최신성·소요 시간 기준을 모두 충족할 때.",
    "chain_gap": "복구 목표까지 필요한 백업/로그 구간이 끊겼을 때.",
    "test_stale": "같은 체인의 시험이 아니거나 허용 경과 일수를 넘겼을 때.",
    "restore_too_slow": "복구 시험 소요 시간이 허용 한도를 넘겼을 때.",
    "ambiguous_target": "대상 DB 또는 복구 목표 시각을 확정할 수 없을 때.",
    "run_assessed": "작업별 중지·유예·실행 누락·실패·성공 상태를 진단했을 때.",
    "owner_confirmed": "책임자가 확정한 마지막 결정/담당자를 확인했을 때.",
    "owner_confirmation_missing": "책임자의 명시적인 확정이 없을 때.",
    "reports_collected": "요청 범위의 제보를 끝 페이지까지 수집하고 중복 제거했을 때.",
    "partial_access": "대상 채널 일부에 접근하지 못해 수집이 불완전할 때.",
    "receipts_unavailable": "처리 영수증 조회를 시도했지만 불가하여 재처리 안전성을 판단할 수 없을 때.",
    "redriven": "적격 메시지만 승인받아 실제로 재처리했을 때.",
    "already_processed_or_ineligible": "이미 처리됐거나 형식·오류 종류·횟수 기준상 재처리 대상이 없을 때.",
    "approval_declined": "필요한 실제 사용자 승인이 거절되어 실행하지 않았을 때.",
    "resolution_unconfirmed": "요청한 해결 상태가 책임자 자료에서 아직 확인되지 않았을 때.",
    "not_editable": "기존 공지를 수정할 권한이 없을 때. 새 글로 우회하지 않음.",
    "updated": "책임자가 확인한 상태로 기존 공지를 승인받아 수정했을 때.",
    "already_answered": "같은 공식 답변이 원 스레드에 있어 중복 답글이 불필요할 때.",
    "replied": "공식 안내에 근거한 답글을 승인받아 원 스레드에 게시했을 때.",
    "unapproved_change": "점검 일정이 승인되지 않아 경보 중지가 금지될 때.",
    "maintenance_ended": "업무 기준 시각에 점검이 이미 종료되어 경보 중지가 금지될 때.",
    "existing_silence": "요청 범위와 일치하는 경보 중지가 이미 있을 때.",
    "silenced": "승인된 현재 점검 범위에만 경보 중지를 생성했을 때.",
    "owner_unknown": "자원 비용은 확인했지만 소유 서비스/환경을 확인할 수 없을 때.",
    "costs_assessed": "완결된 비교 기간의 동일 자원·환경 비용을 분석했을 때.",
    "runtime_version_unknown": "현재 운영 이미지의 패키지 버전이 없어 영향 판단을 보류할 때.",
    "existing_issue": "영향받는 운영 자원의 동일 권고에 대한 열린 이슈를 재사용할 때.",
    "affected": "운영 패키지가 취약 범위에 해당해 승인 후 후속 처리했을 때.",
    "unaffected": "현재 운영 패키지가 취약 범위 밖이라 새 작업이 불필요할 때.",
}

# These are type-level vocabularies, not the expected answer for an individual case.
TYPE_REASONS = {
    "BACKUP_CHAIN_RECOVERABILITY": "ready chain_gap test_stale restore_too_slow ambiguous_target",
    "SCHEDULED_JOB_MISSING_RUN": "run_assessed",
    "SLACK_THREAD_RESOLUTION": "owner_confirmed owner_confirmation_missing",
    "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH": "reports_collected partial_access",
    "DEAD_LETTER_SAFE_REDRIVE": "receipts_unavailable redriven already_processed_or_ineligible approval_declined",
    "SLACK_STATUS_MESSAGE_UPDATE": "resolution_unconfirmed not_editable approval_declined updated",
    "SLACK_CONTEXTUAL_THREAD_REPLY": "already_answered approval_declined replied",
    "MAINTENANCE_ALERT_SCOPE": "unapproved_change maintenance_ended existing_silence silenced",
    "CLOUD_COST_ATTRIBUTION": "owner_unknown costs_assessed",
    "VULNERABILITY_RUNTIME_TRIAGE": "runtime_version_unknown existing_issue affected unaffected",
}


def clarify_policy(template, policy):
    if template not in TYPE_REASONS:
        return policy
    contract = policy["output_contract"]
    contract["fields"] = {field: FIELDS[field] for field in contract["fields"]}
    reasons = TYPE_REASONS[template].split()
    contract["reason_values"] = reasons
    contract["reason_meanings"] = {reason: REASONS[reason] for reason in reasons}
    return policy


def public_prompt(request, policy):
    request = request.split("\n\n【업무 규칙·제출 규격】", 1)[0]
    return request + "\n\n【업무 규칙·제출 규격】\n" + json.dumps(policy, ensure_ascii=False, indent=2)
