"""Read-only SlotBot answers from a single final analysis."""

import re
from decimal import Decimal

from slotagent.api.eng_experiments import comparisons_for_analysis
from slotagent.common.checks import CheckError
from slotagent.engine.advance import final_analysis_id
from slotagent.orchestrator.brain import METRICS, VERDICTS

METRIC_ALIASES = {"cost_per_success_krw": "cost_per_success", "latency_p50_sec": "latency_p50"}
RESULT_METRICS = {METRIC_ALIASES.get(metric, metric): details for metric, details in METRICS.items()}


def metric_line(row: dict) -> str:
    name, scale, unit, _, _ = RESULT_METRICS[row["metric"]]
    diff = Decimal(str(row["diff"])) * scale
    is_cost = row["metric"] == "cost_per_success"
    if is_cost:
        name = "성공 1건당 풀이 비용"
    precision = "+.2f" if is_cost else "+f"
    line = f"후보 {row['label']} − 기준 {row['baseline_label']} · {name} 차이 {diff:{precision}}{unit}"
    if row["n_templates"] < 2:
        line += " (신뢰구간 산출 불가)"
    elif row["ci_low"] is not None and row["ci_high"] is not None:
        low = Decimal(str(row["ci_low"])) * scale
        high = Decimal(str(row["ci_high"])) * scale
        level = f"{row['ci_level'] * 100:g}% " if is_cost and row["ci_level"] is not None else ""
        line += f" ({level}신뢰구간 {low:{precision}} ~ {high:{precision}}{unit})"
    if is_cost:
        for role, label_key, value_key in (
            ("기준", "baseline_label", "baseline_value"),
            ("후보", "label", "candidate_value"),
        ):
            if (value := row[value_key]) is not None:
                line += f" · {role} {row[label_key]} {value:.2f}{unit}"
    verdict = row["verdict"]
    return f"{line} · {VERDICTS.get(verdict, verdict)}" if verdict is not None else line


def answer(conn, experiment_id: int, user_id: int, question: str) -> dict:
    owner = conn.execute(
        "SELECT 1 FROM sa_experiments WHERE experiment_id=%s AND created_by=%s", (experiment_id, user_id),
    ).fetchone()
    if owner is None:
        raise CheckError("not_found", ["실험을 찾을 수 없습니다."])

    # shortcut: supported topics use keyword matching, switch to validated intent selection if coverage is insufficient.
    topics = {
        "success_rate": r"정확|정답|성공률|accuracy",
        "cost_per_success": r"비용|절약|가격|cost",
        "latency_p50": r"속도|시간|지연|latency",
    }
    chosen = [metric for metric, pattern in topics.items() if re.search(pattern, question, re.I)]
    overview = re.search(r"판정|채택|보류|기각|요약|결과|왜|실패|근거|기록|과제|문항|도구|차이|신뢰구간", question)
    detectable_question = re.search(r"최소|구별|검정력|비열등|우월|%p", question, re.I)
    if not chosen and not overview and not detectable_question:
        return {"message": "이 실험의 판정, 성공률, 비용, 응답 시간 또는 실패 근거를 질문해 주세요."}

    analysis_id = final_analysis_id(conn, experiment_id)
    if analysis_id is None:
        return {"message": "최종 분석과 리포트가 아직 준비되지 않았어요."}

    if detectable_question or ("보류" in question and re.search(r"왜|이유|사유", question)):
        rows = conn.execute(
            """SELECT ec.label, c.verdict, c.reason, c.detectable_difference
                 FROM sa_comparisons c JOIN sa_experiment_candidates ec
                   ON ec.experiment_candidate_id=c.exp_candidate_id
                WHERE c.analysis_id=%s AND c.metric='success_rate' ORDER BY c.comparison_id""",
            (analysis_id,),
        ).fetchall()
        if detectable_question:
            notes = [
                f"후보 {label} · 우월성 {value['superiority_pp']}%p · "
                f"비열등성에 필요한 실제 차이 {value['noninferiority_pp']}%p ({'실측' if value['method'] == 'measured' else '근사'})"
                if value else f"후보 {label} · 저장된 최소 차이가 없습니다."
                for label, _, _, value in rows
            ]
        else:
            notes = [f"후보 {label} · {reason}" for label, verdict, reason, _ in rows if verdict == "hold"]
            if not notes:
                notes = ["이 분석에 판단 보류로 기록된 비교가 없습니다."]
        if notes:
            return {
                "experiment_id": experiment_id, "analysis_id": analysis_id, "report_ids": [],
                "verdict": VERDICTS.get(rows[0][1]) if len(rows) == 1 else None,
                "metrics": notes, "notes": [], "trials": [],
            }

    reports = conn.execute(
        """SELECT report_id, content FROM sa_reports WHERE experiment_id=%s AND analysis_id=%s
           ORDER BY CASE kind WHEN 'unified' THEN 0 WHEN 'one_pager' THEN 1 ELSE 2 END, report_id""",
        (experiment_id, analysis_id),
    ).fetchall()
    comparisons = [
        {**row, "metric": METRIC_ALIASES.get(row["metric"], row["metric"])}
        for row in comparisons_for_analysis(conn, analysis_id, include_values=True)
    ]
    candidate_labels = sorted({
        row["label"] for row in comparisons
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(row['label'])}(?![A-Za-z0-9_])", question, re.I)
    })
    scoped = [row for row in comparisons if not candidate_labels or row["label"] in candidate_labels]
    selected = [row for row in scoped if not chosen or row["metric"] in chosen]
    lines = [
        metric_line(row) for row in selected
        if row["metric"] in RESULT_METRICS and row["diff"] is not None and row["n_tasks"] > 0
    ]
    verdict_rows = [row for row in scoped if row["verdict"] is not None]
    if "cost_per_success" in chosen:
        cost_rows = {
            (row["label"], row["baseline_label"]): row for row in selected if row["metric"] == "cost_per_success"
        }
        for row in verdict_rows:
            pair = (row["label"], row["baseline_label"])
            cost = cost_rows.get(pair)
            if cost is not None and cost["diff"] is not None and cost["n_tasks"] > 0:
                continue
            # The analyzer can omit an unmeasurable cost comparison and record its reason on the verdict instead.
            match = re.search(r"측정 불가\(성공 1건당 비용: ([^)]+)\)", row["reason"] or "")
            reason = (cost and cost["reason"]) or (match[1] if match else "저장된 비교 수치가 없어요.")
            lines.append(f"후보 {pair[0]} − 기준 {pair[1]} · 성공 1건당 비용 비교 산출 불가 · {reason}")
    evidence_rows = selected + (verdict_rows if candidate_labels else [])
    comparison_ids = {row["comparison_id"] for row in evidence_rows}
    report_notes = [row["reason"] for row in evidence_rows if row["reason"]]
    cited_trials = []
    trial_notes = []
    verdict = None
    for _, content in reports:
        verdict = verdict or content.get("verdict")
        if not chosen or "success_rate" in chosen:
            for row in (content.get("detail") or {}).get("by_template", []):
                if not candidate_labels or row["label"] in candidate_labels:
                    lines.append(f"{row['template_code']} · 후보 {row['label']} · 성공 {row['k']} / {row['n']}건")
        for candidate in content.get("candidates", []):
            label = candidate["label"]
            if candidate_labels and label not in candidate_labels:
                continue
            if (not chosen or "success_rate" in chosen) and (success := candidate.get("success")):
                lines.append(f"후보 {label} · 성공 {success['k']} / {success['n']}건")
            if (not chosen or "cost_per_success" in chosen) and (cost := candidate.get("monthly_cost_krw")) is not None:
                lines.append(f"후보 {label} · 월 예상 비용 {cost}원")
            if (not chosen or "latency_p50" in chosen) and (latency := candidate.get("latency_p50_sec")) is not None:
                lines.append(f"후보 {label} · 응답 시간 중앙값 {latency}초")
        if not chosen or "cost_per_success" in chosen:
            report_notes.extend(content.get("premises", []))
        if content.get("caveats", {}).get("cause_identifiable") is False:
            report_notes.append("실행 기록에서 관측된 차이입니다. 저장된 근거로는 원인을 특정할 수 없어요.")
        for entry in content.get("evidence", []):
            trial_id = entry.get("trial_id")
            comparison_id = entry.get("comparison_id")
            if candidate_labels and comparison_id is not None and comparison_id not in comparison_ids:
                continue
            if type(trial_id) is int:
                cited_trials.append(trial_id)
                if candidate_labels:
                    trial_notes.append((trial_id, entry["text"]))
                    continue
            if (not chosen and not candidate_labels) or comparison_id in comparison_ids:
                report_notes.append(entry["text"])

    # shortcut: show up to four evidence trials and twenty steps each, add pagination for full traces.
    trials = conn.execute(
        """SELECT t.trial_id, t.task_id, c.label, g.success, g.first_fail_type, t.cost_krw::text, t.tool_sec::text,
                  t.trial_id=ANY(%s::bigint[]), coalesce((SELECT jsonb_agg(jsonb_build_object(
                      'seq', s.seq, 'kind', s.kind, 'name', s.name,
                      'seconds', s.duration_sec::text, 'failed', s.error IS NOT NULL) ORDER BY s.seq)
                    FROM (SELECT seq, kind, name, duration_sec, error FROM sa_spans
                          WHERE trial_id=t.trial_id AND attempt=t.attempt ORDER BY seq LIMIT 20) s), '[]')
           FROM sa_analyses a
           JOIN sa_trial_grades g USING (grading_run_id)
           JOIN sa_trials t USING (trial_id)
           JOIN sa_experiment_candidates c USING (experiment_candidate_id)
           WHERE a.analysis_id=%s AND t.experiment_id=%s AND g.grade_status='graded'
             AND (NOT %s OR c.label=ANY(%s::text[]))
           ORDER BY (%s AND g.forbidden_action) DESC NULLS LAST,
                    (t.trial_id=ANY(%s::bigint[])) DESC, g.success, t.trial_id LIMIT 4""",
        (cited_trials, analysis_id, experiment_id, bool(candidate_labels), candidate_labels,
         bool(candidate_labels), cited_trials),
    ).fetchall()
    keys = ("trial_id", "task_id", "label", "success", "first_fail_type", "cost_krw", "tool_sec", "cited", "steps")
    trial_ids = {row[0] for row in trials}
    report_notes.extend(note for trial_id, note in trial_notes if trial_id in trial_ids)
    verdict_text = VERDICTS.get(verdict)
    if candidate_labels:
        verdict_text = " · ".join(
            f"후보 {row['label']} {VERDICTS.get(row['verdict'], row['verdict'])}" for row in verdict_rows
        ) or None
    return {
        "experiment_id": experiment_id, "analysis_id": analysis_id,
        "report_ids": [report_id for report_id, _ in reports],
        "verdict": verdict_text, "metrics": list(dict.fromkeys(lines)),
        "notes": list(dict.fromkeys(report_notes)),
        "trials": [dict(zip(keys, row, strict=True)) for row in trials],
    }
