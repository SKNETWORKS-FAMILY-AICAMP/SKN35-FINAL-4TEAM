"""Last difficulty revision: two dev counting tasks, four deployment targets each (12/20)."""

import copy
from collections import Counter

from pack350_harder_tasks import at, count_windows, kst, policy, tasks

CODES = ("ERROR_COUNTS_BEFORE_AFTER-X001", "ERROR_COUNTS_BEFORE_AFTER-X004")
EXCLUSION_RULES = [
    "변경 일정(list_change_events)에서 kind=validation_traffic이고 service_id가 요청 서비스와 정확히 같으며 environment=production, approved=true인 구간만 검증 트래픽 제외 구간으로 쓴다. 미승인·시험 환경·다른 서비스의 구간은 적용하지 않는다.",
    "검증 구간은 start_at 이상 end_at 미만이다. 배포별 비교 구간을 먼저 정한 뒤, 그 안에서 검증 구간에 속하는 오류 기록을 제외한다. 겹친 검증 구간에 속해도 같은 수집 기록은 한 번만 제외한다. 제외한 시간만큼 비교 구간을 늘리거나 다른 시간의 오류로 보충하지 않는다.",
    "같은 오류 기록이 서로 다른 배포의 비교 구간에 속하면 각 배포에서 따로 센다. 같은 event_id라도 record_id가 다르면 별도 수집 기록으로 센다. 변화량이 같으면 실제 완료 시각이 빠른 배포를 고르고, 오류 종류별 증가량이 같으면 signature 사전순으로 고른다.",
]


def final_policy():
    rules = copy.deepcopy(policy("ERROR_COUNTS_BEFORE_AFTER"))
    rules["rules"] += EXCLUSION_RULES
    return rules


def exclusions(material, *, include_unapproved=False, include_staging_exclusion=False, include_other_exclusion_service=False):
    service = material["business_context"]["service"]
    return [r for r in material["expanded_tables"]["list_change_events"]["items"]
            if r["kind"] == "validation_traffic" and (include_other_exclusion_service or r["service_id"] == service)
            and (include_staging_exclusion or r["environment"] == "production")
            and (include_unapproved or r["approved"] is True)]


def solve(material, *, ignore_exclusions=False, exclusion_end_included=False, only_first_exclusion=False,
          double_subtract=False, dedupe=False, closed_end=False, open_start=False, other_service=False,
          most_frequent=False, include_unapproved=False, include_staging_exclusion=False,
          include_other_exclusion_service=False, **flags):
    intervals = exclusions(material, include_unapproved=include_unapproved,
                           include_staging_exclusion=include_staging_exclusion,
                           include_other_exclusion_service=include_other_exclusion_service)
    if ignore_exclusions:
        intervals = []
    if only_first_exclusion:
        intervals = intervals[:1]
    errors = [r for r in material["expanded_tables"]["list_error_events"]["items"]
              if other_service or r["service"] == material["business_context"]["service"]]

    def tally(start, end):
        answer, seen = Counter(), set()
        for r in errors:
            time = at(r["at"])
            if not ((start < time if open_start else start <= time) and (time <= end if closed_end else time < end)):
                continue
            hits = sum(at(v["start_at"]) <= time and (time <= at(v["end_at"]) if exclusion_end_included else time < at(v["end_at"]))
                       for v in intervals)
            weight = 1 - hits if double_subtract else int(hits == 0)
            identity = (r["event_id"], r["signature"])
            if dedupe and identity in seen:
                continue
            if weight:
                seen.add(identity)
                answer[r["signature"]] += weight
        return answer

    windows = [(d["id"], tally(t - length, t), tally(t, t + length)) for d, t, length, _ in count_windows(material, **flags)]
    deltas = [b.total() - a.total() for _, a, b in windows]
    worst, before, after = windows[deltas.index(max(deltas))]
    scores = {s: after[s] - (0 if most_frequent else before[s]) for s in sorted(after.keys() | before.keys())}
    return {"deployment_ids": [w[0] for w in windows], "delta_counts": deltas,
            "worst_deployment_id": worst, "worst_signature": max(scores, key=scores.get)}


def specs():
    base = tasks()
    intervals = {
        CODES[0]: [("07:41", "08:12"), ("08:41", "08:57"), ("08:45", "09:00"),
                   ("09:51", "10:04"), ("10:02", "10:06"), ("11:14", "11:26")],
        CODES[1]: [("12:34", "12:45"), ("12:41", "12:52"), ("13:00", "13:09"), ("13:05", "13:15"),
                   ("13:55", "14:10"), ("14:12", "14:18"), ("14:15", "14:18"), ("14:41", "14:50")],
    }
    answers = {
        CODES[0]: {"deployment_ids": ["d-182", "d-186", "d-184", "d-189"], "delta_counts": [5, -2, 2, 1],
                   "worst_deployment_id": "d-182", "worst_signature": "CACHE_MISS"},
        CODES[1]: {"deployment_ids": ["d-441", "d-443", "d-451", "d-455"], "delta_counts": [4, -4, 6, -4],
                   "worst_deployment_id": "d-451", "worst_signature": "CACHE_MISS"},
    }
    made = {}
    for code in CODES:
        spec = copy.deepcopy(base[code])
        service = spec["context"]["service"]
        records = [{"change_id": f"v-{i}", "service_id": service, "environment": "production", "kind": "validation_traffic",
                    "approved": True, "start_at": kst(start), "end_at": kst(end)}
                   for i, (start, end) in enumerate(intervals[code], 1)]
        first, last = intervals[code][0][0], intervals[code][-1][1]
        records += [{**records[0], "change_id": "v-unapproved", "approved": False, "start_at": kst(first), "end_at": kst(last)},
                    {**records[0], "change_id": "v-staging", "environment": "staging", "start_at": kst(first), "end_at": kst(last)},
                    {**records[0], "change_id": "v-other", "service_id": service + "-canary", "start_at": kst(first), "end_at": kst(last)}]
        spec["tables"]["list_change_events"] = {"items": records}
        if code == CODES[0]:
            spec["tables"]["list_error_events"]["items"] += [
                {"record_id": f"n-final-{i}", "event_id": "e-final-boundary", "service": service,
                 "at": kst("08:12"), "signature": "CACHE_MISS"} for i in (1, 2)]
        else:
            spec["tables"]["list_error_events"]["items"].append(
                {"record_id": "n-other-final", "event_id": "b-final", "service": service + "-batch",
                 "at": kst("14:10"), "signature": "DB_LOCK"})
        spec["request"] += " 승인된 검증 트래픽 구간의 오류는 제외하고 비교해줘. 검증 구간은 변경 일정 자료에서 확인해줘."
        spec["calls"].append(("list_change_events", {}))
        spec["other_calls"].insert(0, ("list_change_events", {}))
        spec["proofs"] += [("list_change_events", r) for r in records if r["approved"] and r["environment"] == "production" and r["service_id"] == service]
        spec["answer"] = answers[code]
        spec["traps"].update({
            "ignored_exclusions": {"ignore_exclusions": True}, "only_first_exclusion": {"only_first_exclusion": True},
            "exclusion_end_included": {"exclusion_end_included": True}, "overlap_subtracted_twice": {"double_subtract": True},
            "unapproved_exclusion": {"include_unapproved": True}, "staging_exclusion": {"include_staging_exclusion": True},
            "other_service_exclusion": {"include_other_exclusion_service": True},
        })
        material = {"business_context": spec["context"], "expanded_tables": spec["tables"]}
        assert solve(material) == answers[code], (code, solve(material))
        spec["wrong_answers"] = {label: solve(material, **flags) for label, flags in spec["traps"].items()}
        assert all(w != spec["answer"] for w in spec["wrong_answers"].values()), (code, [k for k, w in spec["wrong_answers"].items() if w == spec["answer"]])
        made[code] = spec
    return made
