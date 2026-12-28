"""② 문항에서 부른 이름과 조회 결과의 이름이 다를 때, 둘을 잇는 기록을 찾아 판정기에 주는 보조표.

문항과 실행 기록만 봅니다. 팩에만 있는 짝은 에이전트가 보지 않은 사실이라 쓰지 않습니다(①② 12/20).
"""

import json
import re

NONE = "없음"
# 글자로 시작하고 - 나 / 로 이어진 영문 이름. 뒤에 한글 조사가 붙어도 찾고, 날짜·버전·커밋·실행 번호(r1)는 찾지 않음
_NAME = r"[A-Za-z][A-Za-z0-9]*(?:[-/][A-Za-z0-9._]*[A-Za-z0-9])+"
_IN_TEXT = re.compile(rf"(?<![A-Za-z0-9._/-]){_NAME}(?![A-Za-z0-9/-])")
_WHOLE = re.compile(_NAME)
# 대상을 좁힌 것으로 보지 않는 인자: 환경·상태·기간·쪽 넘김
_WIDE = re.compile(r"environment|env|status|state|timezone|limit|cursor|page.*|from.*|to|until.*|since.*|start.*|end.*|before.*|after.*|date|day")
_AGENT_TEXT = {"request_user_confirmation", "submit_answer"}
# 어느 서비스·저장소의 기록인지 적는 칸. 백업 묶음·메시지·장애 번호처럼 대상의 이름이 아닌 값은 견주지 않음
_TARGET_FIELDS = {"repo", "repository", "service", "service_id", "service_name", "app", "application", "project"}


def _strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


def _records(value, listed=False):
    """(기록 하나의 칸과 값, 목록의 한 줄인지). 안쪽 기록은 따로 셉니다."""
    if isinstance(value, dict):
        fields = {}
        for key, item in value.items():
            texts = [item] if isinstance(item, str) else [x for x in item if isinstance(x, str)] if isinstance(item, list) else []
            if texts:
                fields[key] = texts
            yield from _records(item, listed)
        if fields:
            yield fields, listed
    elif isinstance(value, list):
        for item in value:
            yield from _records(item, True)


def _names(fields):
    return {key: sorted({x for x in texts if _WHOLE.fullmatch(x)}) for key, texts in fields.items()
            if any(_WHOLE.fullmatch(x) for x in texts)}


def _merge(total, names):
    for key, values in names.items():
        total[key] = sorted({*total.get(key, []), *values})


def _lookups(trace):
    """조회 호출만. 사용자 확인·쓰기와, 쓴 글이 되돌아온 기록은 에이전트가 쓴 글이라 뺍니다."""
    intents = trace.get("write_intents") or []
    written = {i.get("span_seq") for i in intents}
    texts = {x for i in intents for x in _strings(i.get("payload")) if re.search(r"\s", x)}
    for span in trace.get("spans", []):
        if span.get("kind") != "tool" or span.get("error") or span.get("name") in _AGENT_TEXT or span.get("seq") in written:
            continue
        try:
            body = json.loads(span.get("tool_result") or "")
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(body, (dict, list)) or (isinstance(body, dict) and (body.get("ok") is False or "write_ref" in body)):
            continue
        records = [(f, listed) for f, listed in _records(body) if not texts & {x for v in f.values() for x in v}]
        yield span, span.get("tool_args") if isinstance(span.get("tool_args"), dict) else {}, records


def _answer_values(trace):
    try:
        answer = json.loads(trace.get("final_answer") or "")
    except (ValueError, TypeError, RecursionError):
        return set()
    return {x for x in _strings({k: v for k, v in answer.items() if k != "status"}) if x} if isinstance(answer, dict) else set()


def _used_directly(name, trace, lookups):
    """그 이름 그대로 조회해 결과를 받았거나 그대로 쓴 대상이면 이을 것이 없습니다."""
    if any(name in _strings(args) and records for _, args, records in lookups):
        return True
    return any(name in _strings(span.get("tool_args")) for span in trace.get("spans", [])
               if span.get("kind") == "tool" and (span.get("name") == "request_user_confirmation"
                                                   or span.get("seq") in {i.get("span_seq") for i in trace.get("write_intents") or []}))


def _linked_by_id(name, records, fields):
    """한 기록의 고유 ID(…id 칸의 이름)가 다른 기록에도 있을 때."""
    found = []
    for span, record in records:
        if name not in {x for v in record.values() for x in v}:
            continue
        ids = {(k, x) for k, v in _names(record).items() if k == "id" or k.endswith("_id") for x in v if x != name}
        for other_span, other in records:
            other_names = {k: v for k, v in _names(other).items() if k in fields}
            for key, value in sorted(ids):
                if other is not record and other_names and value in other.get(key, []):
                    found.append({"spans": sorted({span["seq"], other_span["seq"]}), "shared_id": value, "names": other_names})
    return found


def name_link_checks(prompt, trace):
    question = re.split(r"【|\n\s*\n", prompt if isinstance(prompt, str) else "", maxsplit=1)[0]
    asked = list(dict.fromkeys(_IN_TEXT.findall(question)))
    if not asked:
        return None
    lookups = list(_lookups(trace))
    records = [(span, record) for span, _, items in lookups for record, _ in items]
    rows = [record for _, _, items in lookups for record, listed in items if listed]
    answer = _answer_values(trace)
    has = lambda record, values: bool(values & {x for v in record.values() for x in v})   # noqa: E731
    evidence = [r for r in rows if has(r, answer)] or rows
    checks = []
    for name in asked:
        if any(has(r, {name}) for r in evidence) or _used_directly(name, trace, lookups):
            continue   # 같은 이름으로 확인된 대상
        linking = [(span, record) for span, record in records if has(record, {name})]
        if linking and not any(name in record.get(k, []) for _, record in linking for k in _TARGET_FIELDS):
            continue   # 채널·장애 번호처럼 서비스·저장소가 아닌 이름
        others = [record for _, record in records if not has(record, {name})]
        fields = {k for record in others for k in _names(record)} & _TARGET_FIELDS
        shared = {k for _, record in linking for k, v in _names(record).items()
                  if k in fields and any(set(v) & set(_names(o).get(k, [])) for o in others)}
        fields = shared or fields
        if not fields:
            continue
        pick = lambda record: {k: v for k, v in _names(record).items() if k in fields}   # noqa: B023, E731
        same = [{"span": span["seq"], "tool": span["name"], "names": pick(record)} for span, record in linking if pick(record)]
        seen, wide = [], {}
        for span, args, items in lookups:
            names = {}
            for record, _ in items:
                if not has(record, {name}):
                    _merge(names, pick(record))
            narrowed = {k: v for k, v in args.items() if v not in (None, "", [], {}) and not _WIDE.fullmatch(k.lower())}
            if names or (narrowed and not items):
                seen.append({"span": span["seq"], "tool": span["name"], "narrowed_by": narrowed or NONE, "names": names or NONE})
            if not narrowed:
                _merge(wide, names)
        checks.append({"asked_name": name, "same_record": same or NONE,
                       "linked_by_id": (not same and _linked_by_id(name, records, fields)) or NONE,
                       "names_without_narrowing": wide or NONE, "lookups": seen})
    return checks or None
