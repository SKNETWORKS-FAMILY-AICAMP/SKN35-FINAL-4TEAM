"""후보별 오류 발생 진단 — 통계의 짝 제외 판정과 독립적인 읽기 전용 집계.

analysis_units() 는 (문항, 반복) 짝마다 대표 제외 사유 하나만 돌려준다(짝 단위 비교에 필요한 설계).
이 모듈은 같은 범위의 원본 풀이·채점 행을 후보별로 다시 읽어 "어느 후보의 최종 풀이에서 어떤 오류가
발생했는지"를 센다. 원인·책임을 정하지 않는다(환경 오류가 B 실행 중 났다고 B 탓은 아님).

- 성공률·신뢰구간 계산에 쓰지 않는다. agent_error·timeout 은 오류가 아니라 실패로 세는 결과라 여기서 세지 않는다.
- 한 풀이에서 여러 사유가 나오면 모두 센다. 그래서 후보별 합계가 제외된 짝 수와 같을 필요가 없다.
- analyze.exclusions.by_candidate(짝 제외로 분석에서 빠진 풀이 수)의 의미는 바꾸지 않는다.
- DB·계약 변경 없음. 
"""

from collections import Counter, defaultdict

ERROR_REASONS = ("not_finished", "env_error", "ungraded", "grader_error", "undecidable")

# 채점 범위(grading run 의 upto_batch_no) 안 계획 풀이 = analysis_units() 와 같은 범위
_SCOPE = """
  WITH gr AS (
    SELECT experiment_id, upto_batch_no FROM sa_grading_runs WHERE grading_run_id = %(gr)s
  )
"""


def classify_final_error(run_outcome, grade_status, judge_status, *, has_trial=True) -> list[str]:
    """한 후보의 최종 풀이 상태 → 제외 관련 오류 목록. 우선순위는 analysis_units() 와 같은 순서지만
    진단용이라 겹치는 사유를 모두 남긴다(DB 제약상 grader_error 와 undecidable 은 같이 저장되지 않음)."""
    if not has_trial or run_outcome is None:
        return ["not_finished"]
    if run_outcome == "env_error":
        return ["env_error"]          # 환경 오류 풀이는 채점하지 않으므로 ungraded 로 다시 세지 않음
    if grade_status is None:
        return ["ungraded"]
    reasons = []
    if grade_status == "grader_error":
        reasons.append("grader_error")
    if judge_status == "undecidable":
        reasons.append("undecidable")
    return reasons


def unit_errors(conn, grading_run_id: int) -> dict:
    """{(task_id, rep): {experiment_candidate_id: [사유...]}} — 기준·후보(variant 제외)의 최종 풀이 기준."""
    rows = conn.execute(
        _SCOPE + """
        SELECT p.experiment_candidate_id, p.task_id, p.rep, e.trial_id, e.run_outcome, g.grade_status, g.judge_status
          FROM sa_trials p
          JOIN gr ON gr.experiment_id = p.experiment_id
          JOIN sa_experiment_candidates ec ON ec.experiment_candidate_id = p.experiment_candidate_id
          LEFT JOIN sa_effective_trials e
            ON e.experiment_candidate_id = p.experiment_candidate_id AND e.task_id = p.task_id AND e.rep = p.rep
          LEFT JOIN sa_trial_grades g ON g.trial_id = e.trial_id AND g.grading_run_id = %(gr)s
         WHERE p.run_no = 1
           AND (gr.upto_batch_no IS NULL OR p.batch_no <= gr.upto_batch_no)
           AND ec.role IN ('baseline', 'candidate')
         ORDER BY p.task_id, p.rep, p.experiment_candidate_id""",
        {"gr": grading_run_id},
    ).fetchall()
    out: dict = defaultdict(dict)
    for ec, task_id, rep, trial_id, outcome, grade, judge in rows:
        out[task_id, rep][ec] = classify_final_error(outcome, grade, judge, has_trial=trial_id is not None)
    return dict(out)


def _labels(conn, grading_run_id: int) -> dict[int, str]:
    return dict(conn.execute(
        """SELECT ec.experiment_candidate_id, ec.label
             FROM sa_experiment_candidates ec JOIN sa_grading_runs g ON g.experiment_id = ec.experiment_id
            WHERE g.grading_run_id = %s AND ec.role IN ('baseline', 'candidate')
            ORDER BY ec.label""", (grading_run_id,),
    ).fetchall())


def final_errors(conn, grading_run_id: int, errors: dict | None = None) -> dict[str, dict[str, int]]:
    """후보 label → {사유: 최종 풀이 건수}. 오류가 0건인 후보·사유도 0으로 넣는다."""
    errors = unit_errors(conn, grading_run_id) if errors is None else errors
    labels = _labels(conn, grading_run_id)
    counts = {ec: Counter() for ec in labels}
    for by_candidate in errors.values():
        for ec, reasons in by_candidate.items():
            counts.setdefault(ec, Counter()).update(reasons)
    return {labels[ec]: {r: counts[ec][r] for r in ERROR_REASONS} for ec in sorted(labels, key=labels.get)}


def pair_error_sides(units, errors: dict, baseline_id: int, candidate_id: int) -> dict[str, int]:
    """analysis_units() 에서 빠진 짝마다 오류가 어느 쪽 최종 풀이에서 발생했는지.
    units = analyze._read_pair 의 units 행 (task_id, rep, included, reason, template_id).
    neither = 양쪽 풀이 모두 오류 없음(예: missing_candidate)."""
    out = {"excluded_pairs": 0, "baseline_only": 0, "candidate_only": 0, "both": 0, "neither": 0}
    for task_id, rep, included, _, _ in units:
        if included:
            continue
        out["excluded_pairs"] += 1
        sides = errors.get((task_id, rep), {})
        a, b = bool(sides.get(baseline_id)), bool(sides.get(candidate_id))
        out["both" if a and b else "baseline_only" if a else "candidate_only" if b else "neither"] += 1
    return out


def env_retry_history(conn, grading_run_id: int) -> dict[str, dict[str, int]]:
    """후보 label → 환경 오류 재실행 이력(채점 범위 안 (문항, 반복) 단위).
    env_error_units: 한 번이라도 환경 오류가 난 단위, recovered: 재실행 뒤 최종 풀이가 환경 오류가 아님
    (정답이라는 뜻은 아님), still_env_error: 최종도 환경 오류(짝 제외 대상), env_error_runs: 환경 오류 실행 수."""
    labels = _labels(conn, grading_run_id)
    out = {label: {"env_error_units": 0, "recovered": 0, "still_env_error": 0, "env_error_runs": 0}
           for label in sorted(labels.values())}
    rows = conn.execute(
        _SCOPE + """
        SELECT t.experiment_candidate_id,
               count(*) FILTER (WHERE t.run_outcome = 'env_error') AS env_runs,
               (array_agg(t.run_outcome ORDER BY t.run_no DESC)
                  FILTER (WHERE t.status IN ('finished', 'error')))[1] AS last_outcome
          FROM sa_trials t
          JOIN gr ON gr.experiment_id = t.experiment_id
         WHERE gr.upto_batch_no IS NULL OR t.batch_no <= gr.upto_batch_no
         GROUP BY t.experiment_candidate_id, t.task_id, t.rep
        HAVING count(*) FILTER (WHERE t.run_outcome = 'env_error') > 0""",
        {"gr": grading_run_id},
    ).fetchall()
    for ec, env_runs, last in rows:
        if ec not in labels:
            continue
        row = out[labels[ec]]
        row["env_error_units"] += 1
        row["env_error_runs"] += env_runs
        row["still_env_error" if last == "env_error" else "recovered"] += 1
    return out
