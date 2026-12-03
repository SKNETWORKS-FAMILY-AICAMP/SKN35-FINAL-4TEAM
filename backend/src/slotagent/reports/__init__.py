"""최종 분석 결과로 파일럿 리포트를 만들고 저장한다."""

from collections import Counter, defaultdict

from psycopg.types.json import Jsonb

from slotagent.common.contracts import validate
from slotagent.stats.analyze import _read_pair
from slotagent.stats.exclusion_diagnostics import (
    env_retry_history,
    final_errors,
    pair_error_sides,
    unit_errors,
)


def _details(conn, grading_run_id, candidate_count, evidence):
    grades = conn.execute(
        """SELECT ec.label, template.code, g.trial_id, g.success, g.out_of_scope, g.first_fail_type,
                  ec.template_scope->>template.code
             FROM sa_trial_grades g
             JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
             JOIN sa_tasks task USING (task_id)
             JOIN sa_templates template USING (template_id)
            WHERE g.grading_run_id = %s AND g.grade_status = 'graded'
            ORDER BY ec.label, template.code, g.trial_id""", (grading_run_id,),
    ).fetchall()
    seen = defaultdict(set)
    excluded = set()
    for label, template, _, _, out, _, scope in grades:
        seen[template].add(label)
        if out or scope == "out_of_scope":
            excluded.add(template)
    common = {template for template, labels in seen.items() if len(labels) == candidate_count} - excluded
    templates = defaultdict(Counter)
    scopes = defaultdict(Counter)
    failures = defaultdict(Counter)
    for label, template, trial_id, success, out, failure, _ in grades:
        row = templates[label, template]
        row["k"] += int(success)
        row["n"] += 1
        row["out_of_scope"] += int(out)
        scopes[label]["out_of_scope"] += int(out)
        scopes[label]["n_all"] += 1
        scopes[label]["k_common"] += int(success and template in common)
        scopes[label]["n_common"] += int(template in common)
        if failure:
            failures[label][failure] += 1
            if failures[label][failure] == 1:
                evidence.append({"trial_id": trial_id, "text": f"{label} · {template} · 첫 실패 유형: {failure}"})

    tools = conn.execute(
        """SELECT s.name, ec.label, count(*), percentile_cont(0.5) WITHIN GROUP (ORDER BY s.duration_sec),
                  sum(s.duration_sec)::float8
             FROM sa_trial_grades g
             JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
             JOIN sa_spans s ON s.trial_id = t.trial_id AND s.attempt = t.attempt
            WHERE g.grading_run_id = %s AND g.grade_status = 'graded' AND s.kind = 'tool'
            GROUP BY s.name, ec.label ORDER BY 5 DESC, 1, 2 LIMIT 10""", (grading_run_id,),
    ).fetchall()
    return {
        "by_template": [
            {"label": label, "template_code": template, **counts}
            for (label, template), counts in templates.items()
        ],
        "in_scope": {"common_templates": len(common), "by_candidate": dict(scopes)},
        "fail_types": dict(failures),
        "tool_time_top": [
            {"tool": tool, "label": label, "calls": calls, "median_sec": median, "total_sec": total}
            for tool, label, calls, median, total in tools
        ],
    }


def build(conn, analysis_id: int, kind: str) -> dict:
    analysis = conn.execute(
        """SELECT a.experiment_id, a.grading_run_id, e.reps, e.exploratory,
                  d.validated_at IS NOT NULL
             FROM sa_analyses a JOIN sa_experiments e USING (experiment_id)
             JOIN sa_pack_versions p USING (pack_version_id)
             JOIN sa_domains d USING (domain_code)
            WHERE a.analysis_id = %s AND NOT a.is_interim""",
        (analysis_id,),
    ).fetchone()
    if analysis is None:
        raise ValueError(f"최종 분석을 찾을 수 없습니다: {analysis_id}")

    existing = conn.execute(
        "SELECT content FROM sa_reports WHERE analysis_id = %s AND kind = %s",
        (analysis_id, kind),
    ).fetchone()
    if existing is not None:
        return existing[0]

    experiment_id, grading_run_id, reps, exploratory, grader_validated = analysis
    comparisons = conn.execute(
        """SELECT comparison_id, baseline_id, exp_candidate_id, diff, ci_low, ci_high,
                  ci_level, n_tasks, n_templates, verdict, reason
             FROM sa_comparisons WHERE analysis_id = %s AND metric = 'success_rate'
            ORDER BY comparison_id""",
        (analysis_id,),
    ).fetchall()
    if not comparisons:
        raise ValueError(f"성공률 비교 결과가 없습니다: {analysis_id}")

    candidates = {
        ec: {"label": label, "name": name, "role": role}
        for ec, label, name, role in conn.execute(
            """SELECT ec.experiment_candidate_id, ec.label, c.name, ec.role
                 FROM sa_experiment_candidates ec JOIN sa_candidates c USING (candidate_id)
                WHERE ec.experiment_id = %s ORDER BY ec.label""",
            (experiment_id,),
        ).fetchall()
    }
    evidence = []
    exclusion_labels = {
        "not_finished": "미완료", "env_error": "환경 오류", "ungraded": "미채점",
        "grader_error": "채점 오류", "undecidable": "판정 불가", "missing_candidate": "후보 풀이 누락",
    }
    # 여러 후보가 있으면 각 비교의 판정은 근거에 남기고 대표 판정은 가장 보수적인 값으로 표시한다.
    priority = ("adopt", "conditional", "hold", "reject")
    verdict, headline = "adopt", ""
    # 후보별 오류 발생(최종 풀이)은 짝 제외와 따로 센다. 원인·책임은 정하지 않는다.
    errors = unit_errors(conn, grading_run_id)
    error_counts = final_errors(conn, grading_run_id, errors)
    retries = env_retry_history(conn, grading_run_id)
    for cid, base, candidate, diff, lo, hi, level, tasks, templates, decision, reason in comparisons:
        units, pair, _ = _read_pair(conn, grading_run_id, experiment_id, base, candidate, reps)
        a, b = candidates[base]["label"], candidates[candidate]["label"]
        if tasks:
            import numpy as np

            rate_a = np.nanmean(pair.succ_b, axis=1).mean()
            rate_b = np.nanmean(pair.succ_c, axis=1).mean()
            result = f"{a} {rate_a:.1%}, {b} {rate_b:.1%}, 차이({b}−{a}) {diff * 100:+.1f}%p"
        else:
            result = f"{a} / {b} 비교 데이터 없음"
        interval = (
            f"{level:.1%} 신뢰구간 [{lo * 100:+.1f}, {hi * 100:+.1f}]%p"
            if templates >= 2 else "신뢰구간 산출 불가"
        )
        total_templates = len({template for _, _, _, _, template in units})
        excluded = Counter(cause for _, _, included, cause, _ in units if not included)
        scope = f"{total_templates}개 유형 중 {templates}개 포함"
        for cause, count in sorted(excluded.items()):
            scope += f" · {exclusion_labels.get(cause, cause)} 비교 쌍 {count}건 제외"
        if excluded:
            sides = pair_error_sides(units, errors, base, candidate)
            scope += (f" · 제외 쌍의 오류 발생 위치: {a}만 {sides['baseline_only']}건, {b}만 {sides['candidate_only']}건, "
                      f"양쪽 {sides['both']}건")
            if sides["neither"]:
                scope += f", 풀이 오류 없음 {sides['neither']}건"
            parts = [f"{label} {exclusion_labels.get(cause, cause)} {count}건"
                     for label in (a, b) for cause, count in error_counts[label].items() if count]
            if parts:
                scope += " · 후보별 오류 발생(최종 풀이): " + ", ".join(parts)
        recovered = [f"{label} {retries[label]['recovered']}건" for label in (a, b) if retries[label]["recovered"]]
        if recovered:
            scope += " · 환경 오류 뒤 재실행으로 복구: " + ", ".join(recovered)
        evidence.append({"comparison_id": cid, "text": f"{result} · {scope} · {interval} · {decision}: {reason}"})
        if not headline or priority.index(decision) > priority.index(verdict):
            verdict, headline = decision, reason

    content = {
        "schema_version": 1,
        "kind": kind,
        "verdict": verdict,
        "headline": headline[:120],
        "candidates": list(candidates.values()),
        "evidence": evidence,
        "caveats": {"exploratory": exploratory, "grader_validated": grader_validated},
    }
    if kind in ("detail", "unified"):
        content["detail"] = _details(conn, grading_run_id, len(candidates), evidence)
    validate("report_content", content)
    row = conn.execute(
        """INSERT INTO sa_reports (experiment_id, analysis_id, kind, content)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (analysis_id, kind) DO NOTHING RETURNING content""",
        (experiment_id, analysis_id, kind, Jsonb(content)),
    ).fetchone()
    if row is None:
        row = conn.execute(
            "SELECT content FROM sa_reports WHERE analysis_id = %s AND kind = %s",
            (analysis_id, kind),
        ).fetchone()
    return row[0]
