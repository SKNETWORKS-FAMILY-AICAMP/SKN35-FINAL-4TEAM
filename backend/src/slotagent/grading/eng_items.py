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
