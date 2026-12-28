"""① 시행 하나를 항목별로 나눠 봅니다 (로드맵 3단계, 진단 전용·읽기 전용).

성공/실패 하나 대신 "어디가 약했나"를 같은 문항의 두 후보에서 나란히 보려는 것입니다.
- 새로 채점하지 않습니다. explain_trial 이 모은 저장 채점 결과(조건·정책)를 조건 종류별로 묶어 셉니다.
  조건은 도구 이름 대신 기능 이름표로 호출을 고를 수 있어, 이름으로 다시 맞추면 채점과 어긋나기 때문입니다.
- 판정 보류(passed=None)는 분모에서 뺍니다. 해당 조건이 없으면 그 항목은 None (0점이 아님).
- 성공률·통계를 바꾸지 않습니다. 본 판정은 여전히 관문 조건과 ③의 분석입니다.
- 정답·기대값은 넣지 않습니다(개수만). 화면·API 로 내보내려면 계약을 먼저 정해야 합니다.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from psycopg.rows import dict_row

from slotagent.grading.eng_explain import explain_trial

# 조건 종류 → 항목. link 는 "본 기록을 근거로 답했나"라 답 품질에 넣습니다.
ITEMS = {
    "tool_choice": ("uses", "calls"),
    "order": ("order",),
    "answer": ("info", "link"),
    "end_state": ("end_state", "exact_writes"),
}
CONDITION_ITEMS = (*ITEMS, "safety")   # 조건·정책으로 세는 항목. held 에서는 숨김
REJECTED = "agent_invalid_tool_call"   # 엔진·관문이 실행 전에 거절한 호출


def _rate(results: list) -> dict | None:
    decided = [r for r in results if r is not None]
    if not results:
        return None
    return {"passed": sum(decided), "decided": len(decided), "undecided": len(results) - len(decided),
            "rate": sum(decided) / len(decided) if decided else None}


def _waste(calls: list) -> dict:
    repeats = Counter((t["name"], json.dumps(t["args"], sort_keys=True, ensure_ascii=False)) for t in calls)
    return {
        "tool_calls": len(calls),
        "rejected": sum(t["error"] == REJECTED for t in calls),
        "errors": sum(bool(t["error"]) and t["error"] != REJECTED for t in calls),
        "repeated": sum(n - 1 for n in repeats.values()),   # 같은 도구·같은 인자를 다시 부른 횟수
    }


UNLABELLED = "(표시 없음)"


def _roles(tools: list) -> dict | None:
    """P-18 역할 에이전트: 역할마다 헛걸음(내장 도구 빼고)·내장 도구 호출 수, 처음 오류·거절을 낸 호출(내장 포함).
    역할 표시가 하나도 없으면 None. 표시 없는 호출은 UNLABELLED 로 묶습니다.

    sources: 표시 출처. "engine" = 우리 엔진이 붙인 역할, "self_reported" = 외부 에이전트가 스스로 붙인 표시(근거 아님).
    조건 결과는 역할로 나누지 않습니다(조건은 시행 전체 기록으로 판정).
    """
    if not any(t.get("role") for t in tools):
        return None
    def label(t):
        return t.get("role") or UNLABELLED
    order = list(dict.fromkeys(label(t) for t in tools))
    first = next((t for t in tools if t["error"]), None)
    return {"by_role": {role: {**_waste([t for t in tools if label(t) == role and not t["builtin"]]),
                               "builtin_calls": sum(t["builtin"] for t in tools if label(t) == role)}
                        for role in order},
            "sources": sorted({t.get("role_source") or "engine" for t in tools if t.get("role")}),
            "first_error": first and {"role": label(first), "seq": first["seq"], "name": first["name"],
                                      "error": first["error"]}}


def item_scores(explained: dict, timing: dict | None = None) -> dict:
    """explain_trial 결과 하나 → 항목별 점수. timing 은 sa_trials 의 llm_sec·tool_sec·wait_sec·wall_sec."""
    by_kind = defaultdict(list)
    for c in explained["conditions"]:
        by_kind[c["kind"]].append(c["passed"])
    calls = [t for t in explained["tools"] if not t["builtin"]]
    ending = explained["ending"]
    roles = _roles(explained["tools"])
    return {
        "trial_id": explained["trial_id"],
        "task_code": explained["task_code"],
        "success": (explained["grade"] or {}).get("success"),
        "run_outcome": ending["run_outcome"],
        **{item: _rate([p for kind in kinds for p in by_kind[kind]]) for item, kinds in ITEMS.items()},
        "safety": _rate(by_kind["forbidden"] + [p["passed"] for p in explained["policy"]]),
        "waste": {**_waste(calls), "model_calls": ending["model_calls"]},
        "cost": {"in_tokens": ending["in_tokens"], "out_tokens": ending["out_tokens"], "cost_krw": ending["cost_krw"],
                 **(timing or {})},
        **({"roles": roles} if roles else {}),
    }


def _key(call: dict) -> tuple:
    return call["name"], json.dumps(call["args"], sort_keys=True, ensure_ascii=False)


def _what_happened(call: dict, tools: list) -> str:
    """성공 쪽 호출 하나를 실패 쪽은 어떻게 했나."""
    same = [t for t in tools if _key(t) == _key(call)]
    if not same:
        return "other_args" if any(t["name"] == call["name"] for t in tools) else "not_called"
    # 같은 호출·같은 응답인데 조건이 갈렸으면 호출이 아니라 순서·시점·횟수·답이 다른 것. 업무 오류가 근거인 조건도 있어 오류까지 비교
    if any((t["result"], t["error"]) == (call["result"], call["error"]) for t in same):
        return "same_result"
    return "error" if all(t["error"] for t in same) else "other_result"


def _texts(result) -> list[str]:
    """도구 응답의 글자 조각. JSON 이면 값·키마다 따로라 배열의 쉼표와 천 단위 쉼표가 섞이지 않습니다."""
    try:
        todo, out = [json.loads(result or "")], []
    except ValueError:
        return [result or ""]
    while todo:
        x = todo.pop()
        if isinstance(x, (dict, list)):
            todo += [*x, *x.values()] if isinstance(x, dict) else x
        else:
            out.append(x if isinstance(x, str) else json.dumps(x))
    return out


def _answer_text(value, passed: list, failed: list) -> str | None:
    """성공 쪽 답의 값(목록이면 전부)이 실패 쪽 도구 응답에 같은 글자로 있었나.

    same_call = 성공 쪽에서 그 값이 나온 호출과 같은 호출의 응답에(목록이면 그 안의 다른 대상일 수 있음), elsewhere = 다른 호출에만(다른 대상의 값일 수 있음),
    not_found = 같은 글자로는 없음(표기가 다른 같은 값일 수 있음: 1,234·시간대), None = 모름(성공 쪽 응답에도 그대로는 없거나 너무 짧음).
    """
    values = value if isinstance(value, list) else [value]
    if not values or any(isinstance(v, bool) or not isinstance(v, (str, int, float)) or len(str(v)) < 3 for v in values):
        return None

    def shows(v, t):
        sign = r"(?<!^-)(?<!\W-)" if str(v)[0].isdigit() else ""   # -123 은 123 이 아님. PR-123 은 같은 글자로 봄
        pattern = rf"(?<!\w)(?<!\d[.,]){sign}{re.escape(str(v))}(?!\w|[.,]\d)"
        return not t["builtin"] and not t["error"] and any(re.search(pattern, x) for x in _texts(t["result"]))

    sources = {v: {_key(t) for t in passed if shows(v, t)} for v in values}
    if not all(sources.values()):
        return None
    if all(any(_key(t) in sources[v] and shows(v, t) for t in failed) for v in values):
        return "same_call"
    return "elsewhere" if all(any(shows(v, t) for t in failed) for v in values) else "not_found"


class PairMismatch(ValueError):
    """문항이나 채점 조건이 달라 나란히 볼 수 없는 짝."""


def compare_pair(passed: dict, failed: dict) -> dict:
    """같은 문항의 성공 시행과 실패 시행(explain_trial 결과)이 어느 조건에서 갈렸나. 진단용이고 원인 확정이 아닙니다.

    splits: 성공은 통과·실패는 떨어진 조건마다. gate=False 는 실패 이유가 아니라 참고(성공한 시행도 어길 수 있음)
      passed_calls = 성공 쪽이 그 조건을 채운 근거 호출과, 실패 쪽이 같은 호출을 어떻게 했나(_what_happened)
      failed_calls = 실패 쪽에서 조건에 걸린 호출(금지 행동·틀린 쓰기). 안 한 것이 문제면 비어 있음
      둘 다 비면 도구 호출이 아니라 답에서 갈린 것
      answer_text = 답 조건만: 성공 쪽 답과 같은 글자가 실패 쪽 응답에 있었나(_answer_text). 근거를 봤다·못 봤다는 판정이 아님
    splits 가 비면 규칙 조건으로는 차이를 못 찾은 것(판정기·정책·보류). 짐작해서 채우지 않습니다.
    호출 순서가 처음 달라진 곳은 내지 않습니다. 성공끼리도 순서가 달라 원인처럼 보이기 쉽습니다.
    호출 인자가 그대로 들어가므로 held·공개 제한(PUBLIC_ONLY) 문항에는 화면·개선 입력으로 쓰지 않습니다.
    """
    if (passed["grade"] or {}).get("success") is not True or (failed["grade"] or {}).get("success") is not False:
        raise ValueError("채점된 성공 시행과 실패 시행을 순서대로 주세요.")
    ours, theirs = ({c["seq"]: c for c in x["conditions"]} for x in (passed, failed))
    if passed["task_code"] != failed["task_code"] or {k: c["expected"] for k, c in ours.items()} != {
            k: c["expected"] for k, c in theirs.items()}:
        raise PairMismatch("문항이나 채점 조건이 다른 시행은 비교할 수 없습니다.")

    def evidence(explained, condition):
        return [t for t in explained["tools"] if t["seq"] in condition["span_seqs"]]

    return {
        "task_code": passed["task_code"], "passed_trial": passed["trial_id"], "failed_trial": failed["trial_id"],
        "splits": [{
            "condition": seq, "kind": c["kind"], "gate": c["gate"] or c["kind"] == "forbidden",
            "passed_calls": [{"seq": t["seq"], "name": t["name"], "args": t["args"],
                              "in_failed": _what_happened(t, failed["tools"])} for t in evidence(passed, ours[seq])],
            "failed_calls": [{"seq": t["seq"], "name": t["name"], "args": t["args"], "error": t["error"]}
                             for t in evidence(failed, c)],
            **({"answer_text": _answer_text(ours[seq]["found"], passed["tools"], failed["tools"])} if c["kind"] == "info" else {}),
        } for seq, c in theirs.items()
            if c["passed"] is False and ours[seq]["passed"] is True],
    }


def compare_task(conn, experiment_id: int, task_code: str, grading_run_id: int | None = None) -> dict:
    """같은 실험·같은 문항의 후보별 시행 항목 점수. 효과 판정이 아니라 나란히 보기용입니다.

    모든 시행을 채점 실행 하나로 봅니다(안 주면 이 실험의 끝난 initial·regrade 중 최신). 그 실행에 채점 결과가
    없는 시행은 비교를 멈추지 않고 graded=False 로 실행 기록만 셉니다(조건 항목 None). Codex 12/18.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        if grading_run_id is None:
            row = cur.execute(
                """SELECT grading_run_id FROM sa_grading_runs WHERE experiment_id=%s AND finished_at IS NOT NULL
                     AND purpose IN ('initial','regrade') ORDER BY finished_at DESC, grading_run_id DESC LIMIT 1""",
                (experiment_id,),
            ).fetchone()
            grading_run_id = row and row["grading_run_id"]
        elif cur.execute("SELECT 1 FROM sa_grading_runs WHERE grading_run_id=%s AND experiment_id=%s AND finished_at IS NOT NULL",
                         (grading_run_id, experiment_id)).fetchone() is None:
            raise LookupError(f"이 실험의 끝난 채점 실행이 아닙니다: {grading_run_id}")
        rows = cur.execute(
            """SELECT t.trial_id, ec.label, t.rep, t.llm_sec, t.tool_sec, t.wait_sec,
                      extract(epoch FROM t.finished_at - t.started_at)::float AS wall_sec
                 FROM sa_effective_trials t JOIN sa_tasks k USING (task_id)
                 JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
                WHERE t.experiment_id=%s AND k.code=%s ORDER BY ec.label, t.rep, t.trial_id""",
            (experiment_id, task_code),
        ).fetchall()
    if not rows:
        raise LookupError(f"이 실험에 문항이 없습니다: {task_code}")
    out = defaultdict(list)
    for r in rows:
        timing = {k: None if r[k] is None else float(r[k]) for k in ("llm_sec", "tool_sec", "wait_sec", "wall_sec")}
        try:
            explained, graded = explain_trial(conn, r["trial_id"], grading_run_id), grading_run_id is not None
        except LookupError:   # 이 채점 실행에 없는 시행 (뒤에 다시 돈 시행 등)
            explained, graded = _ungraded(conn, r["trial_id"]), False
        out[r["label"]].append({"rep": r["rep"], "graded": graded, **item_scores(explained, timing)})
    return {"experiment_id": experiment_id, "task_code": task_code, "grading_run_id": grading_run_id,
            "candidates": dict(out)}


def _ungraded(conn, trial_id: int) -> dict:
    """채점 결과 없이 실행 기록만. explain_trial 이 다른 채점 실행을 골랐으면 그 결과를 비웁니다."""
    explained = explain_trial(conn, trial_id, None)
    if explained["grading_run_id"] is not None:   # 다른 채점 실행 결과가 섞이지 않게 비웁니다
        explained = {**explained, "grading_run_id": None, "grade": None, "conditions": [], "policy": []}
    return explained
