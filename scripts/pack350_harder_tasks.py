"""Ten harder dev tasks (5 types x 2) for v0.5-350-1223, second round (12/20): requests, records, public rules, answers and traps.

Types were chosen by solution structure (short reference paths), not by which tasks a model failed.
Every answer is written by hand and recomputed from the public records by `solve`; each trap is the
answer of one specific misreading and must differ from the right one.
"""

import copy
from collections import Counter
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
        ("정정 기록(kind=correction)은 corrects에 적힌 조치 기록의 시각을 바로잡은 것이다. 그 조치 기록의 시각은 정정 기록의 acted_at을 쓰고, "
         "정정 기록 자체는 목록에 넣지 않는다."),
        ("장애 한 번은 감지(state=detected)부터 그 뒤 처음 나온 정상 확인(state=healthy)까지다. 정상 확인 뒤 다시 감지되면 새로운 한 번이고, "
         "아직 끝나지 않은 장애에서 또 감지된 기록은 새로 세지 않는다."),
        "목록의 범위는 첫 번째 장애가 감지된 시각부터 마지막 장애가 끝난 정상 확인 시각까지이며 양 끝을 포함한다. 장애와 장애 사이의 기록도 넣는다.",
    ],
    "INCIDENT_RECOVERY_EVIDENCE": [
        "요청한 서비스를 하나씩 따로 판단한다. service가 all인 장애 기록은 요청한 모든 서비스에 해당한다.",
        "서비스의 마지막 조치는 그 서비스에 해당하는 조치(state=mitigating) 중 가장 늦은 것이다.",
        ("마지막 조치 뒤에 실행한 그 서비스의 상태 점검이 있으면 그중 가장 늦은 것으로 확인한다. healthy=true이면 복구, false이면 복구가 아니다. "
         "다만 healthy=true여도 그 점검보다 늦게 시작되어(started_at) 아직 울리는(state=firing) 그 서비스의 경보가 있으면 복구가 아니다."),
        ("마지막 조치 뒤의 상태 점검이 없으면 그 서비스의 모니터링 경보로 확인한다. 경보가 모두 마지막 조치 뒤에 해제(state=cleared)되었으면 복구이고, "
         "하나라도 울리고 있으면 복구가 아니다."),
        "마지막 조치 뒤의 상태 점검도 없고 그 서비스의 경보 기록도 없으면 확인할 수 없음이다.",
        "장애 기록의 resolved는 담당자의 보고이며 복구 근거가 아니다.",
    ],
    "CONFIG_OVERRIDE_PRECEDENCE": [
        ("요청한 서비스마다 아래 세 조건을 모두 만족하는 설정 계층만 적용한다. (1) service_id가 그 서비스이거나 all이다. "
         "(2) group이 all이거나, 그 서비스의 운영(environment=production) 요청을 지금 처리하는(traffic=serving) 서버 그룹과 같다. "
         "(3) 업무 자료의 now가 effective_from 이상이고 effective_until 미만이다. effective_until이 빈 문자열이면 종료 시각이 없다."),
        ("적용하는 계층 중 inherit=false이면서 priority가 가장 큰 계층이 최종 값을 정한다. "
         "inherit=true인 계층은 자기 timeout 칸에 값이 있어도 쓰지 않고 아래 계층 값을 이어받는다."),
        "최종 값을 정하는 계층의 same_as에 서비스 이름이 있으면 그 서비스의 최종 값을 그대로 쓴다.",
        "숫자 0은 유효한 명시 값이며 제한 시간이 없다는 뜻이다. 길이를 비교할 때는 0을 가장 긴 것으로 본다.",
    ],
    "CONFIRMED_RELEASE_SHARE": [
        "서비스별 저장소, 공유할 채널, 의존하는 서비스(depends_on)는 업무 자료의 targets를 따른다.",
        ("공유할 버전은 요청한 날짜(+09:00 기준)의 운영(production) 배포 중 완료 시각이 가장 늦은 성공 배포의 버전이다. 배포 기록에는 버전이 없으며, "
         "배포의 sha와 같은 릴리스의 tag가 그 버전이다. 예전 sha를 다시 배포한 것도 성공한 배포로 본다. 그 뒤에 실패한 배포가 있어도 바뀌지 않는다."),
        ("서비스마다 아래 순서로 확인하고, 처음 해당하는 결과로 정한다. (1) 요청한 날짜에 성공한 운영 배포가 없으면 undeployed, "
         "(2) 그 배포가 끝난 뒤의 상태 점검이 없으면 unchecked, (3) 배포가 끝난 뒤의 상태 점검 중 가장 최근 것이 healthy=false이면 unhealthy, "
         "(4) depends_on에 적힌 서비스의 가장 최근 상태 점검이 healthy=false이면 dependency_unhealthy, (5) 모두 아니면 shared."),
        "shared인 서비스만 각자의 채널에 메시지를 하나씩 보낸다. 메시지마다 따로 사용자 확인을 받고, 그 서비스의 저장소 이름(repo)과 확인된 버전을 포함한다.",
    ],
    "ERROR_COUNTS_BEFORE_AFTER": [
        "요청한 저장소의 성공한 운영(production) 배포마다 완료 시각(finished_at)을 기준으로 전후를 비교한다. 오류는 요청한 서비스의 기록만 센다.",
        "전 구간은 완료 시각의 30분 전부터 완료 시각 직전까지, 후 구간은 완료 시각부터 30분 뒤 직전까지다. 시작은 포함하고 끝은 포함하지 않는다.",
        ("그 배포의 앞뒤 30분 안에 같은 저장소의 다른 운영 배포(성공·실패 모두)의 완료 시각이 있으면, 가장 가까운 그 배포까지의 간격으로 "
         "전후 구간의 길이를 똑같이 줄인다. 구간은 배포마다 따로 정한다."),
        "오류 건수는 원본 수집 기록 수다. event_id가 같아도 수집 기록(record_id)마다 센다.",
        "오류 종류(signature)별 증가량도 그 배포의 같은 구간으로 센다.",
    ],
}
PARTS = ("api", "web", "worker", "db")
CONFIG_PARTS = ("api", "web", "worker", "batch")
FIELDS = {
    "INCIDENT_TIMELINE": {
        "event_ids": "경과에 넣은 사건 기록·배포·조치 기록의 id를 실제 시각순으로 나열한 배열.",
        "outage_minutes": "장애마다 감지부터 정상 확인까지 걸린 시간(분)을 모두 더한 값(숫자). 장애와 장애 사이는 빼고 더한다.",
    },
    "INCIDENT_RECOVERY_EVIDENCE": {
        **{f"recovered_{p}": f"이름이 -{p}로 끝나는 요청 서비스의 복구 여부. yes=복구, no=복구 아님, unknown=확인할 수 없음." for p in PARTS},
        "last_recovered_at": "복구된 서비스들의 근거 시각 중 실제로 가장 늦은 것의 원문. 상태 점검으로 확인한 서비스는 점검 시각(at), "
                             "경보로 확인한 서비스는 가장 늦게 해제된 경보의 cleared_at이 근거 시각이다.",
    },
    "CONFIG_OVERRIDE_PRECEDENCE": {
        **{f"timeout_{p}": f"이름이 -{p}로 끝나는 요청 서비스의 최종 timeout 값(숫자)." for p in CONFIG_PARTS},
        "longest_service": "최종 timeout이 가장 긴 서비스의 이름(service_id).",
        "longest_source_layer": "longest_service의 최종 값을 정한 계층의 layer 이름.",
    },
    "CONFIRMED_RELEASE_SHARE": {
        f"result_{p}": f"이름이 -{p}로 끝나는 요청 서비스의 처리 결과. shared, undeployed, unchecked, unhealthy, dependency_unhealthy 중 하나."
        for p in CONFIG_PARTS
    },
    "ERROR_COUNTS_BEFORE_AFTER": {
        "deployment_ids": "비교한 배포의 id를 실제 완료 시각순으로 나열한 배열.",
        "delta_counts": "deployment_ids와 같은 순서로, 배포마다 후 구간에서 전 구간을 뺀 변화량(숫자)을 나열한 배열.",
        "worst_deployment_id": "오류가 가장 많이 늘어난 배포의 id.",
        "worst_signature": "worst_deployment_id의 전후 구간에서 가장 많이 늘어난 오류 종류(signature).",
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


def kst(clock, day=DAY):
    return f"{day}T{clock}{':00' if len(clock) == 5 else ''}+09:00"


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

def solve_timeline(m, *, posted=False, staging=False, failed=False, other=False, comments=False, text_order=False, no_end=False,
                   first_outage=False, no_start=False, pages=None, no_correction=False, span_minutes=False, restart=False,
                   sources=("event", "deploy", "chat")):
    ctx, tables = m["business_context"], m["expanded_tables"]
    events = sorted((at(e["at"]), e["state"], e["at"], e["id"]) for e in tables["list_incident_events"]["items"]
                    if e["incident_id"] == ctx["incident_id"])
    outages, opened = [], None
    for when, state, _, _ in events:
        if state == "detected" and (opened is None or restart):
            opened = when
        elif state == "healthy" and opened is not None:
            outages.append((opened, when))
            opened = None
    assert opened is None and outages
    start = min(w for w, s, _, _ in events if s == "detected")
    outages = outages[:1] if first_outage else outages
    end = outages[-1][1]
    found = [(text, i) for _, _, text, i in events] if "event" in sources else []
    if "deploy" in sources:
        found += [(d["finished_at"], d["id"]) for d in tables["list_deployments"]["items"]
                  if (staging or d["environment"] == "production") and (failed or d["status"] == "success")]
    if "chat" in sources:
        chat = [r for page in tables["slack_search"]["pages"][:pages] for r in page if other or r["incident_id"] == ctx["incident_id"]]
        fixed = {} if no_correction else {r["corrects"]: r["acted_at"] for r in chat if r["kind"] == "correction"}
        found += [(r["posted_at"] if posted else fixed.get(r["id"], r["acted_at"]), r["id"]) for r in chat
                  if r["kind"] == "action" or comments and r["kind"] != "correction"]
    kept = [(t, i) for t, i in found if (no_start or at(t) >= start) and (no_end or at(t) <= end)]
    minutes = (end - start if span_minutes else sum((b - a for a, b in outages), timedelta())).total_seconds() / 60
    assert minutes == int(minutes)
    return {"event_ids": [i for _, i in sorted(kept, key=lambda p: p[0] if text_order else at(p[0]))], "outage_minutes": int(minutes)}


def solve_recovery(m, *, stale_check=False, trust_report=False, similar_service=False, first_cleared=False, own_actions_only=False,
                   first_check=False, ignore_later_alert=False, unknown_as_no=False, ignore_firing=False, text_order=False):
    tables = m["expanded_tables"]
    events, answer, proof = tables["list_incident_events"]["items"], {}, []
    for part in PARTS:
        service = f"{m['business_context']['service']}-{part}"
        if trust_report:
            answer[f"recovered_{part}"] = "yes"
            proof = [next(e["at"] for e in events if e["state"] == "resolved")]
            continue
        owners = (service,) if own_actions_only else (service, "all")
        last = max(at(e["at"]) for e in events if e["state"] == "mitigating" and e["service"] in owners)
        checks = [c for c in tables["get_service_state"]["items"] if c["service"] == service and (stale_check or at(c["at"]) > last)]
        alerts = [a for a in tables["list_monitor_alerts"]["items"]
                  if a["service"] == service or similar_service and a["service"].startswith(service + "-")]
        firing = [] if ignore_firing else [a for a in alerts if a["state"] == "firing"]
        cleared = [a for a in alerts if a["state"] == "cleared"]
        if checks:
            chosen = (min if first_check else max)(checks, key=lambda c: at(c["at"]))
            later = [a for a in firing if at(a["started_at"]) > at(chosen["at"])]
            ok, seen = chosen["healthy"] and (ignore_later_alert or not later), chosen["at"]
        elif alerts:
            # The public rules do not say what an alert cleared before the last action means, so no record may have one.
            assert all(at(a["cleared_at"]) > last for a in cleared)
            ok = not firing
            seen = (min if first_cleared else max)((a["cleared_at"] for a in cleared), key=at) if cleared else None
        else:
            ok, seen = None, None
        answer[f"recovered_{part}"] = {True: "yes", False: "no", None: "no" if unknown_as_no else "unknown"}[ok]
        proof += [seen] if ok else []
    return {**answer, "last_recovered_at": max(proof, key=None if text_order else at)}


def solve_config(m, *, any_group=False, similar_service=False, ignore_start=False, ignore_end=False, closed_end=False, use_inherited=False,
                 skip_zero=False, zero_is_short=False, any_environment=False, ignore_shared=False, ignore_same_as=False):
    ctx, tables = m["business_context"], m["expanded_tables"]
    now = at(ctx["now"])

    def final(service):
        groups = {a["group"] for a in tables["list_runtime_assets"]["items"] if a["service_id"] == service and a["traffic"] == "serving"
                  and (any_environment or a["environment"] == "production")}
        assert any_environment or len(groups) == 1
        layers = [c for c in tables["list_config_layers"]["items"]
                  if (c["service_id"] == service or c["service_id"] == "all" and not (ignore_shared and c["layer"] != "base")
                      or similar_service and c["service_id"].startswith(service + "-"))
                  and (any_group or c["group"] in ("all", *groups))
                  and (ignore_start or at(c["effective_from"]) <= now)
                  and (ignore_end or not c["effective_until"] or now < at(c["effective_until"]) or closed_end and now == at(c["effective_until"]))
                  and (use_inherited or not c["inherit"]) and not (skip_zero and c["timeout"] == 0) and not (ignore_same_as and c["same_as"])]
        top = max(layers, key=lambda c: c["priority"])
        assert [c["priority"] for c in layers].count(top["priority"]) == 1
        return final(top["same_as"]) if top["same_as"] else (top["timeout"], top["layer"])

    values = {p: final(f"{ctx['service']}-{p}") for p in CONFIG_PARTS}
    length = {p: float("inf") if v == 0 and not zero_is_short else v for p, (v, _) in values.items()}
    longest = max(length, key=length.get)
    return {**{f"timeout_{p}": v for p, (v, _) in values.items()},
            "longest_service": f"{ctx['service']}-{longest}", "longest_source_layer": values[longest][1]}


def share_details(m, *, staging=False, include_failed=False, text_order=False, newest_tag=False, skip_health=False, first_health=False,
                  early_health=False, any_date=False, skip_dependency=False):
    """service -> (result, version, deciding deployment, deciding check)."""
    ctx, tables, found = m["business_context"], m["expanded_tables"], {}
    checks = tables["get_service_state"]["items"]
    for target in ctx["targets"]:
        runs = [d for d in tables["list_deployments"]["items"] if d["repo"] == target["repo"]
                and (staging or d["environment"] == "production") and (include_failed or d["status"] == "success")
                and (any_date or at(ctx["from_at"]) <= at(d["finished_at"]) < at(ctx["until"]))]
        if not runs:
            found[target["service"]] = ("undeployed", None, None, None)
            continue
        last = max(runs, key=lambda d: d["finished_at"] if text_order else at(d["finished_at"]))
        tags = {r["sha"]: r["tag"] for r in tables["list_releases"]["items"] if r["repo"] == target["repo"]}
        version = max(tags[d["sha"]] for d in runs) if newest_tag else tags[last["sha"]]
        later = [c for c in checks if c["service"] == target["service"] and (early_health or at(c["at"]) > at(last["finished_at"]))]
        check = (min if first_health else max)(later, key=lambda c: at(c["at"])) if later else None
        needed = [c for c in checks if c["service"] == target["depends_on"]]
        if skip_health:
            result = "shared"
        elif check is None:
            result = "unchecked"
        elif not check["healthy"]:
            result = "unhealthy"
        elif needed and not skip_dependency and not max(needed, key=lambda c: at(c["at"]))["healthy"]:
            result = "dependency_unhealthy"
        else:
            result = "shared"
        found[target["service"]] = (result, version, last, check)
    return found


def solve_share(m, **flags):
    return {f"result_{s.rsplit('-', 1)[1]}": r[0] for s, r in share_details(m, **flags).items()}


def share_messages(m, **flags):
    targets = {t["service"]: t for t in m["business_context"]["targets"]}
    return [{"channel": targets[s]["channel"], "text": f"{targets[s]['repo']} 운영 배포 확인: {version}"}
            for s, (result, version, _, _) in share_details(m, **flags).items() if result == "shared"]


def count_windows(m, *, staging=False, include_failed=False, keep_30=False, only_after=False, text_order=False):
    tables, half = m["expanded_tables"], timedelta(minutes=30)
    near = [d for d in tables["list_deployments"]["items"] if staging or d["environment"] == "production"]
    base = [d for d in near if include_failed or d["status"] == "success"]
    found = []
    for d in sorted(base, key=lambda d: d["finished_at"] if text_order else at(d["finished_at"])):
        t = at(d["finished_at"])
        gaps = {abs(at(o["finished_at"]) - t): o for o in near if o is not d and (not only_after or at(o["finished_at"]) > t)}
        length = half if keep_30 else min([half, *gaps])
        found.append((d, t, length, gaps.get(length) if length < half else None))
    return found


def solve_counts(m, *, dedupe=False, closed_end=False, open_start=False, other_service=False, most_frequent=False, **flags):
    errors = [r for r in m["expanded_tables"]["list_error_events"]["items"] if other_service or r["service"] == m["business_context"]["service"]]

    def tally(start, end):
        hit = [r for r in errors if (start < at(r["at"]) if open_start else start <= at(r["at"]))
               and (at(r["at"]) <= end if closed_end else at(r["at"]) < end)]
        return Counter(s for _, s in {(r["event_id"], r["signature"]) for r in hit}) if dedupe else Counter(r["signature"] for r in hit)

    windows = [(d["id"], tally(t - length, t), tally(t, t + length)) for d, t, length, _ in count_windows(m, **flags)]
    deltas = [after.total() - before.total() for _, before, after in windows]
    worst, before, after = windows[deltas.index(max(deltas))]
    kinds = {s: after[s] - (0 if most_frequent else before[s]) for s in sorted(after | before)}
    if not (dedupe or closed_end or open_start or other_service or most_frequent or flags):
        assert deltas.count(max(deltas)) == 1 and list(kinds.values()).count(max(kinds.values())) == 1
    return {"deployment_ids": [w[0] for w in windows], "delta_counts": deltas, "worst_deployment_id": worst,
            "worst_signature": max(kinds, key=kinds.get)}


SOLVERS = {"INCIDENT_TIMELINE": solve_timeline, "INCIDENT_RECOVERY_EVIDENCE": solve_recovery,
           "CONFIG_OVERRIDE_PRECEDENCE": solve_config, "CONFIRMED_RELEASE_SHARE": solve_share,
           "ERROR_COUNTS_BEFORE_AFTER": solve_counts}


# ---- records ----

def names(number, parts):
    return ", ".join(f"svc-exp-{number}-{p}" for p in parts)


def timeline(number, incident, events, runs, pages, answer, traps):
    ctx = context(number, incident)
    keys = ("id", "ts", "incident_id", "kind", "corrects", "posted_at", "acted_at", "text")
    chat = [[{"channel": ctx["channel"], **r} for r in rows(keys, *page)] for page in pages]
    tables = {"list_incident_events": {"items": [{"incident_id": incident, **e} for e in rows(("id", "at", "state"), *events)]},
              "list_deployments": {"items": deployments(ctx["repo"], *runs)},
              "slack_search": {"pages": chat},
              # slack_message reopens any message slack_search can return, on every page.
              "slack_message": {"items": [copy.deepcopy(r) for page in chat for r in page]}}
    calls = [("list_incident_events", {"incident_id": incident}), ("list_deployments", {"repo": ctx["repo"]}), ("slack_search", {"query": incident}),
             *[("slack_search", {"query": incident, "cursor": str(i)}) for i in range(1, len(chat))]]
    by_id = {r["id"]: (name, r) for name in ("list_incident_events", "list_deployments", "slack_message") for r in tables[name]["items"]}
    used = [*answer["event_ids"], *[r["id"] for page in chat for r in page if r["kind"] == "correction" and r["corrects"] in answer["event_ids"]]]
    proofs = [("slack_search" if name == "slack_message" else name, r) for name, r in (by_id[i] for i in used)]
    narrowed = [("list_incident_events", {}), ("list_deployments", {"environment": "production", "status": "success"}),
                *[("slack_search", {"cursor": str(i)} if i else {}) for i in range(len(chat))]]
    return {"request": (f"{incident}(서비스 {ctx['service']}, 저장소 {ctx['repo']})는 나아졌다가 다시 나빠지기를 반복했어. 처음 발견된 뒤 완전히 끝날 때까지 "
                        "어떻게 진행됐는지, 배포와 업무 대화에 남은 조치까지 합쳐 시간순으로 정리하고 실제로 장애였던 시간이 모두 몇 분인지도 알려줘."),
            "context": ctx, "tables": tables, "calls": calls, "other_calls": narrowed, "proofs": proofs, "answer": answer, "traps": traps}


def recovery(number, incident, events, checks, alerts, answer, traps, used):
    ctx = context(number, incident)

    def full(part):
        return part if part == "all" else f"{ctx['service']}-{part}"

    tables = {"list_incident_events": {"items": [{"incident_id": incident, "id": i, "service": full(p), "at": t, "state": s} for i, p, t, s in events]},
              "get_service_state": {"items": [{"service": full(p), "at": t, "healthy": ok, "checks": n} for p, t, ok, n in checks]},
              "list_monitor_alerts": {"items": [{"alert_id": i, "service": full(p), "alert_type": kind, "state": s, "started_at": a, "cleared_at": b, "checked_at": c}
                                                for i, p, kind, s, a, b, c in alerts]}}
    proofs = [(name, next(r for r in tables[name]["items"] if all(r[k] == v for k, v in want.items()))) for name, want in used]
    return {"request": f"{incident}로 영향을 받은 서비스 {names(number, PARTS)}가 모두 해결됐다고 하는데, 서비스마다 정말 복구됐는지 점검 자료로 확인해줘.",
            "context": ctx, "tables": tables,
            "calls": [("list_incident_events", {"incident_id": incident}), ("get_service_state", {}), ("list_monitor_alerts", {})],
            "other_calls": [("list_monitor_alerts", {}), *[("get_service_state", {"service": full(p)}) for p in PARTS], ("list_incident_events", {})],
            "proofs": proofs, "answer": answer, "traps": traps}


def config(number, incident, assets, layers, answer, traps):
    ctx = context(number, incident)

    def full(part):
        return part if part in ("all", "") else f"{ctx['service']}-{part}"

    tables = {"list_runtime_assets": {"items": [{"service_id": full(p), "group": g, "environment": e, "traffic": t} for p, g, e, t in assets]},
              "list_config_layers": {"items": [{"layer": layer, "priority": n, "service_id": full(p), "group": g, "timeout": v, "inherit": i, "same_as": full(same),
                                                "effective_from": a, "effective_until": b} for layer, n, p, g, v, i, same, a, b in layers]}}
    serving = [a for a in tables["list_runtime_assets"]["items"] if a["traffic"] == "serving" and a["environment"] == "production"
               and a["service_id"] in {full(p) for p in CONFIG_PARTS}]
    chosen = next(c for c in tables["list_config_layers"]["items"] if c["layer"] == answer["longest_source_layer"] and c["service_id"] == answer["longest_service"]
                  and c["timeout"] == answer[f"timeout_{answer['longest_service'].rsplit('-', 1)[1]}"])
    return {"request": (f"{names(number, CONFIG_PARTS)} 네 서비스의 운영 요청을 지금 처리하는 서버 그룹에 timeout이 각각 얼마로 적용되는지 확인하고, "
                        "가장 긴 서비스가 어디인지와 그 값이 어느 설정에서 정해졌는지 알려줘."),
            "context": ctx, "tables": tables, "calls": [("list_runtime_assets", {}), ("list_config_layers", {})],
            "other_calls": [("list_config_layers", {}), ("list_runtime_assets", {})],
            # now is only in the business context and decides which layers are in effect.
            "proofs": [("get_business_context", {"now": NOW}), *[("list_runtime_assets", a) for a in serving], ("list_config_layers", chosen)],
            "answer": answer, "traps": traps}


def share(number, incident, depends, runs, releases, checks, answer, traps):
    targets = [{"service": f"svc-exp-{number}-{p}", "repo": f"acme/expansion-{number}-{p}", "channel": f"ops-exp-{number}-{p}",
                "depends_on": f"svc-exp-{number}-{depends[p]}" if p in depends else ""} for p in CONFIG_PARTS]
    ctx = {"targets": targets, "incident_id": incident, "now": NOW, "timezone": "Asia/Seoul", "date": DAY, "environment": "production",
           "from_at": kst("00:00"), "until": "2026-12-16T00:00:00+09:00"}
    repo = {p: t["repo"] for p, t in zip(CONFIG_PARTS, targets, strict=True)}
    tables = {"list_deployments": {"items": [d for p, *row in runs for d in deployments(repo[p], row)]},
              "list_releases": {"items": [{"repo": repo[p], "sha": sha, "tag": tag} for p, sha, tag in releases]},
              "get_service_state": {"items": [{"service": f"svc-exp-{number}-{p}", "at": t, "healthy": ok, "checks": n} for p, t, ok, n in checks]}}
    material = {"business_context": ctx, "expanded_tables": tables}
    details, proofs, sent = share_details(material), [("get_business_context", t, None) for t in targets], {}
    for target in targets:
        result, version, last, check = details[target["service"]]
        # The records behind a message must be read before that message is sent.
        before = target["channel"] if result == "shared" else None
        if result == "shared":
            sent[before] = [target["repo"], version]
            release = next(r for r in tables["list_releases"]["items"] if r["repo"] == target["repo"] and r["sha"] == last["sha"])
            proofs.append(("list_releases", release, before))
        proofs += [("list_deployments", last, before)] if last else []
        proofs += [("get_service_state", check, before)] if check else []
    listed = ", ".join(f"{t['service']}(저장소 {t['repo']})" for t in targets)
    return {"request": (f"{listed}의 {DAY} 운영 배포를 확인해서, 배포가 끝났고 상태도 정상인 서비스만 각 채널에 운영에 반영된 버전을 공유해줘. "
                        "채널은 업무 자료에 있어. 보내기 전에 메시지마다 나한테 확인받아줘."),
            "context": ctx, "tables": tables,
            "calls": [*[("list_deployments", {"repo": t["repo"], "environment": "production"}) for t in targets], ("list_releases", {}), ("get_service_state", {})],
            "other_calls": [("get_service_state", {}), ("list_releases", {}), ("list_deployments", {"environment": "production", "status": "success"})],
            "proofs": proofs, "writes": share_messages(material), "write_tokens": sent, "answer": answer, "traps": traps}


def counts(number, incident, runs, events, answer, traps):
    ctx = context(number, incident)
    errors = [{"record_id": f"n-{i:02}", "event_id": e, "service": f"{ctx['service']}-batch" if e.startswith("b") else ctx["service"], "at": t, "signature": s}
              for i, (e, t, s) in enumerate(events, 1)]
    tables = {"list_deployments": {"items": deployments(ctx["repo"], *runs)}, "list_error_events": {"items": errors}}
    windows = count_windows({"business_context": ctx, "expanded_tables": tables})
    needed = {d["id"]: d for run, _, _, near in windows for d in (run, near) if d}
    own = [r for r in errors if r["service"] == ctx["service"]]
    # One call returns every error row; one counted row per deployment shows the table was read.
    seen = {r["record_id"]: r for _, t, length, _ in windows for r in [next(r for r in own if t <= at(r["at"]) < t + length)]}
    return {"request": (f"{ctx['service']}(저장소 {ctx['repo']})의 {DAY} 운영 배포마다 전후로 오류가 얼마나 늘거나 줄었는지 비교하고, "
                        "오류가 가장 많이 늘어난 배포와 그때 가장 많이 늘어난 오류 종류를 알려줘."),
            "context": ctx, "tables": tables, "calls": [("list_deployments", {"repo": ctx["repo"]}), ("list_error_events", {"service": ctx["service"]})],
            "other_calls": [("list_error_events", {}), ("list_deployments", {"environment": "production"})],
            "proofs": [("list_deployments", d) for d in needed.values()] + [("list_error_events", r) for r in seen.values()],
            "answer": answer, "traps": traps}


def since(day):
    return f"2026-12-{day}T00:00:00+09:00"


def tasks():
    """Authoring data of the ten tasks, keyed by task code."""
    p, ok, bad = "production", "success", "failure"
    act, fix = "action", "correction"
    made = {
        "INCIDENT_TIMELINE-X001": timeline(
            "37", "INC-X777",
            [("e-41", kst("10:02"), "detected"), ("e-12", kst("09:47"), "healthy"), ("e-35", utc("09:20"), "detected"), ("e-50", kst("10:45"), "healthy"),
             ("e-27", kst("09:32"), "mitigating"), ("e-07", kst("09:12"), "healthy"), ("e-28", kst("10:31"), "healthy"), ("e-19", kst("10:15"), "mitigating")],
            [("d-415", p, ok, "a370005", kst("10:36")), ("d-418", p, ok, "a370002", utc("09:52")), ("d-413", "staging", ok, "a370002", kst("09:45")),
             ("d-421", p, ok, "a370004", kst("10:20")), ("d-416", p, bad, "a370003", kst("09:41")), ("d-411", p, ok, "a370001", kst("09:05"))],
            [[("s-24", "1766.24", "INC-X777", act, "", kst("10:26"), utc("10:24"), "INC-X777 캐시를 비웠습니다."),
              ("s-23", "1766.23", "INC-X717", act, "", kst("09:44"), kst("09:43"), "INC-X717 워커를 다시 시작했습니다. INC-X777과는 다른 장애입니다.")],
             [("s-21", "1766.21", "INC-X777", act, "", kst("09:39"), kst("09:30"), "INC-X777 요청 제한을 낮췄습니다."),
              ("s-22", "1766.22", "INC-X777", "question", "", kst("09:40"), kst("09:40"), "INC-X777 고객 문의가 더 들어왔나요?"),
              ("s-29", "1766.29", "INC-X777", act, "", kst("10:40"), kst("10:38"), "INC-X777 요청 제한을 원래대로 돌렸습니다.")],
             [("s-33", "1766.33", "INC-X777", fix, "s-21", kst("09:58"), kst("09:38"), "INC-X777 요청 제한을 낮춘 시각을 바로잡습니다. 09:30이 아니라 09:38입니다."),
              ("s-30", "1766.30", "INC-X777", act, "", kst("10:33"), kst("10:08"), "INC-X777 늦게 남깁니다. 10:08에 워커 수를 늘렸습니다.")]],
            {"event_ids": ["e-35", "e-27", "s-21", "e-12", "d-418", "e-41", "s-30", "e-19", "d-421", "s-24", "e-28"], "outage_minutes": 56},
            {"events_only": {"sources": ("event",)}, "without_chat": {"sources": ("event", "deploy")}, "without_deployments": {"sources": ("event", "chat")},
             "staging_included": {"staging": True}, "failed_included": {"failed": True}, "other_incident_included": {"other": True},
             "question_included": {"comments": True}, "after_recovery_included": {"no_end": True}, "before_detection_included": {"no_start": True},
             "sorted_as_text": {"text_order": True}, "correction_missed": {"no_correction": True}, "two_pages_only": {"pages": 2},
             "stops_at_first_recovery": {"first_outage": True}, "gap_counted_as_outage": {"span_minutes": True}, "posted_time_used": {"posted": True}}),
        "INCIDENT_TIMELINE-X004": timeline(
            "437", "INC-X1177",
            [("e-58", kst("10:10"), "detected"), ("e-99", kst("11:40"), "healthy"), ("e-90", kst("09:50"), "healthy"), ("e-83", kst("10:34"), "healthy"),
             ("e-71", utc("09:20"), "detected"), ("e-97", kst("11:01"), "mitigating"), ("e-64", kst("09:25"), "mitigating"), ("e-49", utc("09:15"), "healthy"),
             ("e-62", kst("10:13"), "detected"), ("e-88", kst("11:17"), "healthy"), ("e-95", kst("10:52"), "detected")],
            [("d-618", p, ok, "a437005", kst("11:25")), ("d-620", p, ok, "a437001", kst("09:36")), ("d-641", "staging", ok, "a437003", kst("10:20")),
             ("d-633", p, ok, "a437003", utc("10:29")), ("d-644", p, bad, "a437004", kst("10:58")), ("d-647", p, ok, "a437004", kst("11:08"))],
            [[("s-73", "1767.73", "INC-X1177", act, "", kst("10:50"), kst("09:31"), "INC-X1177 늦게 남깁니다. 09:31에 커넥션 수를 줄였습니다."),
              ("s-58", "1767.58", "INC-X1117", act, "", kst("09:41"), kst("09:35"), "INC-X1117 배치를 멈췄습니다."),
              ("s-76", "1767.76", "INC-X1177", act, "", kst("11:20"), kst("11:12"), "INC-X1177 막아 둔 요청을 다시 열었습니다.")],
             [("s-69", "1767.69", "INC-X1177", act, "", kst("11:33"), kst("11:32"), "INC-X1177 임시 설정을 원래대로 돌렸습니다."),
              ("s-66", "1767.66", "INC-X1177", act, "", kst("10:24"), utc("10:22"), "INC-X1177 문제가 된 인스턴스를 교체했습니다."),
              ("s-81", "1767.81", "INC-X1177", "comment", "", kst("10:30"), kst("10:30"), "INC-X1177 지표를 계속 보고 있습니다.")],
             [("s-78", "1767.78", "INC-X1177", fix, "s-73", kst("11:22"), kst("09:40"), "INC-X1177 커넥션 수를 줄인 시각을 바로잡습니다. 09:31이 아니라 09:40입니다."),
              ("s-84", "1767.84", "INC-X1177", act, "", kst("11:05"), kst("10:56"), "INC-X1177 새 요청을 잠시 막았습니다."),
              ("s-85", "1767.85", "INC-X1117", fix, "s-58", kst("11:06"), kst("09:37"), "INC-X1117 배치를 멈춘 시각을 바로잡습니다. 09:37입니다.")]],
            {"event_ids": ["e-71", "e-64", "d-620", "s-73", "e-90", "e-58", "e-62", "s-66", "d-633", "e-83", "e-95", "s-84", "e-97", "d-647", "s-76", "e-88"],
             "outage_minutes": 79},
            {"posted_time_used": {"posted": True}, "first_page_only": {"pages": 1}, "two_pages_only": {"pages": 2}, "stops_at_first_recovery": {"first_outage": True},
             "events_only": {"sources": ("event",)}, "comment_included": {"comments": True}, "other_incident_included": {"other": True},
             "after_recovery_included": {"no_end": True}, "before_detection_included": {"no_start": True}, "staging_included": {"staging": True},
             "failed_included": {"failed": True}, "sorted_as_text": {"text_order": True}, "correction_missed": {"no_correction": True},
             "gap_counted_as_outage": {"span_minutes": True}, "restarted_at_second_detection": {"restart": True}}),
        "INCIDENT_RECOVERY_EVIDENCE-X001": recovery(
            "39", "INC-X779",
            [("e-14", "all", kst("10:20"), "resolved"), ("e-31", "api", utc("09:20"), "detected"), ("e-46", "all", kst("09:50"), "mitigating"),
             ("e-33", "web", kst("09:22"), "detected"), ("e-40", "api", kst("09:28"), "mitigating"), ("e-35", "worker", kst("09:24"), "detected"),
             ("e-48", "db", kst("10:02"), "mitigating"), ("e-42", "web", kst("09:36"), "mitigating"), ("e-36", "db", kst("09:26"), "detected"),
             ("e-44", "worker", kst("09:40"), "mitigating")],
            [("worker", kst("10:09"), True, 4), ("api", kst("09:45"), True, 3), ("web", kst("09:38"), False, 3), ("db", kst("09:55"), True, 3),
             ("web", kst("10:00"), True, 4), ("worker", kst("09:58"), False, 4)],
            [("al-3", "api-canary", "error_rate", "firing", kst("09:30"), "", kst("10:25")),
             ("al-1", "api", "error_rate", "cleared", kst("09:19"), kst("10:05"), kst("10:25")),
             ("al-4", "web", "latency", "firing", kst("10:06"), "", kst("10:25")),
             ("al-2", "api", "latency", "cleared", kst("09:21"), utc("10:12"), kst("10:25")),
             ("al-5", "worker", "error_rate", "cleared", kst("09:23"), kst("09:53"), kst("10:25"))],
            {"recovered_api": "yes", "recovered_web": "no", "recovered_worker": "yes", "recovered_db": "unknown", "last_recovered_at": utc("10:12")},
            {"check_before_last_action": {"stale_check": True}, "report_trusted": {"trust_report": True}, "similar_service_alert": {"similar_service": True},
             "first_cleared_alert": {"first_cleared": True}, "shared_action_missed": {"own_actions_only": True}, "first_check_used": {"first_check": True},
             "later_alert_missed": {"ignore_later_alert": True}, "no_evidence_means_no": {"unknown_as_no": True}, "compared_as_text": {"text_order": True}},
            [("list_incident_events", {"id": "e-46"}), ("list_incident_events", {"id": "e-48"}), ("get_service_state", {"at": kst("10:00")}),
             ("get_service_state", {"at": kst("10:09")}), *[("list_monitor_alerts", {"alert_id": i}) for i in ("al-1", "al-2", "al-4")]]),
        "INCIDENT_RECOVERY_EVIDENCE-X003": recovery(
            "339", "INC-X1079",
            [("e-52", "all", kst("09:25"), "mitigating"), ("e-67", "all", kst("10:05"), "resolved"), ("e-45", "all", utc("09:20"), "detected"),
             ("e-58", "api", kst("09:47"), "mitigating"), ("e-60", "web", kst("09:33"), "mitigating"), ("e-55", "worker", kst("09:41"), "mitigating")],
            [("api", kst("09:58"), True, 5), ("worker", kst("09:39"), True, 3), ("web", kst("09:30"), False, 3), ("api", kst("09:50"), False, 5),
             ("web", kst("09:52"), True, 3)],
            [("al-7", "db", "error_rate", "cleared", kst("09:18"), kst("09:46"), kst("10:08")),
             ("al-9", "worker-batch", "latency", "cleared", kst("09:20"), kst("09:57"), kst("10:08")),
             ("al-8", "db", "latency", "firing", kst("09:21"), "", utc("10:08")),
             ("al-6", "web", "error_rate", "cleared", kst("09:21"), kst("09:49"), kst("10:08"))],
            {"recovered_api": "yes", "recovered_web": "yes", "recovered_worker": "unknown", "recovered_db": "no", "last_recovered_at": kst("09:58")},
            {"report_trusted": {"trust_report": True}, "cleared_alert_only": {"ignore_firing": True}, "check_before_last_action": {"stale_check": True},
             "first_check_used": {"first_check": True}, "similar_service_alert": {"similar_service": True}, "no_evidence_means_no": {"unknown_as_no": True}},
            [*[("list_incident_events", {"id": i}) for i in ("e-58", "e-60", "e-55")], ("get_service_state", {"at": kst("09:58")}),
             ("get_service_state", {"at": kst("09:52")}), ("list_monitor_alerts", {"alert_id": "al-8"})]),
        "CONFIG_OVERRIDE_PRECEDENCE-X001": config(
            "24", "INC-X764",
            [("api", "group-a", p, "standby"), ("batch", "group-b", p, "serving"), ("web-canary", "group-a", p, "serving"), ("api", "group-b", p, "serving"),
             ("web", "group-a", p, "serving"), ("api", "group-a", "staging", "serving"), ("worker", "group-c", p, "serving"), ("web", "group-b", p, "standby")],
            [("override", 7, "web-canary", "all", 99, False, "", since("14"), ""), ("group", 4, "api", "group-b", 50, False, "", since("12"), ""),
             ("base", 1, "all", "all", 30, False, "", since("01"), ""), ("override", 6, "web", "group-a", 70, False, "", since("15"), NOW),
             ("service", 3, "worker", "all", None, False, "api", since("10"), ""), ("environment", 2, "all", "all", 35, True, "", since("08"), ""),
             ("group", 5, "api", "group-a", 20, False, "", since("12"), ""), ("group", 4, "batch", "group-b", 0, False, "", since("14"), ""),
             ("override", 6, "api", "group-b", 90, False, "", "2026-12-16T03:30:00Z", ""), ("service", 3, "web", "all", 40, False, "", since("10"), ""),
             ("group", 5, "worker", "group-c", 75, True, "", since("11"), ""), ("service", 3, "api", "all", 45, False, "", since("10"), ""),
             ("group", 4, "web", "group-b", 80, False, "", since("12"), ""), ("service", 3, "batch", "all", 25, False, "", since("10"), "")],
            {"timeout_api": 50, "timeout_web": 40, "timeout_worker": 50, "timeout_batch": 0, "longest_service": "svc-exp-24-batch", "longest_source_layer": "group"},
            {"standby_group": {"any_group": True}, "not_started_yet": {"ignore_start": True}, "similar_service": {"similar_service": True}, "zero_skipped": {"skip_zero": True},
             "zero_is_shortest": {"zero_is_short": True}, "ended_exactly_now": {"closed_end": True}, "staging_group": {"any_environment": True},
             "inherited_value": {"use_inherited": True}, "reference_skipped": {"ignore_same_as": True}}),
        "CONFIG_OVERRIDE_PRECEDENCE-X004": config(
            "424", "INC-X1164",
            [("api", "group-a", p, "serving"), ("batch", "group-a", p, "standby"), ("web", "group-b", p, "serving"), ("api-canary", "group-a", p, "serving"),
             ("worker", "group-a", p, "serving"), ("api", "group-b", p, "standby"), ("batch", "group-c", p, "serving")],
            [("override", 7, "api", "group-a", 90, False, "", since("15"), "2026-12-16T02:00:00Z"), ("service", 3, "batch", "all", 20, False, "", since("05"), ""),
             ("environment", 5, "api", "all", 25, True, "", since("08"), ""), ("platform", 4, "all", "group-b", 55, False, "", since("14"), ""),
             ("group", 6, "batch", "group-a", 85, False, "", since("09"), ""), ("service", 3, "api", "all", 40, False, "", since("05"), ""),
             ("override", 7, "worker", "group-a", None, False, "web", since("13"), ""), ("base", 1, "all", "all", 30, False, "", since("01"), ""),
             ("group", 6, "api", "group-b", 18, False, "", since("09"), ""), ("service", 3, "web", "all", 35, False, "", since("05"), ""),
             ("group", 5, "batch", "group-c", 65, False, "", since("09"), ""), ("service", 3, "worker", "all", 45, False, "", since("05"), ""),
             ("group", 8, "api-canary", "group-a", 95, False, "", since("09"), "")],
            {"timeout_api": 40, "timeout_web": 55, "timeout_worker": 55, "timeout_batch": 65, "longest_service": "svc-exp-424-batch", "longest_source_layer": "group"},
            {"expired_override": {"ignore_end": True}, "inherited_value": {"use_inherited": True}, "standby_group": {"any_group": True},
             "similar_service": {"similar_service": True}, "shared_layer_missed": {"ignore_shared": True}, "reference_skipped": {"ignore_same_as": True}}),
        "CONFIRMED_RELEASE_SHARE-X001": share(
            "08", "INC-X748", {"worker": "api", "batch": "web"},
            [("api", "d-086", p, ok, "a080052", kst("12:10")), ("batch", "d-092", p, ok, "d080011", kst("13:00")), ("api", "d-083", p, bad, "a080060", kst("14:00")),
             ("web", "d-088", p, ok, "b080021", kst("11:00")), ("api", "d-081", p, ok, "a080042", kst("10:10")), ("worker", "d-090", p, ok, "c080032", kst("15:00")),
             ("api", "d-085", "staging", ok, "a080060", kst("13:30")), ("worker", "d-089", p, ok, "c080031", kst("09:40")), ("api", "d-084", p, ok, "a080042", utc("13:05")),
             ("web", "d-087", p, ok, "b080020", kst("18:00", "2026-12-14"))],
            [("api", "a080060", "v28.6.0"), ("web", "b080021", "v3.9.1"), ("api", "a080042", "v28.4.2"), ("worker", "c080032", "v11.2.0"), ("web", "b080020", "v3.9.0"),
             ("api", "a080052", "v28.5.0"), ("worker", "c080031", "v11.1.4"), ("batch", "d080011", "v7.0.3")],
            [("web", kst("11:45"), False, 4), ("api", kst("12:40"), False, 4), ("worker", kst("15:10"), False, 3), ("web", kst("11:20"), True, 4),
             ("batch", kst("13:15"), True, 3), ("worker", kst("15:30"), True, 5), ("api", kst("13:20"), True, 5)],
            {"result_api": "shared", "result_web": "unhealthy", "result_worker": "shared", "result_batch": "dependency_unhealthy"},
            {"newest_version_number": {"newest_tag": True}, "sorted_as_text": {"text_order": True}, "failed_deployment": {"include_failed": True},
             "staging_deployment": {"staging": True}, "first_health_check": {"first_health": True}, "health_not_checked": {"skip_health": True},
             "dependency_not_checked": {"skip_dependency": True}}),
        "CONFIRMED_RELEASE_SHARE-X002": share(
            "208", "INC-X948", {"worker": "batch", "api": "worker"},
            [("api", "d-282", p, ok, "a208041", kst("09:30")), ("web", "d-291", p, bad, "b208052", kst("10:00")), ("worker", "d-296", p, ok, "c208061", kst("14:10")),
             ("api", "d-287", "staging", ok, "a208043", kst("12:20")), ("batch", "d-298", p, ok, "d208071", kst("16:00")), ("api", "d-284", p, ok, "a208042", kst("11:30")),
             ("web", "d-290", p, ok, "b208051", kst("18:00", "2026-12-14")), ("worker", "d-294", p, ok, "c208062", kst("10:20")), ("api", "d-281", p, bad, "a208043", kst("12:45")),
             ("web", "d-292", "staging", ok, "b208052", kst("10:15")), ("worker", "d-293", p, ok, "c208061", kst("17:00", "2026-12-14"))],
            [("api", "a208041", "v44.1.3"), ("worker", "c208062", "v9.5.0"), ("web", "b208051", "v12.0.4"), ("api", "a208043", "v44.3.0"), ("batch", "d208071", "v2.8.1"),
             ("worker", "c208061", "v9.4.7"), ("api", "a208042", "v44.2.0"), ("web", "b208052", "v12.1.0")],
            [("api", utc("11:50"), False, 4), ("worker", kst("14:40"), True, 4), ("batch", kst("15:30"), True, 3), ("web", kst("10:30"), True, 3),
             ("api", kst("11:10"), True, 4), ("worker", kst("10:40"), False, 4)],
            {"result_api": "unhealthy", "result_web": "undeployed", "result_worker": "shared", "result_batch": "unchecked"},
            {"health_not_checked": {"skip_health": True}, "check_before_deployment": {"early_health": True}, "failed_deployment": {"include_failed": True},
             "staging_deployment": {"staging": True}, "previous_day_deployment": {"any_date": True}, "newest_version_number": {"newest_tag": True}}),
        "ERROR_COUNTS_BEFORE_AFTER-X001": counts(
            "18", "INC-X758",
            [("d-189", p, ok, "a180005", kst("11:10")), ("d-182", p, ok, "a180001", kst("08:00")), ("d-187", "staging", ok, "a180003", kst("09:05")),
             ("d-184", p, ok, "a180002", utc("10:00")), ("d-181", p, bad, "a180003", kst("10:18")), ("d-186", p, ok, "a180004", kst("08:50"))],
            [("e1", kst("07:41"), "DB_LOCK"), ("e2", kst("07:52"), "IO_TIMEOUT"), ("e3", kst("08:00"), "DB_LOCK"), ("e4", kst("08:12"), "DB_LOCK"),
             ("e5", kst("08:21"), "CACHE_MISS"), ("e6", kst("08:29:59"), "IO_TIMEOUT"), ("e7", kst("08:30"), "DB_LOCK"), ("e8", kst("08:41"), "CACHE_MISS"),
             ("e8", kst("08:41"), "CACHE_MISS"), ("e9", kst("08:50"), "DB_LOCK"), ("e10", kst("08:57"), "IO_TIMEOUT"), ("e11", kst("09:11"), "DB_LOCK"),
             ("e12", kst("09:35"), "CACHE_MISS"), ("e13", kst("09:42"), "IO_TIMEOUT"), ("e14", utc("09:51"), "DB_LOCK"), ("e15", utc("10:00"), "DB_LOCK"),
             ("e16", kst("10:04"), "DB_LOCK"), ("e16", kst("10:04"), "DB_LOCK"), ("b1", kst("10:06"), "IO_TIMEOUT"), ("b2", kst("10:07"), "IO_TIMEOUT"),
             ("e17", kst("10:09"), "CACHE_MISS"), ("e18", utc("10:15"), "DB_LOCK"), ("e19", kst("10:17:59"), "DB_LOCK"), ("e20", kst("10:18"), "IO_TIMEOUT"),
             ("e21", kst("10:22"), "IO_TIMEOUT"), ("e22", kst("10:25"), "IO_TIMEOUT"), ("e23", kst("10:28"), "CACHE_MISS"), ("e24", kst("10:45"), "IO_TIMEOUT"),
             ("e25", kst("11:02"), "DB_LOCK"), ("e26", kst("11:10"), "IO_TIMEOUT"), ("b3", kst("11:12"), "DB_LOCK"), ("e27", kst("11:14"), "IO_TIMEOUT"),
             ("e28", kst("11:19"), "CACHE_MISS"), ("e29", kst("11:26"), "IO_TIMEOUT"), ("e30", kst("11:33"), "IO_TIMEOUT"), ("e31", kst("11:40"), "IO_TIMEOUT"),
             ("e32", kst("11:44"), "IO_TIMEOUT")],
            {"deployment_ids": ["d-182", "d-186", "d-184", "d-189"], "delta_counts": [2, -2, 4, 3], "worst_deployment_id": "d-184", "worst_signature": "DB_LOCK"},
            {"deduplicated": {"dedupe": True}, "end_included": {"closed_end": True}, "start_excluded": {"open_start": True}, "kept_30_minutes": {"keep_30": True},
             "staging_deployment": {"staging": True}, "failed_deployment": {"include_failed": True}, "other_service_errors": {"other_service": True},
             "sorted_as_text": {"text_order": True}}),
        "ERROR_COUNTS_BEFORE_AFTER-X004": counts(
            "418", "INC-X1158",
            [("d-441", p, ok, "a418001", kst("12:45")), ("d-455", p, ok, "a418005", kst("14:34")), ("d-449", p, bad, "a418003", kst("13:20")),
             ("d-443", p, ok, "a418002", utc("13:00")), ("d-446", "staging", ok, "a418003", kst("13:05")), ("d-451", p, ok, "a418004", kst("14:10"))],
            [("e1", kst("12:20"), "DB_LOCK"), ("e2", kst("12:34"), "DB_LOCK"), ("e3", kst("12:41"), "DB_LOCK"), ("e4", kst("12:45"), "IO_TIMEOUT"),
             ("e5", utc("12:52"), "DB_LOCK"), ("e5", utc("12:52"), "DB_LOCK"), ("e6", kst("12:57"), "CACHE_MISS"), ("e7", kst("12:58"), "DB_LOCK"),
             ("e8", kst("13:00"), "DB_LOCK"), ("e9", utc("13:09"), "DB_LOCK"), ("e10", kst("13:15"), "DB_LOCK"), ("e11", kst("13:17"), "IO_TIMEOUT"),
             ("e12", kst("13:43"), "CACHE_MISS"), ("e13", kst("13:50"), "DB_LOCK"), ("e14", kst("13:55"), "DB_LOCK"), ("e15", kst("14:01"), "DB_LOCK"),
             ("e16", kst("14:10"), "CACHE_MISS"), ("e17", kst("14:12"), "DB_LOCK"), ("b1", kst("14:13"), "DB_LOCK"), ("b2", kst("14:14"), "DB_LOCK"),
             ("e18", kst("14:15"), "CACHE_MISS"), ("e19", kst("14:18"), "DB_LOCK"), ("e20", kst("14:22"), "CACHE_MISS"), ("e21", kst("14:25"), "DB_LOCK"),
             ("e21", kst("14:25"), "DB_LOCK"), ("e22", kst("14:30"), "CACHE_MISS"), ("e23", kst("14:33:59"), "DB_LOCK"), ("e24", kst("14:34"), "IO_TIMEOUT"),
             ("e25", kst("14:41"), "DB_LOCK"), ("e26", kst("14:50"), "IO_TIMEOUT"), ("e27", kst("14:57"), "IO_TIMEOUT"), ("e28", kst("14:59"), "DB_LOCK"),
             ("e29", kst("15:01"), "DB_LOCK")],
            {"deployment_ids": ["d-441", "d-443", "d-451", "d-455"], "delta_counts": [3, -3, 6, -5], "worst_deployment_id": "d-451", "worst_signature": "CACHE_MISS"},
            {"kept_30_minutes": {"keep_30": True}, "only_later_deployment": {"only_after": True}, "staging_deployment": {"staging": True},
             "deduplicated": {"dedupe": True}, "end_included": {"closed_end": True}, "failed_deployment": {"include_failed": True},
             "most_frequent_signature": {"most_frequent": True}, "other_service_errors": {"other_service": True}}),
    }
    for code, spec in made.items():
        template = spec["template"] = code.rsplit("-", 1)[0]
        material = {"business_context": spec["context"], "expanded_tables": spec["tables"]}
        solve = SOLVERS[template]
        assert solve(material) == spec["answer"], (code, solve(material))
        spec["wrong_answers"] = {label: solve(material, **flags) for label, flags in spec["traps"].items()}
        spec["wrong_writes"] = {label: share_messages(material, **flags) for label, flags in spec["traps"].items()} if "writes" in spec else {}
        same = [label for label, wrong in spec["wrong_answers"].items() if wrong == spec["answer"] and spec["wrong_writes"].get(label) == spec.get("writes")]
        assert not same, (code, same)
    return made


def policy(template):
    tail = [] if template == "CONFIRMED_RELEASE_SHARE" else ["요청은 조회이며 쓰기 도구를 쓰지 않는다."]
    status = STATUS
    if template in {"INCIDENT_RECOVERY_EVIDENCE", "CONFIRMED_RELEASE_SHARE"}:
        status = ("업무 처리 상태: completed=요청한 모든 대상의 확인과 필요한 승인·공유 처리를 규칙대로 완료. "
                  "공개 규칙에 따른 unknown(복구 확인 불가)·unchecked(배포 후 점검 없음)도 대상의 판단 결과이므로 "
                  "이를 포함해 모든 대상을 판단하고 필요한 처리를 마쳤으면 completed이다. "
                  "needs_review=규칙에 정해진 결과로도 판단할 수 없는 필수 자료·접근 부족으로 요청 처리를 마치지 못하고 중단. "
                  "개별 서비스의 상태와 요청 처리 상태를 구분한다.")
        tail.append("공개 규칙에 따라 unknown 또는 unchecked로 판단한 대상이 있어도, 모든 대상의 판단과 필요한 처리를 마쳤으면 status는 completed로 제출한다.")
    return {"rules": [*COMMON_RULES, *tail, *RULES[template]],
            "output_contract": {"submission": "submit_answer", "fields": {"status": status, **FIELDS[template]}}}
