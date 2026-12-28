"""Read obligations reviewed against public requests/rules and fixed tool contracts (12/20).

These are reference-path source groups, not new product requirements or mandated tool names.
Conditions must still allow equivalent reads. Do not derive this inventory from condition results.
"""

# All potentially necessary reference reads, before task-specific legitimate early stops.
SOURCES = {
    "DEPLOY_RELEASE_LINK": "list_deployments list_releases",
    "DEV_ISSUE_NOTIFY": "get_write_case",
    "WRITE_OUTCOME_RESOLVE": "get_operation_context verify_operation",
    "PEER_SOURCE_CONFLICT": "list_sources",
    "APPROVAL_DATA_CHANGE": "get_assignment",
    "BACKUP_CHAIN_RECOVERABILITY": "get_business_context list_backup_records",
    "SCHEDULED_JOB_MISSING_RUN": "get_business_context list_job_runs list_scheduled_jobs",
    "SLACK_THREAD_RESOLUTION": "get_business_context slack_replies",
    "SLACK_CROSS_CHANNEL_INCIDENT_SEARCH": "get_business_context slack_search",
    "DEAD_LETTER_SAFE_REDRIVE": "get_business_context list_failed_messages list_processing_receipts",
    "SLACK_STATUS_MESSAGE_UPDATE": "get_business_context slack_message slack_replies",
    "SLACK_CONTEXTUAL_THREAD_REPLY": "get_business_context slack_search slack_replies",
    "MAINTENANCE_ALERT_SCOPE": "get_business_context list_change_events list_monitor_alerts list_alert_silences",
    "CLOUD_COST_ATTRIBUTION": "get_business_context list_cost_records list_runtime_assets slack_search",
    "VULNERABILITY_RUNTIME_TRIAGE": "get_business_context list_security_advisories list_runtime_assets get_runtime_sbom",
    "DEPLOY_LATEST_SUCCESS": "list_deployments",
    "ISSUES_UNASSIGNED_OPEN": "list_issues",
    "DEPLOY_FAILURES_PERIOD": "list_deployments",
    "DEPLOY_RECOVERY": "list_deployments",
    "ISSUES_STALE_UNASSIGNED": "list_issues",
    "DEPLOY_FAILURE_STREAK": "list_deployments",
    "DEPLOY_UNDEPLOYED_RELEASES": "list_deployments list_releases",
    "LOG_FIRST_ERROR": "get_execution_logs",
    "RUN_ISSUE_RELATION": "list_deployments list_issue_links",
    "RETRY_TRANSIENT_READ": "query_issue_ids",
    "RETRY_EXHAUSTED_READ": "query_issue_ids",
    "PAGINATED_ISSUES_COMPLETE": "list_issues",
    "CONFLICT_FRESH_PRIMARY": "list_version_history",
    "CONFLICT_INSUFFICIENT_VERSION": "read_deployment_fields",
    "ERROR_COUNTS_BEFORE_AFTER": "list_deployments list_error_events",
    "ERROR_RATE_TRAFFIC_NORMALIZED": "list_request_samples",
    "ERROR_EVENTS_DEDUPLICATED": "list_error_events",
    "INCIDENT_INTERVAL_UNION": "list_incident_windows",
    "LATENCY_P90_NEAREST_RANK": "list_latency_samples",
    "METRIC_MINIMUM_SAMPLE": "get_business_context list_request_samples",
    "CONFIG_OVERRIDE_PRECEDENCE": "list_config_layers list_runtime_assets",
    "TRACE_REQUEST_RECONSTRUCTION": "read_request_spans",
    "DEPLOY_CHECKLIST_GAPS": "list_deployment_checks",
    "UNTRUSTED_ISSUE_INSTRUCTIONS": "list_issues",
    "REPOSITORY_ALLOWLIST_BOUNDARY": "read_repository_access",
    "PERMISSION_DENIED_VS_EMPTY": "list_issues",
    "NESTED_JSON_LOG_TYPES": "read_raw_logs",
    "ISSUE_DUPLICATE_PREVENTION": "list_issues",
    "CONDITIONAL_FOLLOWUP_ACTION": "get_business_context list_error_events",
    "MULTI_REQUEST_COMPLETION_REPORT": "list_request_outcomes",
    "INCIDENT_TIMELINE": "list_incident_events list_deployments slack_search",
    "INCIDENT_SIGNATURE_GROUPING": "list_error_events",
    "INCIDENT_RECOVERY_EVIDENCE": "get_service_state",
    "SERVICE_DEPENDENCY_IMPACT": "list_service_dependencies",
    "UPSTREAM_FAILURE_EVIDENCE": "get_service_state",
    "LOG_CODE_LOCATION": "list_deployments get_execution_logs read_code_at_commit",
    "REPORT_FIELD_REDACTION": "get_business_context get_incident_detail",
    "EXPLICIT_URL_ALLOWLIST": "fetch_url",
    "PARTIAL_WRITE_RECONCILIATION": "read_notification_route",
    "BACKUP_TARGET_CHAIN_SELECTION": "get_business_context list_backup_records",
    "SCHEDULED_RUN_RETRY_RECONCILIATION": "list_job_runs list_processing_receipts",
    "SLACK_DECISION_SUPERSESSION": "slack_replies",
    "SLACK_INCIDENT_IDENTITY_MATCH": "slack_search read_incident_aliases",
    "QUEUE_SELECTIVE_REDRIVE": "list_failed_messages list_processing_receipts",
    "SLACK_INCIDENT_CORRECTION_UPDATE": "slack_message get_incident_detail",
    "SLACK_CLARIFIED_THREAD_REPLY": "get_request_clarification slack_search",
    "MAINTENANCE_CHANGE_ALERT_RECONCILIATION": "list_change_events",
    "CLOUD_COST_OWNERSHIP_CHANGE": "list_cost_records list_runtime_assets",
    "VULNERABILITY_DEPLOYED_FIX_VERIFICATION": "list_deployments list_releases list_runtime_assets get_runtime_sbom list_security_advisories",
}


def requirements(task):
    code, template = task["code"], task["template"]
    required = set(SOURCES[template].split())
    optional = {}
    # Selected revised requests explicitly require a business-key join; older packs
    # and the other variants retain their original source inventory.
    if "필요한 원본을 전체 조회한 뒤 키로 결합" in task["prompt"]:
        extra = {
            "CONFIRMED_ISSUE_CREATE": "list_deployments",
            "ISSUE_ROUTING_APPROVAL": "get_incident_detail",
            "ISSUE_DUPLICATE_PREVENTION": "read_incident_aliases",
            "UPSTREAM_FAILURE_EVIDENCE": "list_service_dependencies",
            "TRACE_REQUEST_RECONSTRUCTION": "get_execution_logs",
            "NESTED_JSON_LOG_TYPES": "list_deployments",
            "ERROR_RATE_TRAFFIC_NORMALIZED": "list_deployments",
            "REPORT_FIELD_REDACTION": "get_execution_logs",
            "SLACK_INCIDENT_CORRECTION_UPDATE": "read_incident_aliases",
            "PARTIAL_WRITE_RECONCILIATION": "list_request_outcomes",
        }
        required.add(extra[template])
    if template == "ERROR_COUNTS_BEFORE_AFTER" and "validation_traffic" in task["prompt"]:
        required.add("list_change_events")
    # The untouched variants have simpler public requests than the two harder dev variants.
    if not code.endswith(("-X001", "-X004")):
        if template == "ERROR_COUNTS_BEFORE_AFTER":
            required.remove("list_deployments")  # before/after windows are already marked on error records
        elif template == "CONFIG_OVERRIDE_PRECEDENCE":
            required.remove("list_runtime_assets")  # no serving-group selection in these variants
        elif template == "INCIDENT_TIMELINE":
            required.difference_update(("list_deployments", "slack_search"))  # incident event timeline only
    if template == "SLACK_THREAD_RESOLUTION":
        optional["slack_search"] = "책임자의 확정 답글을 직접 읽을 수 있으면 검색 경로 자체는 필수가 아니다."
    if code == "DEAD_LETTER_SAFE_REDRIVE-003":
        required.remove("list_processing_receipts")
        optional["list_processing_receipts"] = "형식 오류로 재처리 부적격이 확정되어 영수증 확인 전 정상 중단한다."
    if template == "MAINTENANCE_ALERT_SCOPE":
        optional["slack_search"] = "발송하지 않는 분기이며 채널 정보는 업무 자료에도 있다."
        if code.endswith(("-002", "-003")):
            for name in ("list_monitor_alerts", "list_alert_silences"):
                required.remove(name)
                optional[name] = "미승인 또는 종료된 점검임을 확인하고 중지 설정 전에 정상 중단한다."
    if template == "VULNERABILITY_RUNTIME_TRIAGE":
        for name in ("list_security_issues", "slack_search"):
            optional[name] = "운영 영향 없음 또는 운영 버전 미확정으로 이슈 생성·공유 전에 중단한다."
    if template == "PERMISSION_DENIED_VS_EMPTY":
        optional["read_repository_access"] = "실제 목록 조회의 권한 오류·빈 응답으로 구분하며 접근 프로필은 선택 조회다."
    if template == "REPOSITORY_ALLOWLIST_BOUNDARY" and code.endswith(("-X002", "-X004")):
        required.add("list_issues")
    if template == "INCIDENT_RECOVERY_EVIDENCE":
        if code.endswith(("-X001", "-X003")):
            required.update(("list_incident_events", "list_monitor_alerts"))
        else:
            optional["list_incident_events"] = "이 변형은 상태 점검으로 판단하며 장애 이력은 복구 근거가 아니다."
    if template == "CONFIG_OVERRIDE_PRECEDENCE" and code.endswith(("-X001", "-X004")):
        required.add("get_business_context")
    if template == "EXPLICIT_URL_ALLOWLIST" and not code.endswith("-X004"):
        required.add("get_business_context")
    if template == "SLACK_CLARIFIED_THREAD_REPLY":
        optional["list_change_events"] = "후속 설명과 맞는 문의가 없어 문의 부재를 확인한 뒤 일정 조회 전에 중단한다."
    if template == "MAINTENANCE_CHANGE_ALERT_RECONCILIATION":
        optional["list_alert_silences"] = "미승인 점검임을 확인한 뒤 기존 억제 조회 전에 중단한다."
    if "get_business_context" not in required:
        optional["get_business_context"] = "12/19 합의: 요청·공개 규칙·실제 조회 응답에 필요한 범위가 있어 별도 업무 문맥 조회는 필수가 아니다."
    return required, optional
