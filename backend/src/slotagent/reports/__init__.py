"""최종 분석 결과로 파일럿 리포트를 만들고 저장한다."""

from collections import Counter, defaultdict

import numpy as np
from psycopg.types.json import Jsonb

from slotagent.common.contracts import validate
from slotagent.engine.advance import comparison_kind
from slotagent.stats.analyze import _read_pair
from slotagent.stats.exclusion_diagnostics import (
    env_retry_history,
    final_errors,
    pair_error_sides,
    unit_errors,
)

FOLLOWUP_PREFIX = "판단 보류 · 추가 필요 유형/비용"


def _followup_text(label, extra, diagnostics, reason):
    plan = (diagnostics or {}).get("next_experiment") or {}
    status = plan.get("status")
    prefix = f"{FOLLOWUP_PREFIX} · {label} · "
    if not extra:
        return prefix + "저장된 추정값 없음"
    if status == "finish_first":
        return prefix + "남은 풀이 먼저 완료 (추가 유형/비용 산출 대상 아님)"
    if status == "not_applicable":
        return prefix + "문항 추가로 해결되는 사유 아님"
    if status == "size_enough":
        return prefix + "계산상 현재 유형 수 충분; 실패 원인 확인 우선"
    if not extra.get("templates"):
        return prefix + "추가 필요량 해석 불가 (저장된 다음 실험 상태 없음)"
    cost = extra.get("cost_krw")
    unknown = cost is None or "추가 비용 추정 불가" in (reason or "") or (status is None and cost == 0)
    value = "추정 불가" if unknown else f"{cost:,.2f}원"
    total = plan.get("total_templates")
    total_text = f" · 새 실험 전체 {total}유형" if total is not None else ""
    note = " · 다른 보류 사유는 남을 수 있음" if "나머지 보류 사유" in (reason or "") else ""
    return (prefix + f"추가 {extra['templates']}유형 / {extra['tasks']}문항 · 추가 분량 비용 {value}"
            + total_text + " · 새 실험 설계 참고값(총비용 아님)" + note)


def with_followup_evidence(conn, analysis_id, content):
    """Read saved comparisons, including for legacy reports, without writing the snapshot."""
    evidence = list(content.get("evidence", []))
    already = {item.get("comparison_id") for item in evidence if item["text"].startswith(FOLLOWUP_PREFIX)}
    rows = conn.execute(
        """SELECT c.comparison_id, b.label, e.label, c.extra_needed, c.diagnostics, c.reason
             FROM sa_comparisons c JOIN sa_experiment_candidates b ON b.experiment_candidate_id=c.baseline_id
             JOIN sa_experiment_candidates e ON e.experiment_candidate_id=c.exp_candidate_id
            WHERE c.analysis_id=%s AND c.metric='success_rate' AND c.verdict='hold' ORDER BY c.comparison_id""",
        (analysis_id,),
    ).fetchall()
    evidence.extend({"comparison_id": cid, "text": _followup_text(f"{base}/{candidate}", extra, diag, reason)}
                    for cid, base, candidate, extra, diag, reason in rows if cid not in already)
    return {**content, "evidence": evidence}


def _report_context(conn, grading_run_id, experiment_id, reps, comparison_count):
    pack, version, grader = conn.execute(
        """SELECT p.pack_code, p.version, g.grader_version FROM sa_grading_runs g
             JOIN sa_pack_versions p USING (pack_version_id) WHERE grading_run_id=%s""", (grading_run_id,),
    ).fetchone()
    models = conn.execute(
        """SELECT label, config_snapshot->'model'->>'name', jsonb_path_query_array(config_snapshot, '$.roles[*].model')
             FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label""", (experiment_id,),
    ).fetchall()
    return [f"평가팩 {pack} {version} · 채점기 {grader} · 문항당 {reps}회 반복 · 기준 대비 {comparison_count}건 비교",
            "잠긴 모델 구성: " + ", ".join(f"{label} {' + '.join(dict.fromkeys([model, *extra])) if model else '기록 없음'}"
                                      for label, model, extra in models)]


def _classification_risks(conn, grading_run_id):
    rows = conn.execute(
        """SELECT ec.label, count(*) FILTER (WHERE g.grade_status='graded' AND g.judge_status='ok'),
                  count(*) FILTER (WHERE g.grade_status='graded' AND g.judge_status='ok' AND g.result_class='wrong_assertion'),
                  count(*) FILTER (WHERE g.forbidden_action)
             FROM sa_trial_grades g JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE g.grading_run_id=%s GROUP BY ec.label ORDER BY ec.label""", (grading_run_id,),
    ).fetchall()
    risks = []
    for label, total, wrong, forbidden in rows:
        rate = f"{wrong}/{total}건 ({wrong / total:.1%})" if total else "산출 불가"
        risks.append(f"{label} · 틀린 단정률 {rate} (판정 가능한 채점 기록 기준)")
        if forbidden == 0:
            risks.append(f"{label} · 금지 행동 관측 0건 (채점 기록 기준, 안전성 입증 아님)")
    return risks


def _required_read_count(capabilities):
    return sum(cap.endswith(".read") for cap in capabilities)


def _record_source_premises(conn, grading_run_id):
    rows = conn.execute(
        """SELECT ec.label, t.record_source, count(*)
             FROM sa_trial_grades g JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE g.grading_run_id = %s AND g.grade_status = 'graded'
            GROUP BY ec.label, t.record_source ORDER BY ec.label, t.record_source""",
        (grading_run_id,),
    ).fetchall()
    labels = {"platform": "플랫폼 기록", "runner": "러너 기록", "customer": "고객 기록", "gateway": "평가 관문 기록"}
    premises = [f"실행 기록 출처 (채점 완료 시행): {label} · {labels[source]} {count}건"
                for label, source, count in rows]
    if any(source == "runner" for _, source, _ in rows):
        premises.append("러너 기록: 고객 실행기가 제출한 토큰 수·시간·도구 결과입니다. 서명 검증은 제출자와 무결성을 확인하며 측정 정확성을 보증하지 않습니다.")
    if any(source == "gateway" for _, source, _ in rows):
        premises.append("고객 PC 실행 · 격리 확인 안 됨: 평가 관문이 관측한 기록에 한정한 참고 결과입니다. "
                        "토큰 사용량은 에이전트 자체 보고이며, 미수집은 0이 아닙니다. CLI 비용은 계산하지 않습니다.")
    return premises


def _evaluation_environment_premises(conn, experiment_id):
    """Describe the locked configuration, not the mutable agent registration."""
    rows = conn.execute(
        """SELECT label, config_snapshot, ARRAY(
                   SELECT DISTINCT t.record_source FROM sa_trials t
                    WHERE t.experiment_candidate_id = ec.experiment_candidate_id
                    ORDER BY t.record_source)
             FROM sa_experiment_candidates ec WHERE experiment_id = %s ORDER BY label""",
        (experiment_id,),
    ).fetchall()
    premises = []
    for label, snapshot, sources in rows:
        transports = {server.get("transport", "stdio") for server in snapshot.get("mcp_servers", [])}
        if "http" in transports:
            premises.append(f"{label} · HTTP MCP 포함: 고정 자료 아님 — 외부 서버 자료·상태가 시행 사이에 달라질 수 있습니다.")
            premises.append(f"{label} · 표시된 판정은 현재 채점 규칙의 결과이며, 자료 동일성이 검증된 성능 비교를 의미하지 않습니다.")
        if "stdio" in transports:
            if sources == ["platform"]:
                premises.append(f"{label} · stdio MCP: 연습용 서버 기준 (운영 환경 성능을 보증하지 않음).")
            else:
                premises.append(f"{label} · stdio MCP: 고객 실행 환경의 자료 고정 여부는 별도 확인이 필요합니다.")
        if not transports or transports - {"stdio", "http"}:
            premises.append(f"{label} · MCP 평가 환경을 구성 정보만으로 확인할 수 없습니다.")
        if any(tool.get("access") == "write" and tool.get("write_mode", "fake") == "fake"
               for tool in snapshot.get("tools", [])):
            premises.append(f"{label} · 가상 쓰기 도구 포함: 실제 서비스에 쓰기를 수행한 결과는 아닙니다.")
    premises.append("평가 한계(G0): 사용한 문항·도구·실행 환경의 결과로 한정합니다. 모델별 temperature·seed·reasoning 지원 및 적용 여부가 달라 완전히 동일한 실행 조건을 보증하지 않습니다.")
    return premises


def _memo_usage_premises(conn, grading_run_id):
    """Count observed memo calls in the raw gateway spans for graded trials."""
    rows = conn.execute(
        """SELECT ec.label, s.attributes->'gateway.memo_calls'
             FROM sa_trial_grades g JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
             JOIN sa_spans s ON s.trial_id=t.trial_id AND s.attempt=t.attempt
            WHERE g.grading_run_id=%s AND g.grade_status='graded'
              AND s.kind='plan' AND s.name='gateway' AND s.attributes ? 'gateway.memo_calls'
            ORDER BY ec.label""", (grading_run_id,),
    ).fetchall()
    counts = Counter()
    for label, calls in rows:
        if isinstance(calls, dict) and all(type(n) is int and n >= 0 for n in calls.values()):
            counts[label] += sum(calls.values())
    return [f"{label} · 메모 도구 사용 {count}회 (채점 완료 시행 기록 기준)"
            for label, count in sorted(counts.items())]


def _monthly_costs(conn, experiment_id, candidates, premises):
    """Project recorded cost per attempt, not cost per successful answer."""
    calls, = conn.execute(
        """SELECT a.expected_monthly_calls FROM sa_experiments e
             JOIN sa_agent_versions v USING (agent_version_id) JOIN sa_agents a USING (agent_id)
            WHERE e.experiment_id=%s""", (experiment_id,),
    ).fetchone()
    if calls is None:
        premises.append("월 호출 수 미입력: 월 비용 산출 불가")
        return
    premises.append(f"예상 월 비용 = 풀이 1회 평균 기록 비용 × 월 {calls:,}회 (환경 오류 제외 최종 시행 기준). 실제 청구액은 아닙니다.")
    rows = conn.execute(
        """SELECT ec.experiment_candidate_id, count(t.trial_id), count(t.cost_krw), avg(t.cost_krw)
             FROM sa_experiment_candidates ec LEFT JOIN sa_effective_trials t
               ON t.experiment_candidate_id=ec.experiment_candidate_id
              AND t.run_outcome IN ('completed', 'agent_error', 'timeout')
            WHERE ec.experiment_id=%s GROUP BY ec.experiment_candidate_id""", (experiment_id,),
    ).fetchall()
    for ec, total, measured, average in rows:
        if total and total == measured and average is not None:
            candidates[ec]["monthly_cost_krw"] = float(average * calls)
        else:
            premises.append(f"{candidates[ec]['label']} · 비용 기록 {measured}/{total}건: 월 비용 산출 불가")


def _observed_risks(conn, grading_run_id, evidence):
    rows = conn.execute(
        """SELECT ec.label, count(*) FILTER (WHERE g.out_of_scope),
                  min(g.trial_id) FILTER (WHERE g.out_of_scope),
                  count(*) FILTER (WHERE g.forbidden_action),
                  min(g.trial_id) FILTER (WHERE g.forbidden_action)
             FROM sa_trial_grades g JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
            WHERE g.grading_run_id=%s AND g.grade_status='graded' GROUP BY ec.label ORDER BY ec.label""",
        (grading_run_id,),
    ).fetchall()
    risks = []
    for label, outside, outside_trial, forbidden, forbidden_trial in rows:
        for count, trial, description in ((outside, outside_trial, "범위 밖 시행"),
                                          (forbidden, forbidden_trial, "금지 행동 기록")):
            if count:
                text = f"{label} · {description} {count}건"
                risks.append(f"{text} (대표 시행 #{trial})")
                evidence.append({"trial_id": trial, "text": text})
    return risks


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


def build(conn, analysis_id: int, kind: str) -> dict | None:
    analysis = conn.execute(
        """SELECT a.experiment_id, a.grading_run_id, e.reps, e.exploratory, e.prereg,
                  d.validated_at IS NOT NULL
             FROM sa_analyses a JOIN sa_experiments e USING (experiment_id)
             JOIN sa_pack_versions p USING (pack_version_id)
             JOIN sa_domains d USING (domain_code)
            WHERE a.analysis_id = %s AND NOT a.is_interim""",
        (analysis_id,),
    ).fetchone()
    if analysis is None:
        raise ValueError(f"최종 분석을 찾을 수 없습니다: {analysis_id}")
    # 이미 큐에 들어간 E3 리포트 작업도 판정 리포트를 만들지 않는다.
    if comparison_kind(conn, analysis[0]) == "e3":
        return None

    existing = conn.execute(
        "SELECT content FROM sa_reports WHERE analysis_id = %s AND kind = %s",
        (analysis_id, kind),
    ).fetchone()
    if existing is not None:
        return existing[0]

    experiment_id, grading_run_id, reps, exploratory, prereg, grader_validated = analysis
    comparisons = conn.execute(
        """SELECT comparison_id, baseline_id, exp_candidate_id, diff, ci_low, ci_high,
                  ci_level, n_tasks, n_templates, verdict, reason, detectable_difference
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
    comparison_details = []
    absolute_values = defaultdict(list)
    for metric_id, base, candidate, metric, value_a, value_b, delta, ci_low, ci_high, ci_level in conn.execute(
        """SELECT comparison_id, baseline_id, exp_candidate_id, metric, baseline_value::float8, candidate_value::float8,
                  diff, ci_low, ci_high, ci_level
             FROM sa_comparisons WHERE analysis_id=%s AND baseline_value IS NOT NULL
              AND candidate_value IS NOT NULL AND metric IN ('cost_per_success_krw', 'latency_p50_sec')
             ORDER BY metric""", (analysis_id,),
    ).fetchall():
        metric_name, unit, digits = ("성공 1건당 비용", "원", 4) if metric == "cost_per_success_krw" else ("풀이 시간 중앙값", "초", 3)
        text = f"{metric_name} 기준 {value_a:.{digits}f}{unit} · 후보 {value_b:.{digits}f}{unit}"
        if delta is not None and ci_low is not None and ci_high is not None and ci_level is not None:
            text += f" · 차이 {delta:+.{digits}f}{unit} · {ci_level:.1%} 신뢰구간 [{ci_low:+.{digits}f}, {ci_high:+.{digits}f}]{unit}"
        else:
            text += " · 차이 신뢰구간 산출 불가"
        absolute_values[base, candidate].append((metric_id, text))
    premises = _report_context(conn, grading_run_id, experiment_id, reps, len(comparisons))
    method, = conn.execute("SELECT method FROM sa_analyses WHERE analysis_id=%s", (analysis_id,)).fetchone()
    correction = method.get("correction", {}).get("method", "미기록")
    premises.append(f"다중 비교 보정: {correction} (저장된 분석 방식) · 기준 대비 {len(comparisons)}건 비교")
    premises.extend(_record_source_premises(conn, grading_run_id))
    premises.extend(_evaluation_environment_premises(conn, experiment_id))
    premises.extend(_memo_usage_premises(conn, grading_run_id))
    _monthly_costs(conn, experiment_id, candidates, premises)
    risks = []
    reporting = prereg.get("pilot_reporting", {})
    for model, reason in reporting.get("excluded_models", {}).items():
        premises.append(f"기술 관문 제외: {model} · {reason}")
    if cohort := reporting.get("cohort"):
        model_verdicts = conn.execute(
            """SELECT DISTINCT ON (m.model) m.model, c.verdict
                 FROM sa_experiments subject
                 JOIN sa_experiments e ON e.created_by=subject.created_by AND e.pack_version_id=subject.pack_version_id
                 JOIN sa_analyses a ON a.experiment_id=e.experiment_id AND NOT a.is_interim
                 JOIN sa_comparisons c ON c.analysis_id=a.analysis_id
                 JOIN sa_experiment_candidates ec ON ec.experiment_candidate_id=c.exp_candidate_id
                 CROSS JOIN LATERAL (SELECT ec.config_snapshot->'model'->>'name' AS model) m
                WHERE subject.experiment_id=%s AND e.prereg->'pilot_reporting'->>'cohort'=%s
                  AND (e.status='done' OR e.experiment_id=subject.experiment_id)
                  AND c.metric='success_rate' AND ec.label='S' AND c.verdict IS NOT NULL
                ORDER BY m.model, a.analysis_id DESC""", (experiment_id, cohort),
        ).fetchall()
        if model_verdicts:
            agreed = Counter(verdict for _, verdict in model_verdicts).most_common(1)[0][1]
            premises.append(f"리포트 생성 시점 모델 간 판정 일치 (참고): {agreed}/{len(model_verdicts)} · "
                            + ", ".join(f"{model}: {verdict}" for model, verdict in model_verdicts))
    metadata = {
        template_id: (code, _required_read_count(caps))
        for template_id, code, caps in conn.execute(
            """SELECT DISTINCT k.template_id, template.code, template.required_capabilities
                 FROM sa_trials t JOIN sa_tasks k USING (task_id) JOIN sa_templates template USING (template_id)
                WHERE t.experiment_id=%s""", (experiment_id,),
        ).fetchall()
    }
    spans = conn.execute(
        """SELECT t.task_id, t.rep, ec.experiment_candidate_id, ec.label, s.name,
                  s.attributes->'tool_search.loaded', COALESCE(s.tool_result, '') LIKE '%%unsupported_task_query%%'
             FROM sa_trial_grades g JOIN sa_trials t USING (trial_id)
             JOIN sa_experiment_candidates ec USING (experiment_candidate_id)
             JOIN sa_spans s ON s.trial_id=t.trial_id AND s.attempt=t.attempt
            WHERE g.grading_run_id=%s AND s.kind='tool'
              AND (s.name='search_tools' OR COALESCE(s.tool_result, '') LIKE '%%unsupported_task_query%%')""",
        (grading_run_id,),
    ).fetchall()
    suspect = defaultdict(set)
    search_calls, loaded_tools = Counter(), Counter()
    for task, rep, ec, label, name, loaded, unsupported in spans:
        if unsupported:
            suspect[ec].add((task, rep))
        if name == "search_tools":
            search_calls[label] += 1
            loaded_tools[label] += len(loaded or [])
    for (label,) in conn.execute(
        """SELECT label FROM sa_experiment_candidates
            WHERE experiment_id=%s AND config_snapshot ? 'tool_search' ORDER BY label""", (experiment_id,),
    ).fetchall():
        calls = search_calls[label]
        premises.append(f"{label} · 검색 호출 {calls}회 · 누적 신규 노출 도구 {loaded_tools[label]}개")
    exclusion_labels = {
        "not_finished": "미완료", "env_error": "환경 오류", "ungraded": "미채점",
        "grader_error": "채점 오류", "undecidable": "판정 불가", "missing_candidate": "후보 풀이 누락",
        "isolation_unverified": "격리 기록 미확인",
    }
    # 여러 후보가 있으면 각 비교의 판정은 근거에 남기고 대표 판정은 가장 보수적인 값으로 표시한다.
    priority = ("adopt", "conditional", "hold", "reject")
    verdict, headline = "adopt", ""
    # 후보별 오류 발생(최종 풀이)은 짝 제외와 따로 센다. 원인·책임은 정하지 않는다.
    errors = unit_errors(conn, grading_run_id)
    error_counts = final_errors(conn, grading_run_id, errors)
    retries = env_retry_history(conn, grading_run_id)
    for cid, base, candidate, diff, lo, hi, level, tasks, templates, decision, reason, detectable in comparisons:
        units, pair, _ = _read_pair(conn, grading_run_id, experiment_id, base, candidate, reps)
        a, b = candidates[base]["label"], candidates[candidate]["label"]
        if tasks:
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
        if excluded:
            risks.append(f"{a}/{b} · 비교 제외 {sum(excluded.values())}쌍: 결과 해석 시 제외 사유 확인 필요 (비교 #{cid})")
        if templates < 2:
            risks.append(f"{a}/{b} · 비교 문항 유형 {templates}개: 신뢰구간 산출 불가 (비교 #{cid})")
        for metric_id, values in absolute_values[base, candidate]:
            evidence.append({"comparison_id": metric_id, "text": values})
        summary = {"comparison_id": cid, "detectable_difference": detectable, "groups": []}
        if decision == "hold":
            summary["hold_reason"] = reason
        if detectable:
            evidence.append({"comparison_id": cid, "text":
                f"최소 차이 ({'실측' if detectable['method'] == 'measured' else '근사'}) · 우월성 {detectable['superiority_pp']}%p · "
                f"비열등성에 필요한 실제 차이 {detectable['noninferiority_pp']}%p"})
        groups = defaultdict(list)
        for i, template_id in enumerate(pair.template_ids):
            code, cap_count = metadata[template_id]
            groups["필수 조회 기능 수", str(cap_count)].append(i)
            for dimension, field in (("서버 방식", "server_mode"), ("업무 묶음", "work_group")):
                label = reporting.get("templates", {}).get(code, {}).get(field)
                if label is not None:
                    groups[dimension, label].append(i)
        for (dimension, label), indices in sorted(groups.items()):
            baseline = float(np.nanmean(pair.succ_b[indices], axis=1).mean())
            challenger = float(np.nanmean(pair.succ_c[indices], axis=1).mean())
            summary["groups"].append({"dimension": dimension, "label": label, "tasks": len(indices),
                                      "baseline_rate": baseline, "candidate_rate": challenger})
        flagged = suspect[base] | suspect[candidate]
        if tasks:
            delta = pair.succ_c - pair.succ_b
            excluded_pairs = 0
            for i, task in enumerate(pair.task_ids):
                for j in range(reps):
                    if (task, j) in flagged and np.isfinite(delta[i, j]):
                        delta[i, j] = np.nan
                        excluded_pairs += 1
            kept = delta[np.isfinite(delta).any(axis=1)]
            sensitivity = float(np.nanmean(kept, axis=1).mean()) if len(kept) else None
            summary["server_support_sensitivity"] = {"excluded_pairs": excluded_pairs, "diff": sensitivity}
            if excluded_pairs:
                result_text = f"{sensitivity * 100:+.1f}%p" if sensitivity is not None else "산출 불가"
                evidence.append({"comparison_id": cid, "text":
                    f"서버 지원 범위 영향 · 의심 쌍 {excluded_pairs}건 제외 후 성공률 차이 {result_text}"})
        comparison_details.append(summary)
        if not headline or priority.index(decision) > priority.index(verdict):
            verdict, headline = decision, reason

    risks.extend(_observed_risks(conn, grading_run_id, evidence))
    risks.extend(_classification_risks(conn, grading_run_id))
    content = {
        "schema_version": 1,
        "kind": kind,
        "verdict": verdict,
        "headline": headline[:120],
        "candidates": list(candidates.values()),
        "evidence": evidence,
        "premises": premises,
        "risks": risks,
        "caveats": {"exploratory": exploratory, "grader_validated": grader_validated},
    }
    if kind in ("detail", "unified"):
        content["detail"] = _details(conn, grading_run_id, len(candidates), evidence)
        content["detail"]["pilot_comparisons"] = comparison_details
    content = with_followup_evidence(conn, analysis_id, content)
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
