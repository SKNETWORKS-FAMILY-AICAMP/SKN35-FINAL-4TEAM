"""최종 분석 결과로 파일럿 리포트를 만들고 저장한다."""

from collections import Counter

from psycopg.types.json import Jsonb

from slotagent.common.contracts import validate
from slotagent.stats.analyze import _read_pair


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
        evidence.append({"comparison_id": cid, "text": f"{result} · {scope} · {interval} · {decision}: {reason}"})
        if not headline or priority.index(decision) > priority.index(verdict):
            verdict, headline = decision, reason

    content = {
        "schema_version": 1,
        "kind": kind,
        "light": {"adopt": "green", "conditional": "yellow", "hold": "yellow", "reject": "red"}[verdict],
        "verdict": verdict,
        "headline": headline[:120],
        "candidates": list(candidates.values()),
        "evidence": evidence,
        "caveats": {"exploratory": exploratory, "grader_validated": grader_validated},
    }
    if kind in ("detail", "unified"):
        content["detail"] = {
            "by_template": [],
            "in_scope": {"common_templates": 0, "by_candidate": {}},
            "fail_types": {},
            "tool_time_top": [],
        }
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
