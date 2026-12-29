"""① 시행 하나의 실패 근거를 한 번에 모읍니다 (로드맵 3단계, 읽기 전용).

순서: 끝난 이유 → 실제 답 → 채점 조건(관문 여부·기대값·찾은 값·근거 span·판정 보류 사유) → 정책 → 판정기 → 도구 호출.

- 저장된 채점 결과(condition_results·policy_results·trial_grades·llm_votes)를 그대로 보여 줍니다.
- 관문 여부는 저장하지 않으므로 조건 정의에서 다시 계산합니다(checks.condition_gate).
- 판정 보류(규칙으로 못 정함)는 저장하지 않는 설계라, 저장된 기록으로 규칙을 다시 돌려 사유를 구합니다.
  규칙 채점은 결정적이라 같은 채점기면 같은 값이 나옵니다.
- 정상 채점(graded)이 끝난 실행이면 저장값과 지금 규칙의 결과를 양방향으로 비교합니다. 저장 행이 없으면 그때 판정 보류였던 것으로 봅니다.
  다르면 recheck.differs(조건 seq)·policy_differs(규칙 이름)에 남깁니다. 원인(채점기 변경 등)은 단정하지 않고 저장값도 고치지 않습니다.
- 기본 채점 실행은 제품 결과로 쓰는 initial·regrade 중 끝난 것의 최신(calibration 은 제외). 명시한 실행은 같은 실험·끝남·이 시행 채점 행이 있어야 합니다.
- 정답이 그대로 들어 있습니다. 화면에는 api/eng_trial_explain.py 가 볼 수 있는 범위만 골라 보냅니다.
"""

from __future__ import annotations

import json

from psycopg.rows import dict_row

from slotagent.common import checks
from slotagent.grading.eng_context import from_snapshot
from slotagent.grading.eng_json_evidence import attempted
from slotagent.grading.eng_pipeline import _load, check_conditions, hold_unseen, load_trace, without_reasoning
from slotagent.grading.eng_policy import check_policy, policy_context
from slotagent.grading.eng_rules import TraceError, _calls

BUILTIN = frozenset({"request_user_confirmation", "get_write_result", "get_work_state", "submit_answer"})
# 유형 코드로 막는 목록 (② 12/17 회신). ②가 겹침 검수에서 더 찾으면 여기에 더합니다.
# 실패 근거 API(api/eng_trial_explain.py)는 범위를 줄여 보이고, 외부 평가·개선 입력에는 아예 넣지 않습니다.
# 새 팩에서 held 로 쓸 유형. 그 팩이 DB 에 올라오기 전에도 held 로 봅니다.
TREAT_AS_HELD = frozenset({"CONFIRMED_ISSUE_CREATE", "RETRY_EXHAUSTED_READ", "LATEST_CONFIRMATION_SCOPE"})
# 과거 팩에서 held 유형과 도구 응답이 겹치는 dev 유형. 로그인을 끈 서버에서도 public 만 줍니다.
PUBLIC_ONLY = frozenset({"ERROR_COUNTS_BEFORE_AFTER", "LOG_FIRST_ERROR", "CONFLICT_EQUAL_AUTHORITY"})


def _quote(text):
    """판정 표의 quote 칸에는 판정기 응답 JSON 이 통째로 들어 있을 수 있습니다."""
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        return text
    return parsed.get("quote", text) if isinstance(parsed, dict) else text


def read_after_approval(spec: dict, span_seqs: list, trace: dict, context: dict) -> bool:
    """첫 쓰기의 승인을 받은 뒤에야 처음 읽은 근거인가 (link v3 의 before, ② 12/19). 통과로 두고 진단에만 표시합니다.
    승인 전에 같은 조회를 했으면 최신 자료를 다시 확인한 것이라 아닙니다."""
    if spec.get("schema_version") != 3 or "before" not in spec.get("seen", {}):
        return False
    tools = sorted((s for s in trace["spans"] if s["kind"] == "tool"), key=lambda s: s["seq"])
    marks, _ = _calls(attempted(tools), spec["seen"]["before"], {w["span_seq"] for w in trace["write_intents"]},
                      context["tool_access"], context["tool_access_complete"], context["confirmation"])
    asked = marks and marks[0].get("attributes", {}).get("confirmation_span_seq")   # 승인된 쓰기에만 있음
    if not asked:
        return False
    before = [(s["name"], s.get("tool_args")) for s in tools if s["seq"] < asked and "error" not in s]
    return any(s["seq"] in span_seqs and s["seq"] > asked and (s["name"], s.get("tool_args")) not in before for s in tools)


def _recheck(conn, run, trial_id):
    """저장된 기록으로 규칙·정책을 다시 봅니다. (조건 목록, 조건 결과, 정책 결과, 승인 뒤에 읽은 조건 id, 실패 사유).
    실패하면 어느 단계(input·trace·conditions·policy)에서 무슨 예외였는지 남깁니다. 조건 목록은 _load 와 같은 것을 씁니다."""
    stage, conditions = "input", None
    try:
        trial, conditions = _load(conn, run, trial_id)
        stage = "trace"
        trace = without_reasoning(load_trace(conn, trial))
        stage = "conditions"
        context = from_snapshot(trial["config_snapshot"], trial["confirmation"])
        results = hold_unseen(check_conditions(conditions, trace, context), conditions, trace, context, trial["config_snapshot"])
        stage = "policy"
        prereg = conn.execute("SELECT prereg FROM sa_experiments WHERE experiment_id=%s", (run["experiment_id"],)).fetchone()[0]
        policy = check_policy(
            (prereg or {}).get("process_policy"), trace, policy_ctx=policy_context(trial["config_snapshot"]), **context
        )
    except (ValueError, RecursionError, TraceError) as exc:
        return conditions, None, None, set(), {"stage": stage, "error": type(exc).__name__, "message": str(exc)[:200]}
    specs = {c["answer_condition_id"]: c["spec"] for c in conditions}
    late = {r.answer_condition_id for r in results if r.kind == "link" and r.passed
            and read_after_approval(specs[r.answer_condition_id], r.evidence["span_seqs"], trace, context)}
    return conditions, {r.answer_condition_id: r for r in results}, {p.rule: p for p in policy}, late, None


def _signature(v):
    try:
        d = json.loads(v["quote"])
    except (TypeError, ValueError):
        d = None
    d = d if isinstance(d, dict) else {}
    return (v["answer"], d.get("result_class"), d.get("first_fail_type"), d.get("judge_status"))


def _chosen(votes, n_votes):
    """pack_judge.judge 와 같은 규칙: 1~n표의 (answer, result_class, first_fail_type, judge_status) 가 같으면 1번,
    갈리면 결선 4번 표, 결선이 없으면 판정 불가(채택 표 없음). n표가 다 없으면 미완료."""
    out = {}
    for q in sorted({v["question_kind"] for v in votes}):
        mine = {v["vote_no"]: v for v in votes if v["question_kind"] == q}
        regular = [mine[n] for n in range(1, n_votes + 1) if n in mine]
        if len(regular) < n_votes:
            out[q] = {"state": "incomplete", "answer": None}
            continue
        if len({_signature(v) for v in regular}) == 1:
            pick, state = regular[0], "agreed"
        elif 4 in mine:
            pick, state = mine[4], "tiebreak"
        else:
            out[q] = {"state": "split_no_tiebreak", "answer": "undecidable"}
            continue
        out[q] = {"state": state, "answer": pick["answer"], "model": pick["model"], "vote_no": pick["vote_no"],
                  "quote": _quote(pick["quote"])}
    return out


def explain_trial(conn, trial_id: int, grading_run_id: int | None = None) -> dict:
    """grading_run_id 가 없으면 이 시행을 채점한 끝난 initial·regrade 실행 중 최신을 씁니다. 없으면 실행 기록만."""
    with conn.cursor(row_factory=dict_row) as cur:
        t = cur.execute(
            "SELECT t.*, k.code AS task_code, tp.code AS template_code FROM sa_trials t JOIN sa_tasks k USING (task_id) "
            "JOIN sa_templates tp USING (template_id) WHERE t.trial_id=%s",
            (trial_id,),
        ).fetchone()
        if t is None:
            raise LookupError(f"시행이 없습니다: {trial_id}")
        if grading_run_id is None:
            row = cur.execute(
                """SELECT g.grading_run_id FROM sa_trial_grades g JOIN sa_grading_runs r USING (grading_run_id)
                   WHERE g.trial_id=%s AND r.experiment_id=%s AND r.finished_at IS NOT NULL
                     AND r.purpose IN ('initial','regrade')
                   ORDER BY r.finished_at DESC, r.grading_run_id DESC LIMIT 1""",
                (trial_id, t["experiment_id"]),
            ).fetchone()
            grading_run_id = row and row["grading_run_id"]
        run = grading_run_id and cur.execute(
            "SELECT * FROM sa_grading_runs WHERE grading_run_id=%s", (grading_run_id,)
        ).fetchone()
        if grading_run_id and not (
            run and run["experiment_id"] == t["experiment_id"] and run["finished_at"] is not None
            and cur.execute("SELECT 1 FROM sa_trial_grades WHERE grading_run_id=%s AND trial_id=%s",
                            (grading_run_id, trial_id)).fetchone()
        ):
            raise LookupError(f"이 시행을 채점해 끝낸 같은 실험의 채점 실행이 아닙니다: {grading_run_id}")
        spans = cur.execute(
            "SELECT seq, kind, name, tool_args, tool_result, error, attributes FROM sa_spans "
            "WHERE trial_id=%s AND attempt=%s ORDER BY seq",
            (trial_id, t["attempt"]),
        ).fetchall()
        grade = saved = saved_policy = votes = None
        if run:
            grade = cur.execute(
                "SELECT grade_status, success, result_class, first_fail_type, fail_tags, out_of_scope, forbidden_action, "
                "judge_status, unmeasurable FROM sa_trial_grades WHERE grading_run_id=%s AND trial_id=%s",
                (grading_run_id, trial_id),
            ).fetchone()
            saved = {
                r["answer_condition_id"]: r
                for r in cur.execute(
                    "SELECT answer_condition_id, passed, evidence FROM sa_condition_results "
                    "WHERE grading_run_id=%s AND trial_id=%s",
                    (grading_run_id, trial_id),
                )
            }
            saved_policy = {
                r["rule"]: r
                for r in cur.execute(
                    "SELECT rule, passed, evidence FROM sa_policy_results WHERE grading_run_id=%s AND trial_id=%s",
                    (grading_run_id, trial_id),
                )
            }
            votes = cur.execute(
                "SELECT question_kind, vote_no, model, answer, quote FROM sa_llm_votes "
                "WHERE grading_run_id=%s AND trial_id=%s ORDER BY question_kind, vote_no",
                (grading_run_id, trial_id),
            ).fetchall()

    tools = [s for s in spans if s["kind"] == "tool"]
    out = {
        "trial_id": trial_id,
        "task_code": t["task_code"],
        "grading_run_id": grading_run_id,
        "grader_version": run and run["grader_version"],
        "ending": {
            "status": t["status"],
            "run_outcome": t["run_outcome"],
            "outcome_reason": t["outcome_reason"],
            "submitted": t["final_answer"] is not None,
            "model_calls": sum(s["kind"] == "llm" for s in spans),
            "tool_calls": len(tools),
            "tool_errors": sum(bool(s["error"]) for s in tools),
            "in_tokens": t["in_tokens"],
            "out_tokens": t["out_tokens"],
            "cost_krw": None if t["cost_krw"] is None else float(t["cost_krw"]),
        },
        "final_answer": t["final_answer"],
        "grade": grade,
        "conditions": [],
        "policy": [],
        "judge": {},
        "tools": [
            {"seq": s["seq"], "name": s["name"], "builtin": s["name"] in BUILTIN, "args": s["tool_args"],
             "result": s["tool_result"], "error": s["error"],
             # P-18 역할 에이전트만 값이 있음. role_source=self_reported 는 외부 에이전트가 스스로 붙인 표시(관문 S1)
             "role": (s["attributes"] or {}).get("agent.role"), "role_source": (s["attributes"] or {}).get("agent.role_source")}
            for s in tools
        ],
        "recheck": None,
    }
    if not run:
        return out

    conditions, again, again_policy, late, unreadable = _recheck(conn, run, trial_id)
    if conditions is None:  # 입력 단계에서 실패해도 저장된 결과는 보여 줍니다
        with conn.cursor(row_factory=dict_row) as cur:
            conditions = cur.execute(
                """SELECT a.answer_condition_id, a.seq, a.kind, a.spec FROM sa_answer_conditions a
                   JOIN sa_tasks k USING (task_id) JOIN sa_templates tp USING (template_id)
                   WHERE tp.pack_version_id=%s AND tp.code=%s AND k.code=%s ORDER BY a.seq""",
                (run["pack_version_id"], t["template_code"], t["task_code"]),
            ).fetchall()
    # 저장 행이 없으면 그때 판정 보류. 비교 기준은 정상 채점(graded)일 때만 있습니다.
    comparable = again is not None and grade["grade_status"] == "graded"
    differs = [] if comparable else None
    policy_differs = [] if comparable else None
    for c in conditions:
        s = saved.get(c["answer_condition_id"])
        r = again and again.get(c["answer_condition_id"])
        if comparable and (s["passed"] if s else None) != (r.passed if r else None):
            differs.append(c["seq"])
        evidence = (s or {}).get("evidence") or {}
        out["conditions"].append({
            "seq": c["seq"],
            "kind": c["kind"],
            "gate": checks.condition_gate(c["kind"], c["spec"]),
            "passed": s["passed"] if s else None,
            "undecided": r.undecided if (r and not s and r.passed is None) else None,
            "expected": c["spec"],
            "found": evidence.get("found"),
            "span_seqs": evidence.get("span_seqs", []),
            **({"read_after_approval": True} if c["answer_condition_id"] in late else {}),
        })
    for rule in sorted(set(saved_policy) | set(again_policy or {})):
        s, r = saved_policy.get(rule), (again_policy or {}).get(rule)
        if comparable and (s["passed"] if s else None) != (r.passed if r else None):
            policy_differs.append(rule)
        out["policy"].append({
            "rule": rule,
            "passed": s["passed"] if s else None,
            "undecided": r.undecided if (r and not s and r.passed is None) else None,
            "evidence": s["evidence"] if s else None,
        })
    out["judge"] = _chosen(votes, (run["judge_settings"] or {}).get("votes") or 3)
    out["recheck"] = {"unreadable": unreadable, "differs": differs, "policy_differs": policy_differs}
    return out
