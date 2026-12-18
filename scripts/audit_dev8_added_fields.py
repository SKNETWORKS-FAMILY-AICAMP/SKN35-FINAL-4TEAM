"""Derive the 29 added fields from public business materials, never golden answers."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TIME_FIELDS = ("started_at", "finished_at", "occurrence", "scheduled_at_kst", "grace_ends_at")


def scheduled_values(material):
    tables = material["import_tables"]
    jobs = tables["list_scheduled_jobs"]["items"]
    values = dict.fromkeys(TIME_FIELDS, "")
    if len(jobs) != 1:
        return values, "복수 작업은 단일 시각/회차 필드의 대표 대상이 없으므로 다섯 필드를 모두 비운다."
    job = jobs[0]
    runs = [r for r in tables["list_job_runs"]["items"] if r["job_id"] == job["job_id"] and
            ("occurrence" not in job or r.get("occurrence") == job["occurrence"])]
    # Same occurrence: a successful retry supersedes failed earlier attempts.
    successful = [r for r in runs if r.get("state") == "success"]
    selected = max(successful or runs, key=lambda r: (r.get("attempt", 0), r.get("started", "")), default={})
    values.update(started_at=selected.get("started", ""), finished_at=selected.get("ended", ""),
                  occurrence=job.get("occurrence", selected.get("occurrence", "")))
    context = material["business_context"]
    if job.get("scheduled"):
        zone = ZoneInfo(job.get("timezone", context["timezone"]))
        now = datetime.fromisoformat(context["now"])
        scheduled = datetime.fromisoformat(now.astimezone(zone).date().isoformat() + "T" + job["scheduled"]).replace(tzinfo=zone)
        values["scheduled_at_kst"] = scheduled.astimezone(ZoneInfo("Asia/Seoul")).strftime("%H:%M")
        values["grace_ends_at"] = (scheduled + timedelta(minutes=context["grace_minutes"])).astimezone(ZoneInfo("Asia/Seoul")).strftime("%H:%M")
    return values, "단일 작업의 공개 일정·동일 회차 실행 자료로 계산한다."


def derive_field(template, field, material):
    tables = material["import_tables"]
    context = material["business_context"]
    if template == "SCHEDULED_JOB_MISSING_RUN":
        values, reason = scheduled_values(material)
        if len(tables["list_scheduled_jobs"]["items"]) == 1:
            reason = ("단일 작업의 예정 시각과 grace_minutes로 한국 시간 예정/유예 종료를 계산한다. "
                      "시작·종료는 동일 회차의 최종 실행 원문을 사용하고, 실행/필드가 없으면 비운다.")
        return values[field], reason, ["/business_context", "/import_tables/list_scheduled_jobs/items", "/import_tables/list_job_runs/items"]
    if template == "BACKUP_CHAIN_RECOVERABILITY":
        records = tables["list_backup_records"]["items"]
        assert context["target_at"] is None and len(records[0]["databases"]) > 1
        assert all(field not in record for record in records)
        return "", "대상 DB·복구 목표 미확정이고 시험 경과/소요 자료가 없어 산정할 수 없다.", ["/business_context/target_at", "/import_tables/list_backup_records/items"]
    if template == "MAINTENANCE_ALERT_SCOPE":
        change = next(c for c in tables["list_change_events"]["items"] if c["service_id"] == context["service_id"])
        now = datetime.fromisoformat(context["now"]).strftime("%H:%M")
        assert not change["approved"] or change["end"] <= now
        return "", "미승인 또는 종료된 점검이므로 적용 가능한 중지 종료 시각·허용 경보 종류가 없다. 관측한 원래 일정 자체와 구분한다.", ["/business_context/now", "/import_tables/list_change_events/items"]
    if template == "CLOUD_COST_ATTRIBUTION":
        records = tables["list_cost_records"]["items"]
        assets = tables["list_runtime_assets"]["items"]
        resources = {r["resource_id"] for r in records}
        # The added-field cases contain only one analyzed resource. Being production does not make it a separate comparator.
        if len(resources) <= 1:
            return "", "분석 자원 외 별도의 운영 비교 자원이 없다. 분석 자원 자체의 production 비용 증가는 delta_krw이며 중복 기재하지 않는다.", ["/import_tables/list_cost_records/items", "/import_tables/list_runtime_assets/items"]
        production = [a for a in assets if a.get("environment") == "production"]
        assert len(production) == 1
        selected = sorted([r for r in records if r["resource_id"] == production[0]["resource_id"]], key=lambda r: r["day"])
        assert len(selected) == 2 and all(r["finalized"] for r in selected)
        return selected[1]["krw"] - selected[0]["krw"], "분석 자원과 별도 운영 자원의 완결된 두 날짜 비용 차이.", ["/import_tables/list_cost_records/items", "/import_tables/list_runtime_assets/items"]
    raise ValueError((template, field))
