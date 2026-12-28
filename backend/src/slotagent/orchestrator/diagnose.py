"""① 진단: 기준(A)과 후보(B)의 결과가 엇갈린 짝에서, 도구 사용 차이를 trace 사실로만 뽑습니다.

- 관찰이지 원인 확정이 아닙니다. 판정·통계에 안 쓰고, 리포트 '이유' 칸·GEPA 입력용입니다. LLM 을 쓰지 않습니다.
- 짝 = 같은 문항의 A 풀이와 B 풀이. 한쪽만 성공한 짝만 봅니다. 같은 (문항, rep, label) 이 두 번이면 거절.
    pairing="rep"   같은 반복 번호끼리 (기본, ③ 통계의 짝 설계와 같음)
    pairing="cross" 반복 번호를 무시하고 A 풀이 × B 풀이 전부 (반복끼리 비슷하면 같은 패턴이 여러 번 셈 — 비율로 읽지 말 것)
    within(trials, label) 로 한 후보의 성공 풀이(label+)·실패 풀이(label-)를 나눈 뒤 cross 로 보면, 구성은 같고
    행동만 다른 짝이 나옵니다 (도구 설정 탓이 아닌 차이).
- 이긴 쪽(winner)과 진 쪽(loser)의 도구 이름 집합을 비교해 이유 코드를 붙입니다.
    not_searched         이긴 쪽이 쓴 검색 대상 도구인데, 진 쪽은 검색을 한 번도 안 함
    not_found_by_search  진 쪽이 검색했지만 결과에 그 도구가 안 나옴
    found_not_called     진 쪽 검색에 나왔지만 부르지 않음
    not_called           이긴 쪽이 쓴 도구를 진 쪽이 부르지 않음 (검색 대상이 아닌 도구)
    stopped_after_error  둘 다 불렀지만 진 쪽 그 도구 마지막 호출이 오류이고, 이긴 쪽은 더 많이 불러 응답(또는 RETRYABLE
                         오류)을 받음. 관찰일 뿐 '포기'를 뜻하지 않음 — 이미 답을 얻었거나 다른 인자였을 수 있음(Codex R2).
                         호출 수가 같은 재시도 실패·다른 인자 재호출은 못 잡음.
    error_in_loser       진 쪽이 불렀다가 오류 (이긴 쪽도 같은 도구에서 오류가 났으면 안 붙임)
    extra_in_loser       진 쪽에서만 부른 도구 (이긴 쪽은 안 씀)
- evidence.facts (1층 사실, 그 도구에 대해서만):
    winner·loser  {"calls": 호출 수, "errors": 오류 코드 목록} — 코드는 공개해도 되는 사전(PUBLIC_ERRORS)에 있는 것만,
                  나머지는 tool_error (Codex 12/02 L2: 모양 검사만으로는 데이터가 샘)
    searches      진 쪽 검색마다 {"seq", "shown"(실행 기록상 결과에 보였는지), "rank", "top_k", "shared", "consistent"}.
                  rank·shared 는 진 쪽 snapshot 으로 현재 BM25 를 다시 돌린 값(기록 원본 아님): rank = 검색 대상 전체 순위,
                  shared = 검색어와 도구 검색 문서(이름·설명·인자)가 겹친 토큰. shared=[] 이면 겹침 없음(rank None),
                  shared=None 이면 순위·겹침 정보 없음(snapshot 없음 등). consistent = 재계산(rank≤top_k)이 shown 과 맞는지.
                  검색어 원문은 넣지 않습니다 — 식별자·정답 단서가 섞일 수 있어 권한 있는 trace 에서만 봅니다 (L3).
- 인자·순서·반환값·답 차이는 못 봅니다. 이유가 하나도 안 붙은 엇갈림은 unexplained, 주요 코드가 없는(카드가 안 생기는)
  엇갈림은 uncovered ('원인 없음'이 아님).
- count = 그 이유가 붙은 짝(문항×반복) 수, tasks = 문항 코드, templates = 문항 유형 코드(리포트 by_template 과 잇는 칸), evidence = 짝마다 양쪽 trial_id·attempt·관련 span seq
  (이긴 쪽: 그 도구 호출, 진 쪽: 관련 검색·그 도구 호출). 원문을 다시 열어 보는 참조만 두고 인자·결과는 안 넣습니다. 한 짝에 여러 이유가 붙으므로 count 합 ≠ diverging.
- 짝마다 주요 코드(WINS) 도구를 점수로 다시 줄 세워(rerank) 최고점 근거에 "top": true 를 붙입니다(동점이면 모두 — 이름순으로
  하나만 고르면 이름에 따라 1위가 바뀜, Codex R3). top 은 대표 관찰이지 원인 순위가 아닙니다. 점수 = 이긴 쪽이 그 도구에서
  응답을 받았거나 의도된 오류(RETRYABLE)를 받음 ×2 + 진 쪽은 안 부름 ×1. 이긴 쪽 호출이 모두 헛걸음
  (invalid_tool_request 등)인 도구가 이름순으로 먼저 오는 것을 막습니다 (12/02 실측 top_k 10 CONFIG).
- 정렬은 top 근거가 붙은 고유 문항 유형 수(유형이 없으면 문항) 순 → 이름순. 중요도 순이 아닙니다.
- fail_types = 엇갈린 짝을 (이긴 쪽, 진 쪽 채점 first_fail_type) 로 센 것과 그중 unexplained·uncovered 수.
  도구 이름으로 설명 못 한 짝이 어떤 실패(정보 부족·최종 답 등)인지 봅니다. 유형이 없으면 unknown.
  same_calls = uncovered 중 도구별 호출 수(검색·답 제출 도구는 뺌)가 양쪽 같고 진 쪽 총 오류 수가 더 많지 않은 짝
  (실험 2 에서 uncovered 13 중 9). 호출 패턴이 같다는 관찰일 뿐, 인자·결과·순서·오류 난 도구는 안 보므로 같은 정보를
  얻었다는 뜻이 아닙니다 (Codex 12/10).
- 기대값·답은 읽지 않습니다. 결과에는 도구 이름·문항 코드·횟수만 남습니다 (dev 정답이 GEPA 설명으로 새지 않게).
"""

from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict

from psycopg.rows import dict_row

from slotagent.engine.tool_search import SEARCH, ToolSearch, tokenize
from slotagent.engine.write_proxy import SUBMIT

IGNORED = {SEARCH, SUBMIT}
WINS = ("not_searched", "not_found_by_search", "found_not_called", "not_called", "stopped_after_error")
RETRYABLE = frozenset({"temporary_unavailable"})  # 다시 부르면 될 수 있는 의도된 오류 (재시도 문항)
ORDER = {code: i for i, code in enumerate((*WINS, "error_in_loser", "extra_in_loser"))}
SPLITS = (None, "dev", "held")
# shortcut: ② 연습 서버·엔진이 쓰는 코드만 손으로 적음. 서버가 새 오류 코드를 쓰면 여기에 더함(사람 확인).
PUBLIC_ERRORS = frozenset({"temporary_unavailable", "invalid_tool_request", "not_found", "no_fixed_response"})


def diagnose(trials: list[dict], *, baseline: str = "A", candidate: str = "B", pairing: str = "rep") -> dict:
    """trials: {"trial_id"·"attempt"·"template"(선택, 문항 유형 코드), "label", "task", "rep", "success", "deferred"(검색 대상 이름 목록, 없으면 []),
    "snapshot"(선택, 검색 순위용 config_snapshot), "fail_type"(선택, 채점 first_fail_type),
    "calls": [{"seq"(선택), "name", "error"(bool), "error_code"(선택), "found"(검색 결과 이름 목록 또는 None),
               "query"(선택, 검색어)}]} 목록."""
    if pairing not in ("rep", "cross"):
        raise ValueError("pairing 은 rep 또는 cross 입니다.")
    if baseline == candidate:
        raise ValueError("baseline 과 candidate 는 달라야 합니다.")
    by_task: dict[str, dict[str, dict]] = defaultdict(lambda: {baseline: {}, candidate: {}})
    for t in trials:
        if t["label"] not in (baseline, candidate):
            continue
        side = by_task[t["task"]][t["label"]]
        if t["rep"] in side:
            raise ValueError(f"같은 풀이가 두 번 있습니다: {t['task']} rep {t['rep']} {t['label']}")
        side[t["rep"]] = t
    pairs, unpaired = [], 0
    for task in sorted(by_task):
        a_side, b_side = by_task[task][baseline], by_task[task][candidate]
        if pairing == "rep":
            pairs += [(a_side[r], b_side[r]) for r in sorted(set(a_side) & set(b_side))]
            unpaired += len(set(a_side) ^ set(b_side))
        else:
            pairs += [(a_side[x], b_side[y]) for x in sorted(a_side) for y in sorted(b_side)]
            unpaired += 0 if a_side and b_side else len(a_side) + len(b_side)
    tools: dict[str, dict[tuple, list]] = defaultdict(lambda: defaultdict(list))
    ungraded = diverging = unexplained = uncovered = 0
    fails: dict[tuple, Counter] = defaultdict(Counter)  # (이긴 쪽, 진 쪽 첫 실패 유형) → 짝 수
    for a, b in pairs:
        if a["success"] is None or b["success"] is None:
            ungraded += 1
            continue
        if a["success"] == b["success"]:
            continue
        diverging += 1
        win, lose = (a, b) if a["success"] else (b, a)
        used_w, used_l = _used(win), _used(lose)
        searches = [c for c in lose["calls"] if c["name"] == SEARCH]
        found = {n for c in searches for n in (c.get("found") or [])}
        deferred = set(lose.get("deferred") or [])
        errored_w = {c["name"] for c in win["calls"] if c["error"]}
        found_reasons = []  # (도구, 코드, 이긴 쪽 span seq, 진 쪽 span seq)
        for name in sorted(used_w - used_l):
            if name not in deferred:
                code, lose_seqs = "not_called", []
            elif not searches:
                code, lose_seqs = "not_searched", []
            elif name in found:
                code, lose_seqs = "found_not_called", _seqs(searches, lambda c, n=name: n in (c.get("found") or []))
            else:
                code, lose_seqs = "not_found_by_search", _seqs(searches)
            found_reasons.append((name, code, _seqs(win["calls"], lambda c, n=name: c["name"] == n), lose_seqs))
        for name in sorted(used_l - used_w):
            found_reasons.append((name, "extra_in_loser", [], _seqs(lose["calls"], lambda c, n=name: c["name"] == n)))
        for name in sorted({c["name"] for c in lose["calls"] if c["error"]} - IGNORED - errored_w):
            found_reasons.append((name, "error_in_loser", [],
                                  _seqs(lose["calls"], lambda c, n=name: c["name"] == n and c["error"])))
        for name in sorted(used_w & used_l):
            mine_w = [c for c in win["calls"] if c["name"] == name]
            mine_l = [c for c in lose["calls"] if c["name"] == name]
            if mine_l[-1]["error"] and len(mine_w) > len(mine_l) and _got(win, name):
                found_reasons.append((name, "stopped_after_error", _seqs(mine_w), _seqs(mine_l)))
        main = {name for name, code, *_ in found_reasons if code in WINS}
        best = max((_score(win, lose, n) for n in main), default=None)
        top = {n for n in main if _score(win, lose, n) == best}
        index = _index(lose)
        for name, code, win_seqs, lose_seqs in found_reasons:
            facts = {"winner": _calls(win, name), "loser": _calls(lose, name)}
            if name in deferred:
                facts["searches"] = [_search(c, name, index) for c in searches]
            tools[name][(code, win["label"])].append({
                "task": win["task"], "template": win.get("template"), "rep": win["rep"], "loser_rep": lose["rep"],
                "winner_trial": win.get("trial_id"), "winner_attempt": win.get("attempt"), "winner_spans": win_seqs,
                "loser_trial": lose.get("trial_id"), "loser_attempt": lose.get("attempt"), "loser_spans": lose_seqs,
                "facts": facts, "top": code in WINS and name in top,
            })
        unexplained += not found_reasons
        uncovered += not main
        same = not main and _counts(win) == _counts(lose) \
            and sum(c["error"] for c in lose["calls"]) <= sum(c["error"] for c in win["calls"])
        fails[(win["label"], lose.get("fail_type") or "unknown")].update(
            pairs=1, unexplained=int(not found_reasons), uncovered=int(not main), same_calls=int(same))  # 빈 Counter 는 값을 그대로 넣어 bool 이 남음
    rows = []
    for name, reasons in tools.items():
        items = [{"code": code, "winner": label, "count": len(ev), "tasks": sorted({e["task"] for e in ev}),
                  "templates": sorted({e["template"] for e in ev if e["template"]}),
                  "evidence": sorted(ev, key=lambda e: (e["task"], e["rep"], e["loser_rep"]))}
                 for (code, label), ev in sorted(reasons.items(), key=lambda kv: (ORDER[kv[0][0]], kv[0][1]))]
        rows.append({"tool": name, "reasons": items})
    rows.sort(key=lambda r: (-len({e["template"] or e["task"] for i in r["reasons"] for e in i["evidence"] if e["top"]}),
                             r["tool"]))
    return {"baseline": baseline, "candidate": candidate, "pairs": len(pairs), "ungraded": ungraded,
            "pairing": pairing, "unpaired": unpaired,
            "diverging": diverging, "unexplained": unexplained, "uncovered": uncovered, "tools": rows,
            "fail_types": [{"winner": w, "fail_type": f, "pairs": c["pairs"], "unexplained": c["unexplained"],
                            "uncovered": c["uncovered"], "same_calls": c["same_calls"]}
                           for (w, f), c in sorted(fails.items(), key=lambda kv: (kv[0][0], -kv[1]["pairs"], kv[0][1]))]}


def within(trials: list[dict], label: str) -> list[dict]:
    """한 후보의 풀이를 성공(label+)·실패(label-)로 나눕니다. diagnose(..., baseline=label+"+",
    candidate=label+"-", pairing="cross") 로 같은 구성 안의 엇갈림을 봅니다. 판정 없음은 뺍니다."""
    return [{**t, "label": f"{label}{'+' if t['success'] else '-'}"}
            for t in trials if t["label"] == label and t["success"] is not None]


def _used(trial: dict) -> set[str]:
    return {c["name"] for c in trial["calls"] if c["name"] not in IGNORED}


def _counts(trial: dict) -> Counter:
    return Counter(c["name"] for c in trial["calls"] if c["name"] not in IGNORED)


def _score(win: dict, lose: dict, name: str) -> int:
    """rerank 점수: 이긴 쪽이 이 도구에서 응답(또는 의도된 오류)을 받았나 ×2 + 진 쪽은 안 불렀나."""
    return 2 * _got(win, name) + all(c["name"] != name for c in lose["calls"])


def _got(trial: dict, name: str) -> bool:
    """이 도구에서 응답(오류 아님) 또는 의도된 오류(RETRYABLE)를 한 번이라도 받았나."""
    return any(not c["error"] or c.get("error_code") in RETRYABLE for c in trial["calls"] if c["name"] == name)


def _calls(trial: dict, name: str) -> dict:
    mine = [c for c in trial["calls"] if c["name"] == name]
    return {"calls": len(mine), "errors": [c.get("error_code") or "tool_error" for c in mine if c["error"]]}


def _index(trial: dict) -> tuple[ToolSearch, int] | None:
    """(진 쪽 검색 설정에서 top_k 만 전체로 늘린 검색기, 실행 때 top_k). 순위는 현재 코드로 다시 계산한 값입니다."""
    snap = trial.get("snapshot") or {}
    if not snap.get("tool_search"):
        return None
    snap = copy.deepcopy(snap)
    top_k = snap["tool_search"]["top_k"]
    snap["tool_search"]["top_k"] = len(snap["tool_search"]["deferred"])
    return ToolSearch(snap), top_k


def _search(call: dict, name: str, index: tuple[ToolSearch, int] | None) -> dict:
    query, shown = call.get("query"), name in (call.get("found") or [])
    out = {"seq": call.get("seq"), "shown": shown, "rank": None, "top_k": None, "shared": None, "consistent": None}
    if index is not None and isinstance(query, str) and name in index[0].names:
        search, top_k = index
        ranked = search.search(query)
        rank = ranked.index(name) + 1 if name in ranked else None
        out.update(rank=rank, top_k=top_k, shared=sorted(set(tokenize(query)) & search._words[search.names.index(name)]),
                   consistent=(rank is not None and rank <= top_k) == shown)
    return out


def error_code(result: str | None) -> str:
    """도구 결과에서 오류 이름만. JSON 의 "error" 문자열이나 결과 전체가 PUBLIC_ERRORS 에 있을 때만, 아니면 tool_error."""
    try:
        value = json.loads(result or "")
    except ValueError:
        value = result
    if isinstance(value, dict):
        value = value.get("error")
    return value if isinstance(value, str) and value in PUBLIC_ERRORS else "tool_error"


def _seqs(calls: list[dict], keep=lambda c: True) -> list:
    return [c.get("seq") for c in calls if keep(c)]


def load_trials(conn, grading_run_id: int, *, split: str | None = None) -> list[dict]:
    """채점 실행 하나의 풀이를 diagnose 입력 모양으로 읽습니다. 채점한 시도(attempt)의 도구 span 만 씁니다.
    split 을 주면 그 분할(dev/held) 문항만 (GEPA 에 넘길 때는 dev). 분할은 실행 때 쓴 문항의 것이라,
    다른 평가팩으로 재채점했으면 채점 평가팩의 분할과 다를 수 있습니다.
    held 문항을 읽으면 sa_task_exposures 에 문항마다 한 줄 남깁니다(열람한 사람 = 실험 만든 사람). 그 유형은
    select_tasks 가 다음 held 계획에서 뺍니다. dev 는 원래 보는 문항이라 남기지 않습니다. 커밋은 부르는 쪽."""
    if split not in SPLITS:
        raise ValueError(f"split 은 {SPLITS} 중 하나여야 합니다.")
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            """SELECT t.trial_id, t.attempt, t.rep, t.task_id, tp.split, k.code AS task, tp.code AS template, ec.label,
                      t.experiment_candidate_id, g.success, g.first_fail_type
               FROM sa_trial_grades g JOIN sa_trials t USING(trial_id)
               JOIN sa_experiment_candidates ec USING(experiment_candidate_id)
               JOIN sa_tasks k ON k.task_id=t.task_id JOIN sa_templates tp ON tp.template_id=k.template_id
               WHERE g.grading_run_id=%s AND (%s::text IS NULL OR tp.split=%s)
               ORDER BY t.trial_id""",
            (grading_run_id, split, split),
        ).fetchall()
        # 풀이마다 조회하면 원격 DB 에서 왕복만 수 초라 한 번에 읽음
        snapshots = {r["experiment_candidate_id"]: r["config_snapshot"] for r in cur.execute(
            "SELECT experiment_candidate_id, config_snapshot FROM sa_experiment_candidates WHERE experiment_candidate_id=ANY(%s)",
            ([r["experiment_candidate_id"] for r in rows],))}
        spans = defaultdict(list)
        for s in cur.execute(
                """SELECT trial_id, seq, name, error, attributes->'tool_search.found' AS found,
                          CASE WHEN name=%s THEN tool_args->>'query' END AS query,
                          CASE WHEN error IS NOT NULL THEN tool_result END AS result FROM sa_spans
                   JOIN unnest(%s::bigint[], %s::int[]) AS want(trial_id, attempt) USING (trial_id, attempt)
                   WHERE kind='tool' ORDER BY trial_id, seq""",
                (SEARCH, [r["trial_id"] for r in rows], [r["attempt"] for r in rows])):
            spans[s["trial_id"]].append(s)
        out = []
        for r in rows:
            snapshot = snapshots[r["experiment_candidate_id"]]
            out.append({
                "trial_id": r["trial_id"], "attempt": r["attempt"],
                "label": r["label"], "task": r["task"], "task_id": r["task_id"], "template": r["template"], "rep": r["rep"], "success": r["success"],
                "fail_type": r["first_fail_type"],
                "deferred": (snapshot.get("tool_search") or {}).get("deferred", []),
                "snapshot": snapshot,
                "calls": [{"seq": s["seq"], "name": s["name"], "error": s["error"] is not None,
                           "error_code": error_code(s["result"]) if s["error"] is not None else None,
                           "found": s["found"], "query": s["query"]} for s in spans[r["trial_id"]]],
            })
        held = sorted({r["task_id"] for r in rows if r["split"] == "held"})
        if held:
            cur.execute(
                """INSERT INTO sa_task_exposures(task_id, seen_by, reason)
                   SELECT k, e.created_by, '진단에서 실패 기록 열람' FROM unnest(%s::bigint[]) AS k,
                          sa_grading_runs g JOIN sa_experiments e USING(experiment_id) WHERE g.grading_run_id=%s""",
                (held, grading_run_id),
            )
    return out


# ---- 고정 문장 (화면 기본). LLM 없이 1층 사실에서 문장을 만들어 틀릴 일이 없게 합니다 ------------------------
CARD = {
    "not_found_by_search": "{loser} 검색 결과에 없음",
    "found_not_called": "{loser} 검색 결과에 있었지만 호출 안 함",
    "not_searched": "{loser} 는 검색을 한 번도 안 함",
    "not_called": "{loser} 는 호출 안 함",
    "stopped_after_error": "{loser} 는 오류 뒤 다시 부르지 않음",
}
LOOK = {
    "not_found_by_search": "도구 검색 문서(이름·설명·인자)의 낱말, 검색 개수(top_k)",
    "found_not_called": "도구 설명에 언제 쓰는지가 분명한지",
    "not_searched": "지시문(검색을 쓰라는 안내)",
    "not_called": "보이는 도구가 많아 고르기 어려운지",
    "stopped_after_error": "진 쪽이 오류 뒤 무엇을 했는지(풀이 열기)와 재시도 안내",
}
NOTICE = "성공이 엇갈린 풀이에서 두 후보의 도구 사용이 어떻게 달랐는지입니다. 관찰이며 판정에 쓰이지 않습니다."


def render(diagnosis: dict, names: dict | None = None) -> dict:
    """diagnose 결과 → 화면 문장. names = {label: 화면 이름}(없으면 label). 짝마다 rerank 1위(top) 근거만 카드로,
    나머지 도구는 '참고' 한 줄로 셉니다."""
    names = names or {}
    labels = (diagnosis["baseline"], diagnosis["candidate"])
    groups = []
    for winner in labels:
        loser = labels[1] if winner == labels[0] else labels[0]
        say = {"winner": names.get(winner, winner), "loser": names.get(loser, loser)}
        cards = []
        for row in diagnosis["tools"]:
            reasons = [{**r, "evidence": [e for e in r["evidence"] if e["top"]]} for r in row["reasons"]
                       if r["code"] in WINS and r["winner"] == winner]
            reasons = [{**r, "count": len(r["evidence"]),
                        "templates": sorted({e["template"] for e in r["evidence"] if e["template"]})}
                       for r in reasons if r["evidence"]]
            if reasons:
                cards.append({
                    "tool": row["tool"],
                    "line": " · ".join(f"{CARD[r['code']].format(**say)} {r['count']}짝" for r in reasons),
                    "look": [LOOK[r["code"]] for r in reasons],
                    "templates": sorted({t for r in reasons for t in r["templates"]}),
                    "evidence": [{**{k: e[k] for k in ("template", "task", "rep", "loser_rep", "winner_trial", "winner_attempt",
                                                       "winner_spans", "loser_trial", "loser_attempt", "loser_spans")},
                                  "lines": _evidence_lines(e, say)} for r in reasons for e in r["evidence"]],
                })
        if cards:
            groups.append({"title": f"{say['winner']} 가 이긴 짝의 도구 사용 차이", "cards": cards})
    # 카드에 안 들어간 근거가 하나라도 있는 도구 (카드 도구도 다른 짝에서 비top 이면 여기 셈 — Codex R5)
    reference = sum(any(not e["top"] for r in row["reasons"] for e in r["evidence"]) for row in diagnosis["tools"])
    return {
        "notice": NOTICE,
        "header": f"성공이 엇갈린 짝 {diagnosis['diverging']} / 전체 {diagnosis['pairs']}짝 · "
                  f"주요 관찰이 없는 엇갈림 {diagnosis['uncovered']}짝",
        "groups": groups,
        "reference": f"참고: 그 밖에 사용이 달랐던 {reference}개 도구" if reference else None,
    }


def _evidence_lines(e: dict, say: dict) -> list[str]:
    f = e["facts"]
    lines = [f"{_calls_text(say['winner'], f['winner'])}. {_calls_text(say['loser'], f['loser'])}"]
    for s in f.get("searches", []):
        where = f"{say['loser']} 검색(span {s['seq']})"
        if s["consistent"] is False:
            lines.append(f"{where} 결과에 {'있었음' if s['shown'] else '없음'}. 다시 계산한 순위가 실행 기록과 다름")
        elif s["shown"]:  # 호출 부재는 실제 호출 수로만 (stopped_after_error 는 호출이 있음, Codex R1)
            lines.append(f"{where} 결과에 있었음" + ("" if f["loser"]["calls"] else ". 호출 안 함"))
        elif s["shared"] is None:
            lines.append(f"{where} 결과에 없음. 순위·겹침 정보 없음")
        elif s["rank"] is None:
            lines.append(f"{where} 결과에 없음. 검색어와 겹친 토큰 없음")
        else:
            lines.append(f"{where} 결과에 없음. 다시 계산한 순위 {s['rank']}위(결과 {s['top_k']}개). "
                         f"겹친 토큰: {', '.join(s['shared'])}")
    return lines


def _calls_text(who: str, side: dict) -> str:
    text = f"{who} {side['calls']}회 호출"
    if side["errors"]:
        kinds = ", ".join(sorted(set(side["errors"])))
        text += f", 오류 {len(side['errors'])}회({kinds})"
    return text
