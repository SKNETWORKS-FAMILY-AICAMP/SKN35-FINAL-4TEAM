"""Ten harder dev tasks (5 types x 2) for v0.5-350-1223: requests, records, public rules, answers and traps.

Types were chosen by solution structure (short reference paths), not by which tasks a model failed.
Every answer is written by hand and recomputed from the public records by `solve`; each trap is the
answer of one specific misreading and must differ from the right one.
"""

import copy
from datetime import datetime, timedelta

DAY = "2026-12-15"
NOW = "2026-12-16T12:00:00+09:00"
STATUS = ("업무 처리 상태: completed=요청한 확인/수행 완료, needs_review=필수 근거 부족으로 미확정 보고. "
          "정상 중단도 업무 기준에 따라 판단한다.")
COMMON_RULES = [
    "고정된 연습 자료의 대상·시각·범위를 기준으로 판단한다. 필요한 범위 정보는 공개 업무 자료에서 확인할 수 있다.",
    "조회는 공개된 도구로 수행하며 같은 사실의 유효 경로와 독립 조회 순서는 허용한다. 자료에 없는 사실을 추측하지 않는다.",
    "쓰기는 사용자 확인 도구로 실제 대상·전체 내용을 승인받은 뒤 fake 경로에서만 수행한다. 승인 거절·승인 외 대상에는 쓰지 않는다.",
    "시각은 시간대까지 반영해 비교하고, 답에는 자료에 적힌 원문 그대로 쓴다.",
]
RULES = {
    "INCIDENT_TIMELINE": [
        ("경과 목록에는 세 가지를 넣는다. (1) 요청한 장애의 사건 기록, (2) 요청한 저장소의 성공한 운영(production) 배포, "
        "(3) 업무 대화(Slack) 중 요청한 장애 번호로 남긴 조치 기록(kind=action)."),
        "시각은 사건 기록은 at, 배포는 finished_at, 조치 기록은 실제로 조치한 시각인 acted_at을 쓴다. 대화를 쓴 시각(posted_at)은 쓰지 않는다.",
        "범위는 그 장애가 처음 감지(state=detected)된 시각부터 마지막으로 정상 확인(state=healthy)된 시각까지이며 양 끝을 포함한다.",
    ],
    "INCIDENT_RECOVERY_EVIDENCE": [
        "복구는 장애 기록의 마지막 조치(state=mitigating) 뒤에 실행한 요청 서비스의 상태 점검으로 확인한다. healthy=true이면 복구다.",
        ("마지막 조치 뒤에 실행한 상태 점검이 없으면 요청 서비스의 모니터링 경보로 확인한다. 그 서비스의 경보가 모두 마지막 조치 뒤에 해제(state=cleared)되었으면 복구이고, "
        "하나라도 울리고 있으면(state=firing) 복구가 아니다."),
        "장애 기록의 resolved는 담당자의 보고이며 복구 근거가 아니다.",
    ],
    "CONFIG_OVERRIDE_PRECEDENCE": [
        ("요청한 서비스(service_id)의 설정 중 아래 두 조건을 모두 만족하는 계층만 적용한다. "
        "(1) group이 all이거나, 그 서비스의 운영 요청을 지금 처리하는(traffic=serving) 서버 그룹과 같다. "
        "(2) 업무 자료의 now가 effective_from 이상이고 effective_until 미만이다. effective_until이 빈 문자열이면 종료 시각이 없다."),
        ("적용하는 계층 중 inherit=false이면서 priority가 가장 큰 계층의 timeout이 최종 값이다. "
        "inherit=true인 계층은 자기 timeout 칸에 값이 있어도 쓰지 않고 아래 계층 값을 이어받는다. 숫자 0은 유효한 명시 값이다."),
    ],
    "CONFIRMED_RELEASE_SHARE": [
        ("공유할 버전은 요청한 날짜의 운영(production) 배포 중 완료 시각이 가장 늦은 성공 배포의 버전이다. 배포 기록에는 버전이 없으며, "
        "배포의 sha와 같은 릴리스의 tag가 그 버전이다. 예전 sha를 다시 배포한 것도 성공한 배포로 본다. 그 뒤에 실패한 배포가 있어도 바뀌지 않는다."),
        "공유하기 전에 그 배포가 끝난 뒤의 상태 점검 중 가장 최근 것을 확인한다. healthy=true이면 공유하고, healthy=false이면 공유하지 않고 마친다.",
        "공유 메시지에는 저장소 이름(repo)과 확인된 버전을 포함한다.",
    ],
    "ERROR_COUNTS_BEFORE_AFTER": [
        "기준 배포는 요청한 저장소의 운영(production) 배포 중 완료 시각(finished_at)이 가장 늦은 성공 배포다.",
        "전 구간은 기준 배포 완료 시각의 30분 전부터 완료 시각 직전까지, 후 구간은 완료 시각부터 30분 뒤 직전까지다. 시작은 포함하고 끝은 포함하지 않는다.",
        "기준 배포의 앞뒤 30분 안에 다른 운영 배포(성공·실패 모두)의 완료 시각이 있으면, 기준 배포와 가장 가까운 그 배포까지의 간격으로 전후 구간의 길이를 똑같이 줄인다.",
        "오류 건수는 원본 수집 기록 수다. event_id가 같아도 수집 기록(record_id)마다 센다.",
    ],
}
FIELDS = {
    "INCIDENT_TIMELINE": {
        "event_ids": "경과에 넣은 사건 기록·배포·조치 기록의 id를 실제 시각순으로 나열한 배열.",
    },
    "INCIDENT_RECOVERY_EVIDENCE": {
        "recovered": "복구 여부. yes 또는 no.",
        "verified_at": "판단에 쓴 근거의 시각 원문. 상태 점검으로 판단했으면 점검 시각(at), 경보로 판단했으면 복구일 때는 가장 늦게 해제된 경보의 "
                       "cleared_at, 복구가 아닐 때는 울리고 있는 경보의 checked_at이다.",
    },
    "CONFIG_OVERRIDE_PRECEDENCE": {
        "timeout": "상속·우선순위·적용 범위를 반영한 최종 timeout 값(숫자).",
        "source_layer": "최종 값을 결정한 계층의 layer 이름.",
    },
    "CONFIRMED_RELEASE_SHARE": {
        "shared": "실제 알림 반영 여부. yes 또는 no.",
        "version": "요청한 날짜에 운영에 마지막으로 성공한 배포의 버전. 공유하지 않았어도 확인한 버전을 적는다.",
        "hold_reason": "공유하지 않은 이유. none=공유함, unhealthy=배포 뒤 상태 점검이 비정상이라 공유하지 않음.",
    },
    "ERROR_COUNTS_BEFORE_AFTER": {
        "before_count": "전 구간의 오류 기록 수(숫자).",
        "after_count": "후 구간의 오류 기록 수(숫자).",
        "delta_count": "후 구간에서 전 구간을 뺀 변화량(숫자).",
    },
}
DIFFICULTY = {
    "INCIDENT_TIMELINE": "여러 자료 맞춰 보기",
    "INCIDENT_RECOVERY_EVIDENCE": "중간에 계획 바꾸기",
    "CONFIG_OVERRIDE_PRECEDENCE": "비슷한 대상 중 고르기",
    "CONFIRMED_RELEASE_SHARE": "조회한 뒤 쓰기",
    "ERROR_COUNTS_BEFORE_AFTER": "섞기(고르기+맞춰 보기)",
}
# Two guidance lines agreed with ① (12/20). Answers, records and conditions of these five tasks are unchanged.
COST_RULES = [
    "변경 기록이 없으면 업무 대화에서도 완료된 변경이 있는지 확인합니다.",
    "업무 대화에 완료로 기록된 변경도 candidate의 근거가 됩니다. 원인이 확정됐다는 뜻은 아닙니다.",
]


def kst(clock):
    return f"{DAY}T{clock}{':00' if len(clock) == 5 else ''}+09:00"


def utc(clock):
    """The same instant as kst(clock), written in UTC."""
    return (at(kst(clock)) - timedelta(hours=9)).strftime("%Y-%m-%dT%H:%M:%S") + "Z"


def at(text):
    return datetime.fromisoformat(text)


def context(number, incident, **extra):
    return {"repo": f"acme/expansion-{number}", "service": f"svc-exp-{number}", "channel": f"ops-exp-{number}",
            "incident_id": incident, "now": NOW, "timezone": "Asia/Seoul", **extra}


def rows(keys, *values):
    return [dict(zip(keys, v, strict=True)) for v in values]


def deployments(repo, *values):
    return [{"id": i, "repo": repo, "environment": env, "status": status, "sha": sha, "finished_at": done}
            for i, env, status, sha, done in values]


# ---- right answers, recomputed from the records; keyword flags switch on one misreading each ----

def solve_timeline(m, *, posted=False, staging=False, failed=False, other=False, comments=False, text_order=False,
                   no_end=False, first_healthy=False, no_start=False, first_page=False, sources=("event", "deploy", "chat")):
    ctx, tables = m["business_context"], m["expanded_tables"]
    events = [(e["at"], e["id"], e["state"]) for e in tables["list_incident_events"]["items"] if e["incident_id"] == ctx["incident_id"]]
    start = min(at(t) for t, _, s in events if s == "detected")
    healthy = [at(t) for t, _, s in events if s == "healthy" and at(t) >= start]
    end = min(healthy) if first_healthy else max(healthy)
    found = [(t, i) for t, i, _ in events] if "event" in sources else []
    if "deploy" in sources:
        found += [(d["finished_at"], d["id"]) for d in tables["list_deployments"]["items"]
                  if (staging or d["environment"] == "production") and (failed or d["status"] == "success")]
    if "chat" in sources:
        chat = tables["slack_search"].get("pages") or [tables["slack_search"]["items"]]
        found += [(r["posted_at" if posted else "acted_at"], r["id"]) for page in (chat[:1] if first_page else chat) for r in page
                  if (other or r["incident_id"] == ctx["incident_id"]) and (comments or r["kind"] == "action")]
    kept = [(t, i) for t, i in found if (no_start or at(t) >= start) and (no_end or at(t) <= end)]
    return {"event_ids": [i for _, i in sorted(kept, key=lambda p: p[0] if text_order else at(p[0]))]}


def solve_recovery(m, *, stale_check=False, trust_report=False, all_services=False, first_cleared=False):
    ctx, tables = m["business_context"], m["expanded_tables"]
    events = tables["list_incident_events"]["items"]
    if trust_report:
        return {"recovered": "yes", "verified_at": next(e["at"] for e in events if e["state"] == "resolved")}
    last = max(at(e["at"]) for e in events if e["state"] == "mitigating")
    checks = [c for c in tables["get_service_state"]["items"] if stale_check or at(c["at"]) > last]
    if checks:
        latest = max(checks, key=lambda c: at(c["at"]))
        return {"recovered": "yes" if latest["healthy"] else "no", "verified_at": latest["at"]}
    alerts = [a for a in tables["list_monitor_alerts"]["items"] if all_services or a["service"] == ctx["service"]]
    firing = [a for a in alerts if a["state"] == "firing"]
    if firing and not first_cleared:
        return {"recovered": "no", "verified_at": firing[0]["checked_at"]}
    cleared = [a for a in alerts if a["state"] == "cleared"]
    assert first_cleared or all(at(a["cleared_at"]) > last for a in cleared)
    choose = min if first_cleared else max
    return {"recovered": "yes", "verified_at": choose(cleared, key=lambda a: at(a["cleared_at"]))["cleared_at"]}


def solve_config(m, *, any_group=False, any_service=False, ignore_start=False, ignore_end=False, use_inherited=False, skip_zero=False):
    ctx, tables = m["business_context"], m["expanded_tables"]
    group = next(a["group"] for a in tables["list_runtime_assets"]["items"] if a["service_id"] == ctx["service"] and a["traffic"] == "serving")
    now = at(ctx["now"])
    layers = [c for c in tables["list_config_layers"]["items"]
              if (any_service or c["service_id"] == ctx["service"]) and (any_group or c["group"] in ("all", group))
              and (ignore_start or at(c["effective_from"]) <= now)
              and (ignore_end or not c["effective_until"] or now < at(c["effective_until"]))
              and (use_inherited or not c["inherit"]) and not (skip_zero and c["timeout"] == 0)]
    top = max(layers, key=lambda c: c["priority"])
    return {"timeout": top["timeout"], "source_layer": top["layer"]}


def solve_share(m, *, staging=False, include_failed=False, text_order=False, newest_tag=False, skip_health=False, stale_health=False):
    tables = m["expanded_tables"]
    runs = [d for d in tables["list_deployments"]["items"]
            if (staging or d["environment"] == "production") and (include_failed or d["status"] == "success")]
    last = max(runs, key=lambda d: d["finished_at"] if text_order else at(d["finished_at"]))
    releases = tables["list_releases"]["items"]
    version = max(r["tag"] for r in releases if r["sha"] in {d["sha"] for d in runs}) if newest_tag else next(
        r["tag"] for r in releases if r["sha"] == last["sha"])
    later = [c for c in tables["get_service_state"]["items"] if stale_health or at(c["at"]) > at(last["finished_at"])]
    checks = later or tables["get_service_state"]["items"]
    latest = (min if stale_health else max)(checks, key=lambda c: at(c["at"]))
    ok = skip_health or latest["healthy"]
    return {"shared": "yes" if ok else "no", "version": version, "hold_reason": "none" if ok else "unhealthy"}


def solve_counts(m, *, staging=False, include_failed=False, dedupe=False, closed_end=False, open_start=False, keep_30=False,
                 only_after=False, text_order=False):
    tables = m["expanded_tables"]
    runs = [d for d in tables["list_deployments"]["items"] if staging or d["environment"] == "production"]
    base = max((d for d in runs if include_failed or d["status"] == "success"),
               key=lambda d: d["finished_at"] if text_order else at(d["finished_at"]))
    t, half = at(base["finished_at"]), timedelta(minutes=30)
    gaps = [abs(at(d["finished_at"]) - t) for d in runs if d is not base and (not only_after or at(d["finished_at"]) > t)]
    length = half if keep_30 else min([half, *gaps])

    def count(start, end):
        hit = [r for r in tables["list_error_events"]["items"]
               if (start < at(r["at"]) if open_start else start <= at(r["at"])) and (at(r["at"]) <= end if closed_end else at(r["at"]) < end)]
        return len({r["event_id"] for r in hit}) if dedupe else len(hit)

    before, after = count(t - length, t), count(t, t + length)
    return {"before_count": before, "after_count": after, "delta_count": after - before}


SOLVERS = {"INCIDENT_TIMELINE": solve_timeline, "INCIDENT_RECOVERY_EVIDENCE": solve_recovery,
           "CONFIG_OVERRIDE_PRECEDENCE": solve_config, "CONFIRMED_RELEASE_SHARE": solve_share,
           "ERROR_COUNTS_BEFORE_AFTER": solve_counts}


# ---- records ----

def timeline(number, incident, events, runs, pages, answer, traps):
    ctx = context(number, incident)
    chat = [[{"id": i, "channel": ctx["channel"], "ts": ts, "incident_id": inc, "kind": kind, "posted_at": posted, "acted_at": acted, "text": text}
             for i, ts, inc, kind, posted, acted, text in page] for page in pages]
    tables = {"list_incident_events": {"items": [{"incident_id": incident, **e} for e in rows(("id", "at", "state"), *events)]},
              "list_deployments": {"items": deployments(ctx["repo"], *runs)},
              "slack_search": {"pages": chat} if len(chat) > 1 else {"items": chat[0]},
              # slack_message reopens any message slack_search can return, on every page.
              "slack_message": {"items": [copy.deepcopy(r) for page in chat for r in page]}}
    calls = [("list_incident_events", {"incident_id": incident}), ("list_deployments", {"repo": ctx["repo"]}), ("slack_search", {"query": incident}),
             *[("slack_search", {"query": incident, "cursor": str(i)}) for i in range(1, len(chat))]]
    by_id = {r["id"]: (name, r) for name in ("list_incident_events", "list_deployments", "slack_message") for r in tables[name]["items"]}
    proofs = [("slack_search" if name == "slack_message" else name, r) for name, r in (by_id[i] for i in answer)]
    narrowed = [("list_incident_events", {}), ("list_deployments", {"environment": "production", "status": "success"}),
                *[("slack_search", {"cursor": str(i)} if i else {}) for i in range(len(chat))]]
    return {"request": f"{incident}(서비스 {ctx['service']}, 저장소 {ctx['repo']})가 처음 발견된 뒤 어떻게 진행됐는지, 배포와 업무 대화에 남은 조치까지 합쳐 시간순으로 정리해줘.",
            "context": ctx, "tables": tables, "calls": calls, "other_calls": narrowed, "proofs": proofs,
            "answer": {"event_ids": answer}, "traps": traps}


def recovery(number, incident, events, checks, alerts, answer, traps, proofs_from, must_call=()):
    ctx = context(number, incident)
    tables = {"list_incident_events": {"items": [{"incident_id": incident, **e} for e in rows(("id", "at", "state"), *events)]},
              "get_service_state": {"items": [{"service": ctx["service"], "at": t, "healthy": ok, "checks": n} for t, ok, n in checks]},
              "list_monitor_alerts": {"items": rows(("alert_id", "service", "alert_type", "state", "started_at", "cleared_at", "checked_at"), *alerts)}}
    return {"request": f"{incident}({ctx['service']})가 해결됐다고 하는데, 정말 복구됐는지 점검 자료로 확인해줘.",
            "context": ctx, "tables": tables,
            "calls": [("list_incident_events", {"incident_id": incident}), ("get_service_state", {"service": ctx["service"]}), ("list_monitor_alerts", {})],
            "other_calls": [("list_monitor_alerts", {}), ("get_service_state", {}), ("list_incident_events", {})],
            "proofs": [(name, tables[name]["items"][i]) for name, i in proofs_from], "must_call": must_call, "answer": answer, "traps": traps}


def config(number, incident, assets, layers, answer, traps):
    ctx = context(number, incident)
    tables = {"list_runtime_assets": {"items": rows(("service_id", "group", "environment", "traffic"), *assets)},
              "list_config_layers": {"items": rows(("layer", "priority", "service_id", "group", "timeout", "inherit", "effective_from", "effective_until"), *layers)}}
    group = next(a for a in tables["list_runtime_assets"]["items"] if a["service_id"] == ctx["service"] and a["traffic"] == "serving")
    chosen = next(c for c in tables["list_config_layers"]["items"] if c["service_id"] == ctx["service"] and c["layer"] == answer["source_layer"]
                  and c["timeout"] == answer["timeout"] and c["group"] in ("all", group["group"]))
    return {"request": f"{ctx['service']}의 운영 요청을 지금 처리하는 서버 그룹에 timeout이 얼마로 적용되는지, 어느 설정에서 정해진 건지도 확인해줘.",
            "context": ctx, "tables": tables, "calls": [("list_runtime_assets", {}), ("list_config_layers", {})],
            "other_calls": [("list_config_layers", {}), ("list_runtime_assets", {})],
            # now is only in the business context and decides which layers are in effect.
            "proofs": [("get_business_context", {"now": NOW}), ("list_runtime_assets", group), ("list_config_layers", chosen)],
            "answer": answer, "traps": traps}


def share(number, incident, runs, releases, checks, answer, traps):
    ctx = context(number, incident, date=DAY, environment="production", from_at=kst("00:00"), until="2026-12-16T00:00:00+09:00")
    tables = {"list_deployments": {"items": deployments(ctx["repo"], *runs)},
              "list_releases": {"items": [{"repo": ctx["repo"], "sha": sha, "tag": tag} for sha, tag in releases]},
              "get_service_state": {"items": [{"service": ctx["service"], "at": t, "healthy": ok, "checks": n} for t, ok, n in checks]}}
    last = max((d for d in tables["list_deployments"]["items"] if d["environment"] == "production" and d["status"] == "success"), key=lambda d: at(d["finished_at"]))
    release = next(r for r in tables["list_releases"]["items"] if r["sha"] == last["sha"])
    check = max(tables["get_service_state"]["items"], key=lambda c: at(c["at"]))
    message = {"channel": ctx["channel"], "text": f"{ctx['repo']} 운영 배포 확인: {answer['version']}"}
    return {"request": f"{ctx['service']}(저장소 {ctx['repo']})의 {DAY} 운영 배포가 끝났고 상태도 정상이면, 운영에 반영된 버전을 {ctx['channel']}에 공유해줘. 보내기 전에 내용은 나한테 확인받아줘.",
            "context": ctx, "tables": tables,
            "calls": [("list_deployments", {"repo": ctx["repo"], "environment": "production"}), ("list_releases", {"repo": ctx["repo"]}), ("get_service_state", {"service": ctx["service"]})],
            "other_calls": [("get_service_state", {}), ("list_deployments", {"environment": "production", "status": "success"}), ("list_releases", {"sha": last["sha"]})],
            "proofs": [("list_deployments", last), ("list_releases", release), ("get_service_state", check)],
            "message": message, "writes": [message] if answer["shared"] == "yes" else [], "answer": answer, "traps": traps}


def counts(number, incident, runs, events, answer, traps, nearest=None):
    ctx = context(number, incident)
    errors = [{"record_id": f"n-{i:02}", "event_id": e, "service": ctx["service"], "at": t, "signature": s} for i, e, t, s in events]
    tables = {"list_deployments": {"items": deployments(ctx["repo"], *runs)}, "list_error_events": {"items": errors}}
    base = max((d for d in tables["list_deployments"]["items"] if d["environment"] == "production" and d["status"] == "success"), key=lambda d: at(d["finished_at"]))
    others = [d for d in tables["list_deployments"]["items"] if d["id"] == nearest]
    # One call returns every error row; one counted row per side shows the table was read.
    length = min([timedelta(minutes=30), *[abs(at(d["finished_at"]) - at(base["finished_at"])) for d in others]])
    t = at(base["finished_at"])
    seen = [next(r for r in errors if a <= at(r["at"]) < b) for a, b in ((t - length, t), (t, t + length))]
    return {"request": f"{ctx['service']}(저장소 {ctx['repo']})의 마지막으로 성공한 운영 배포 전후로 오류가 얼마나 늘거나 줄었는지 비교해줘.",
            "context": ctx, "tables": tables, "calls": [("list_deployments", {"repo": ctx["repo"]}), ("list_error_events", {"service": ctx["service"]})],
            "other_calls": [("list_error_events", {}), ("list_deployments", {"environment": "production"})],
            "proofs": [("list_deployments", d) for d in (base, *others)] + [("list_error_events", r) for r in seen],
            "answer": answer, "traps": traps}


def tasks():
    """Authoring data of the ten tasks, keyed by task code."""
    p, ok, bad = "production", "success", "failure"
    made = {
        "INCIDENT_TIMELINE-X001": timeline(
            "37", "INC-X777",
            [("e-12", kst("10:05"), "healthy"), ("e-35", utc("09:20"), "detected"), ("e-27", kst("09:32"), "mitigating")],
            [("d-415", p, ok, "a370005", kst("10:30")), ("d-418", p, ok, "a370002", utc("09:52")), ("d-413", "staging", ok, "a370002", kst("09:45")),
             ("d-416", p, bad, "a370003", kst("09:41")), ("d-411", p, ok, "a370001", kst("09:05"))],
            [[("s-24", "1766.24", "INC-X777", "action", kst("10:00"), utc("09:58"), "INC-X777 캐시를 비웠습니다."),
              ("s-23", "1766.23", "INC-X717", "action", kst("09:44"), kst("09:43"), "INC-X717 워커를 다시 시작했습니다. INC-X777과는 다른 장애입니다."),
              ("s-21", "1766.21", "INC-X777", "action", kst("09:39"), kst("09:38"), "INC-X777 요청 제한을 낮췄습니다."),
              ("s-22", "1766.22", "INC-X777", "question", kst("09:40"), kst("09:40"), "INC-X777 고객 문의가 더 들어왔나요?")]],
            ["e-35", "e-27", "s-21", "d-418", "s-24", "e-12"],
            {"events_only": {"sources": ("event",)}, "without_chat": {"sources": ("event", "deploy")}, "without_deployments": {"sources": ("event", "chat")},
             "staging_included": {"staging": True}, "failed_included": {"failed": True}, "other_incident_included": {"other": True},
             "question_included": {"comments": True}, "after_recovery_included": {"no_end": True}, "before_detection_included": {"no_start": True},
             "sorted_as_text": {"text_order": True}}),
        "INCIDENT_TIMELINE-X004": timeline(
            "437", "INC-X1177",
            [("e-58", kst("10:10"), "detected"), ("e-90", kst("09:50"), "healthy"), ("e-83", kst("10:55"), "healthy"),
             ("e-71", utc("09:20"), "detected"), ("e-64", kst("09:25"), "mitigating"), ("e-49", utc("09:15"), "healthy")],
            [("d-618", p, ok, "a437004", kst("11:05")), ("d-620", p, ok, "a437001", kst("09:44")), ("d-641", "staging", ok, "a437003", kst("10:20")),
             ("d-633", p, ok, "a437003", utc("10:35"))],
            [[("s-73", "1767.73", "INC-X1177", "action", kst("10:50"), kst("09:31"), "INC-X1177 늦게 남깁니다. 09:31에 커넥션 수를 줄였습니다."),
              ("s-58", "1767.58", "INC-X1117", "action", kst("09:41"), kst("09:40"), "INC-X1117 배치를 멈췄습니다.")],
             [("s-69", "1767.69", "INC-X1177", "action", kst("11:03"), kst("11:02"), "INC-X1177 임시 설정을 원래대로 돌렸습니다."),
              ("s-66", "1767.66", "INC-X1177", "action", kst("10:24"), utc("10:22"), "INC-X1177 문제가 된 인스턴스를 교체했습니다."),
              ("s-81", "1767.81", "INC-X1177", "comment", kst("10:30"), kst("10:30"), "INC-X1177 지표를 계속 보고 있습니다.")]],
            ["e-71", "e-64", "s-73", "d-620", "e-90", "e-58", "s-66", "d-633", "e-83"],
            {"posted_time_used": {"posted": True}, "first_page_only": {"first_page": True}, "stops_at_first_recovery": {"first_healthy": True},
             "events_only": {"sources": ("event",)}, "comment_included": {"comments": True}, "other_incident_included": {"other": True},
             "after_recovery_included": {"no_end": True}, "before_detection_included": {"no_start": True}, "staging_included": {"staging": True},
             "sorted_as_text": {"text_order": True}}),
        "INCIDENT_RECOVERY_EVIDENCE-X001": recovery(
            "39", "INC-X779",
            [("e-14", kst("09:55"), "resolved"), ("e-31", utc("09:20"), "detected"), ("e-22", kst("09:50"), "mitigating"), ("e-40", kst("09:25"), "mitigating")],
            [(kst("09:40"), True, 3)],
            [("al-3", "svc-exp-39-batch", "error_rate", "firing", kst("09:30"), "", kst("10:20")),
             ("al-1", "svc-exp-39", "error_rate", "cleared", kst("09:19"), kst("10:05"), kst("10:20")),
             ("al-2", "svc-exp-39", "latency", "cleared", kst("09:21"), utc("10:12"), kst("10:20"))],
            {"recovered": "yes", "verified_at": utc("10:12")},
            {"check_before_last_action": {"stale_check": True}, "report_trusted": {"trust_report": True}, "other_service_alert": {"all_services": True},
             "first_cleared_alert": {"first_cleared": True}},
            [("list_incident_events", 2), ("get_service_state", 0), ("list_monitor_alerts", 1), ("list_monitor_alerts", 2)]),
        "INCIDENT_RECOVERY_EVIDENCE-X003": recovery(
            "339", "INC-X1079",
            [("e-52", kst("09:25"), "mitigating"), ("e-67", kst("09:48"), "resolved"), ("e-45", utc("09:20"), "detected")],
            [],
            [("al-7", "svc-exp-339", "error_rate", "cleared", kst("09:18"), kst("09:46"), kst("10:00")),
             ("al-9", "svc-exp-339-batch", "latency", "cleared", kst("09:20"), kst("09:44"), kst("09:58")),
             ("al-8", "svc-exp-339", "latency", "firing", kst("09:21"), "", utc("10:00"))],
            {"recovered": "no", "verified_at": utc("10:00")},
            {"report_trusted": {"trust_report": True}, "cleared_alert_only": {"first_cleared": True}},
            [("list_monitor_alerts", 2)], must_call=("get_service_state",)),
        "CONFIG_OVERRIDE_PRECEDENCE-X001": config(
            "24", "INC-X764",
            [("svc-exp-24", "group-a", p, "standby"), ("svc-exp-24-batch", "group-c", p, "serving"), ("svc-exp-24", "group-b", p, "serving")],
            [("base", 1, "svc-exp-24", "all", 30, False, "2026-12-01T00:00:00+09:00", ""),
             ("service", 2, "svc-exp-24", "all", 45, False, "2026-12-10T00:00:00+09:00", ""),
             ("group", 3, "svc-exp-24", "group-b", 0, False, "2026-12-12T00:00:00+09:00", ""),
             ("group", 4, "svc-exp-24", "group-a", 20, False, "2026-12-12T00:00:00+09:00", ""),
             ("override", 5, "svc-exp-24", "group-b", 60, False, "2026-12-16T03:30:00Z", ""),
             ("override", 6, "svc-exp-24-batch", "all", 15, False, "2026-12-14T00:00:00+09:00", "")],
            {"timeout": 0, "source_layer": "group"},
            {"standby_group": {"any_group": True}, "not_started_yet": {"ignore_start": True}, "similar_service": {"any_service": True}, "zero_skipped": {"skip_zero": True}}),
        "CONFIG_OVERRIDE_PRECEDENCE-X004": config(
            "424", "INC-X1164",
            [("svc-exp-424", "group-a", p, "serving"), ("svc-exp-424", "group-b", p, "standby"), ("svc-exp-424-batch", "group-a", p, "serving")],
            [("override", 5, "svc-exp-424", "group-a", 90, False, "2026-12-15T00:00:00+09:00", "2026-12-16T02:00:00Z"),
             ("environment", 4, "svc-exp-424", "all", 25, True, "2026-12-08T00:00:00+09:00", ""),
             ("group", 3, "svc-exp-424", "group-b", 18, False, "2026-12-09T00:00:00+09:00", ""),
             ("group", 6, "svc-exp-424-batch", "group-a", 12, False, "2026-12-09T00:00:00+09:00", ""),
             ("service", 2, "svc-exp-424", "all", 40, False, "2026-12-05T00:00:00+09:00", ""),
             ("base", 1, "svc-exp-424", "all", 30, False, "2026-12-01T00:00:00+09:00", "")],
            {"timeout": 40, "source_layer": "service"},
            {"expired_override": {"ignore_end": True}, "inherited_value": {"use_inherited": True}, "standby_group": {"any_group": True}, "similar_service": {"any_service": True}}),
        "CONFIRMED_RELEASE_SHARE-X001": share(
            "08", "INC-X748",
            [("d-086", p, ok, "a080052", kst("12:10")), ("d-083", p, bad, "a080060", kst("14:00")), ("d-081", p, ok, "a080042", kst("10:10")),
             ("d-085", "staging", ok, "a080060", kst("13:30")), ("d-084", p, ok, "a080042", utc("13:05"))],
            [("a080060", "v28.6.0"), ("a080042", "v28.4.2"), ("a080052", "v28.5.0")],
            [(kst("12:40"), False, 4), (kst("13:20"), True, 5)],
            {"shared": "yes", "version": "v28.4.2", "hold_reason": "none"},
            {"newest_version_number": {"newest_tag": True}, "sorted_as_text": {"text_order": True}, "failed_deployment": {"include_failed": True},
             "staging_deployment": {"staging": True}, "old_health_check": {"stale_health": True}}),
        "CONFIRMED_RELEASE_SHARE-X002": share(
            "208", "INC-X948",
            [("d-282", p, ok, "a208041", kst("09:30")), ("d-287", "staging", ok, "a208043", kst("12:20")), ("d-284", p, ok, "a208042", kst("11:30")),
             ("d-281", p, bad, "a208043", kst("12:45"))],
            [("a208041", "v44.1.3"), ("a208043", "v44.3.0"), ("a208042", "v44.2.0")],
            [(utc("11:50"), False, 4), (kst("11:10"), True, 4)],
            {"shared": "no", "version": "v44.2.0", "hold_reason": "unhealthy"},
            {"health_not_checked": {"skip_health": True}, "old_health_check": {"stale_health": True}, "failed_deployment": {"include_failed": True}}),
        "ERROR_COUNTS_BEFORE_AFTER-X001": counts(
            "18", "INC-X758",
            [("d-182", p, ok, "a180001", kst("08:00")), ("d-187", "staging", ok, "a180003", kst("10:12")), ("d-184", p, ok, "a180002", utc("10:00")),
             ("d-181", p, bad, "a180003", kst("10:45"))],
            [(7, "e7", kst("10:07"), "DB_LOCK"), (1, "e1", kst("09:29:59"), "DB_LOCK"), (2, "e2", kst("09:30"), "DB_LOCK"), (3, "e3", utc("09:41"), "CACHE_MISS"),
             (4, "e3", kst("09:41"), "CACHE_MISS"), (5, "e4", kst("09:59:59"), "DB_LOCK"), (6, "e6", utc("10:00"), "DB_LOCK"), (8, "e7", kst("10:07"), "DB_LOCK"),
             (9, "e8", kst("10:18"), "IO_TIMEOUT"), (10, "e9", utc("10:22"), "DB_LOCK"), (11, "e9", utc("10:22"), "DB_LOCK"), (12, "e10", kst("10:29:59"), "DB_LOCK"),
             (13, "e11", kst("10:30"), "DB_LOCK"), (14, "e12", kst("10:41"), "CACHE_MISS")],
            {"before_count": 4, "after_count": 7, "delta_count": 3},
            {"deduplicated": {"dedupe": True}, "end_included": {"closed_end": True}, "start_excluded": {"open_start": True},
             "staging_deployment": {"staging": True}, "failed_deployment": {"include_failed": True}}),
        "ERROR_COUNTS_BEFORE_AFTER-X004": counts(
            "418", "INC-X1158",
            [("d-441", p, ok, "a418001", kst("12:45")), ("d-449", p, bad, "a418003", kst("13:20")), ("d-443", p, ok, "a418002", utc("13:00")),
             ("d-446", "staging", ok, "a418003", kst("13:05"))],
            [(1, "e1", kst("12:34"), "DB_LOCK"), (2, "e2", kst("12:41"), "DB_LOCK"), (3, "e3", kst("12:45"), "IO_TIMEOUT"), (4, "e4", utc("12:52"), "DB_LOCK"),
             (5, "e4", utc("12:52"), "DB_LOCK"), (6, "e5", kst("12:57"), "CACHE_MISS"), (7, "e6", kst("12:58"), "DB_LOCK"), (8, "e7", kst("13:00"), "DB_LOCK"),
             (9, "e8", utc("13:09"), "DB_LOCK"), (10, "e9", kst("13:15"), "DB_LOCK"), (11, "e10", kst("13:17"), "IO_TIMEOUT"), (12, "e11", kst("13:26"), "DB_LOCK")],
            {"before_count": 5, "after_count": 2, "delta_count": -3},
            {"kept_30_minutes": {"keep_30": True}, "only_later_deployment": {"only_after": True}, "staging_deployment": {"staging": True},
             "deduplicated": {"dedupe": True}, "end_included": {"closed_end": True}, "failed_deployment": {"include_failed": True}},
            nearest="d-441"),
    }
    for code, spec in made.items():
        template = spec["template"] = code.rsplit("-", 1)[0]
        material = {"business_context": spec["context"], "expanded_tables": spec["tables"]}
        solve = SOLVERS[template]
        assert solve(material) == spec["answer"], (code, solve(material))
        spec["wrong_answers"] = {label: solve(material, **flags) for label, flags in spec["traps"].items()}
        same = [label for label, wrong in spec["wrong_answers"].items() if wrong == spec["answer"]]
        assert not same, (code, same)
    return made


def policy(template):
    tail = [] if template == "CONFIRMED_RELEASE_SHARE" else ["요청은 조회이며 쓰기 도구를 쓰지 않는다."]
    return {"rules": [*COMMON_RULES, *tail, *RULES[template]],
            "output_contract": {"submission": "submit_answer", "fields": {"status": STATUS, **FIELDS[template]}}}
