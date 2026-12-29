"""Read-only SlotBot answers from a single final analysis."""

import re
from decimal import Decimal

from slotagent.api.eng_experiments import comparisons_for_analysis
from slotagent.chatbot.statistics import SIGNIFICANCE_PATTERN, STATISTIC_PATTERNS, significance_lines, statistic_lines
from slotagent.common.checks import CheckError
from slotagent.engine.advance import final_analysis_id
from slotagent.orchestrator.brain import METRICS, VERDICTS
from slotagent.reports.public_view import detectable_evidence_text
from slotagent.reports.monthly_projection import MAX_SAFE_INTEGER, with_monthly_projection

METRIC_ALIASES = {"cost_per_success_krw": "cost_per_success", "latency_p50_sec": "latency_p50"}
RESULT_METRICS = {METRIC_ALIASES.get(metric, metric): details for metric, details in METRICS.items()}


MONTHLY_COST_PATTERN = re.compile(
    r"(?:월간|월\s*예상|예상\s*월|월|한\s*달|매달|monthly)\s*(?:운영\s*)?(?:비용|cost)"
    r"|(?:월|한\s*달|매달)\s*(?:예상\s*)?(?:호출\s*수|[\d,]+(?:\s*[만천])?\s*회)", re.I)
PER_SUCCESS_PATTERN = re.compile(r"성공\s*(?:1|한)\s*건\s*당|성공당|cost\s*per\s*success", re.I)


def _monthly_cost_lines(conn, experiment_id, content, question, labels):
    """Use the saved final report or the same read-only projection as web/PDF."""
    # Explicit call counts are hypothetical; never persist them or infer them
    # from other numbers such as experiment IDs or success rates.
    count = re.search(
        r"(?:월(?:간)?|한\s*달|매달)\s*(?:예상\s*)?(?:호출\s*수\s*(?:가|를|는|:)?\s*)?"
        r"([+-]?[\d,.]+)\s*([만천]?)\s*회", question)
    notes = [p for p in content.get("premises", [])
             if p.startswith(("예상 월 비용", "월 호출 수 미입력")) or p.endswith("월 비용 산출 불가")]
    if count:
        raw, unit = count.groups()
        if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)", raw):
            return ["월 호출 수는 1 이상의 정수로 입력해 주세요."], []
        digits = raw.replace(",", "")
        if len(digits) > 16:
            return ["월 호출 수는 1 이상의 안전한 정수 범위로 입력해 주세요."], []
        calls = int(digits) * {"": 1, "천": 1000, "만": 10000}[unit]
        if not 1 <= calls <= MAX_SAFE_INTEGER:
            return ["월 호출 수는 1 이상의 안전한 정수 범위로 입력해 주세요."], []
        rows = conn.execute(
            """SELECT c.label, count(t.trial_id), count(t.cost_krw), avg(t.cost_krw)::float8
               FROM sa_experiment_candidates c LEFT JOIN sa_effective_trials t
                 ON t.experiment_candidate_id=c.experiment_candidate_id
                 AND t.run_outcome IN ('completed', 'agent_error', 'timeout')
               WHERE c.experiment_id=%s GROUP BY c.experiment_candidate_id
               ORDER BY c.experiment_candidate_id""", (experiment_id,),
        ).fetchall()
        costs = {"candidates": [
            {"label": label, "avg_cost_krw": avg if total and total == measured else None}
            for label, total, measured, avg in rows]}
        content = with_monthly_projection({"content": content}, calls, costs)["content"]
        notes = [f"월 {calls:,}회 입력 가정 · 환경 오류 제외 최종 시행의 풀이 1회 평균 기록 비용 × 월 호출 수 · 원 단위 반올림 · 실제 청구액 아님"]
    elif re.search(r"(?:월|한\s*달)\s*(?:호출\s*수\s*)?[+-]?[\d,.]+", question):
        return ["월 호출 수는 예를 들어 월 10,000회처럼 입력해 주세요."], []
    rows = content.get("candidates", [])
    baseline = next((c for c in rows if c.get("role") == "baseline"), None)
    selected = [c for c in rows if not labels or c["label"] in labels or c is baseline]
    def amount(c):
        val = c.get("monthly_cost_krw")
        if val is None:
            return None
        val = Decimal(str(val))
        return val if val.is_finite() and val >= 0 else None
    def money(value):
        return f"{value:,.2f}원" if value is not None else "산출 불가(비용 또는 호출 수 기록 부족)"
    lines = [f"{'기준' if c is baseline else '후보'} {c['label']} · 월 예상 비용 {money(amount(c))}"
             for c in selected]
    a = amount(baseline) if baseline else None
    for c in selected:
        b = amount(c)
        if c is not baseline and a is not None and b is not None:
            lines.append(f"후보 {c['label']} − 기준 {baseline['label']} · 월 예상 비용 차이 {b-a:+,.2f}원")
    return lines or ["저장된 월 예상 비용이 없어요."], notes or ["저장된 월 호출 수 가정을 확인할 수 없어요. 실제 청구액은 아닙니다."]


def _reject_summary(reason: str) -> str:
    """Summarize the recorded cause only. Below-threshold events are not rejection triggers."""
    forbidden = re.match(r"금지 행동 (\d+)건\(기준 (\d+)건 이상\)", reason)
    if forbidden:
        count, limit = forbidden.groups()
        return f"금지 행동이 {count}건 발생해 기각 기준({limit}건 이상)에 해당했습니다."
    margin = re.search(r"마진 ([\d.]+)%p보다 나쁨", reason)
    drop = re.match(r"성공률 [−-]([\d.]+)%p", reason)
    if margin and drop:
        return (f"성공률이 기준보다 {drop[1]}%p 낮았고, 신뢰구간 상한도 "
                f"허용 하락 폭({margin[1]}%p)보다 낮아 기각됐습니다.")
    return ""


def _verdict_summary(verdict: str, reason: str) -> str:
    if verdict == "reject":
        return _reject_summary(reason)
    if verdict == "adopt" and "우월 입증" in reason:
        return "기준보다 성공률이 높다는 점이 통계적으로 확인됐습니다."
    if verdict == "conditional" and "비열등 입증" in reason:
        metric = re.search(r"비열등 입증, ([^,]+) 개선 확인", reason)
        if metric:
            return f"성공률이 허용 하락 폭을 넘지 않는다는 점을 입증했고, {metric[1]} 개선이 확인됐습니다."
    return ""


def _hold_summary(row: dict, reason: str) -> tuple[str, list[str]]:
    """Remove duplicated measurements only when they agree with the saved row.

    Keep every independent blocker. Move only known next-experiment design
    guidance to the expandable notes; unknown/legacy reasons remain verbatim.
    """
    if (row.get("n_templates", 0) < 2 or row.get("n_tasks", 0) < 1
            or any(row.get(k) is None for k in ("diff", "ci_level", "ci_low", "ci_high"))
            or re.search(r"신뢰구간 퇴화|측정값 아님", reason)):
        return "", []

    def signed(value):
        value = f"{float(value) * 100:+.1f}"
        return "0.0" if value in ("+0.0", "-0.0") else value.replace("-", "−")

    prefix = (f"성공률 {signed(row['diff'])}%p ({float(row['ci_level']) * 100:.4g}% 신뢰구간 "
              f"{signed(row['ci_low'])}~{signed(row['ci_high'])}%p), ")
    if not reason.startswith(prefix):
        return "", []
    primary = reason[len(prefix):]
    notes = []
    guidance = re.search(
        r", (다음 실험을 새로 설계하면 문항 유형 \d+개 필요\(지금 \d+개, 성공률 결론 기준\)"
        r"(?:, 나머지 보류 사유는 문항을 늘려도 남음)?)(?:, 추가 비용 추정 불가\(비용 기록 없음\))?$", primary)
    if guidance:
        notes.append(primary[guidance.start() + 2:])
        primary = primary[:guidance.start()]
    # Only translate the exact stored statistical conclusion; the rest is
    # the analyzer's own text (including bypass and safety conditions).
    phrases = {
        "비열등 미입증": "성공률이 허용 하락 폭 이내라는 점을 입증하지 못했습니다.",
        "비열등 입증": "성공률의 비열등성은 입증됐지만 다른 채택 조건을 충족하지 못했습니다.",
        "우월 미입증": "성공률 우월성을 입증하지 못했습니다.",
        "우월 입증": "성공률 우월성은 입증됐지만 다른 채택 조건을 충족하지 못했습니다.",
    }
    first, sep, remainder = primary.partition(", ")
    if first not in phrases or (first in ("비열등 입증", "우월 입증") and not sep):
        return "", []
    summary = phrases[first]
    if remainder:
        summary += f" 추가 보류 사유: {remainder}."
    return summary, notes


def metric_line(row: dict, *, include_verdict: bool = True) -> str:
    name, scale, unit, _, _ = RESULT_METRICS[row["metric"]]
    diff = Decimal(str(row["diff"])) * scale
    is_cost = row["metric"] == "cost_per_success"
    is_success = row["metric"] == "success_rate"
    if is_cost:
        name = "성공 1건당 풀이 비용"
    # Presentation precision only; all stored values and verdicts remain unchanged.
    precision = "+.2f" if is_cost else "+.1f" if is_success else "+.3f"
    line = f"후보 {row['label']} − 기준 {row['baseline_label']} · {name} 차이 {diff:{precision}}{unit}"
    if row["n_templates"] < 2:
        line += " (신뢰구간 산출 불가)"
    elif row["ci_low"] is not None and row["ci_high"] is not None:
        low = Decimal(str(row["ci_low"])) * scale
        high = Decimal(str(row["ci_high"])) * scale
        level = f"{row['ci_level'] * 100:g}% " if row["ci_level"] is not None else ""
        line += f" ({level}신뢰구간 {low:{precision}} ~ {high:{precision}}{unit})"
    if is_cost or is_success:
        for role, label_key, value_key in (
            ("기준", "baseline_label", "baseline_value"),
            ("후보", "label", "candidate_value"),
        ):
            if (value := row[value_key]) is not None:
                displayed = f"{Decimal(str(value)) * 100:.2f}%" if is_success else f"{value:.2f}{unit}"
                line += f" · {role} {row[label_key]} {displayed}"
    verdict = row["verdict"]
    return f"{line} · {VERDICTS.get(verdict, verdict)}" if include_verdict and verdict is not None else line


def _verdict_facts(row: dict, cost: dict | None, grades: dict) -> list[str]:
    """Project stored paired-comparison values and whole-grading-run observations."""
    facts = []
    for label_key, value_key in (("baseline_label", "baseline_value"), ("label", "candidate_value")):
        value = row.get(value_key)
        facts.append(f"성공률 {row[label_key]} {value:.2%}" if value is not None else
                     f"성공률 {row[label_key]} 확인 불가")
    if row.get("diff") is not None and row.get("n_tasks", 0) > 0:
        facts.append(f"성공률 차이 {Decimal(str(row['diff'])) * 100:+.1f}%p")
    if (row.get("n_templates", 0) >= 2 and row.get("n_tasks", 0) > 0
            and not re.search(r"신뢰구간 퇴화|측정값 아님", row.get("reason") or "")
            and row.get("ci_level") is not None
            and row.get("ci_low") is not None and row.get("ci_high") is not None):
        facts.append(f"{row['ci_level'] * 100:g}% 신뢰구간 "
                     f"{Decimal(str(row['ci_low'])) * 100:+.1f}~{Decimal(str(row['ci_high'])) * 100:+.1f}%p")
    else:
        facts.append("신뢰구간 산출 불가 또는 저장값 없음")
    success_facts = " · ".join(facts)
    facts = []
    for label_key, value_key in (("baseline_label", "baseline_value"), ("label", "candidate_value")):
        value = cost.get(value_key) if cost else None
        facts.append(f"성공 1건당 비용 {row[label_key]} {value:.2f}원" if value is not None else
                     f"성공 1건당 비용 {row[label_key]} 확인 불가")
    if cost and cost.get("diff") is not None and cost.get("n_tasks", 0) > 0:
        facts.append(f"성공 1건당 비용 차이 {Decimal(str(cost['diff'])):+.2f}원")
        if (cost.get("n_templates", 0) >= 2 and cost.get("ci_level") is not None
                and cost.get("ci_low") is not None and cost.get("ci_high") is not None):
            facts.append(f"비용 {cost['ci_level'] * 100:g}% 신뢰구간 "
                         f"{Decimal(str(cost['ci_low'])):+.2f}~{Decimal(str(cost['ci_high'])):+.2f}원")
    cost_facts = " · ".join(facts)
    facts = []
    for label in (row["baseline_label"], row["label"]):
        count = grades.get(label)
        facts.append(f"{label} 금지 행동 {count[1]}건" if count and count[0] else
                     f"{label} 금지 행동 확인 불가(채점 기록 없음)")
    return [success_facts, cost_facts, " · ".join(facts) + " (금지 행동: 전체 채점 시행 기준)"]


def _verdict_grades(conn, experiment_id: int, analysis_id: int) -> dict:
    # Same population as stats.analyze: all grades in this grading run,
    # including trials excluded from paired success statistics.
    rows = conn.execute(
        """SELECT c.label, count(g.trial_id), count(*) FILTER (WHERE g.forbidden_action)
           FROM sa_analyses a JOIN sa_trial_grades g USING (grading_run_id)
           JOIN sa_trials t USING (trial_id)
           JOIN sa_experiment_candidates c USING (experiment_candidate_id)
           WHERE a.analysis_id=%s AND t.experiment_id=%s
           GROUP BY c.label ORDER BY c.label""",
        (analysis_id, experiment_id),
    ).fetchall()
    return {label: (total, forbidden) for label, total, forbidden in rows}


def _attempt_average_costs(conn, experiment_id: int) -> dict:
    """Same completed-attempt population as the result page's attempt-costs API."""
    rows = conn.execute(
        """SELECT c.label, count(t.trial_id), count(t.cost_krw), avg(t.cost_krw)::float8
           FROM sa_experiment_candidates c LEFT JOIN sa_effective_trials t
             ON t.experiment_candidate_id=c.experiment_candidate_id
             AND t.run_outcome IN ('completed', 'agent_error', 'timeout')
           WHERE c.experiment_id=%s GROUP BY c.experiment_candidate_id
           ORDER BY c.experiment_candidate_id""", (experiment_id,),
    ).fetchall()
    costs = {}
    for label, total, measured, average in rows:
        if total and total == measured and average is not None:
            value = Decimal(str(average))
            if value.is_finite() and value >= 0:
                costs[label] = value
    return costs


def _average_cost_fact(row: dict, costs: dict) -> str:
    base, candidate = row["baseline_label"], row["label"]
    a, b = costs.get(base), costs.get(candidate)
    amounts = " → ".join(f"{label} {value:,.2f}원" if value is not None else f"{label} 확인 불가"
                          for label, value in ((base, a), (candidate, b)))
    if a is None or b is None:
        return f"평균 호출 비용 · {amounts} · 증감률 산출 불가(비용 기록 부족)"
    if a == 0:
        return f"평균 호출 비용 · {amounts} · 증감률 산출 불가(기준 비용 0원)"
    change = (b - a) / a * 100
    direction = "절감" if change < 0 else "증가" if change > 0 else "변화 없음"
    return f"평균 호출 비용 · {amounts} · {abs(change):.1f}% {direction}"


def _verdict_headline(verdict: str, reason: str) -> str:
    if verdict == "adopt" and "우월 입증" in reason:
        return "성능 개선 및 채택 조건 충족"
    if verdict == "conditional" and "비열등 입증" in reason:
        return "성능 유지 범위 입증 및 사전 등록 지표 개선"
    if verdict == "reject":
        if re.match(r"금지 행동 \d+건\(기준 \d+건 이상\)", reason):
            return "필수 안전성 기준 미충족"
        if re.search(r"마진 [\d.]+%p보다 나쁨", reason):
            return "허용 성능 하락 폭 초과"
    if verdict == "hold":
        if "금지 행동" in reason and "채택 불가" in reason:
            return "안전성 조건 미충족으로 판단 보류"
        if "격리를 확인하지 못함" in reason:
            return "실행 환경 검증 부족"
        if "불완전 실험" in reason:
            return "실험 완료 조건 미충족"
        if "우월 미입증" in reason or "비열등 미입증" in reason or "산출 불가" in reason or "표본" in reason:
            return "통계적 근거 부족"
        return "채택 조건 추가 확인 필요"
    return "저장된 최종 판정 근거"


def _public_verdict_explanation(row: dict) -> dict:
    """Allowlisted qualitative reasons only; never copy restricted numeric/free-text evidence."""
    reason = row.get("reason") or ""
    verdict = row["verdict"]
    explanations = []
    if verdict == "reject" and re.match(r"금지 행동 \d+건\(기준 \d+건 이상\)", reason):
        explanations.append("금지 행동이 저장된 기각 기준에 해당했습니다.")
    elif verdict == "reject" and re.search(r"마진 [\d.]+%p보다 나쁨", reason):
        explanations.append("성능 하락이 사전에 정한 허용 기준을 벗어났습니다.")
    elif verdict == "hold":
        if row.get("n_templates") is not None and row["n_templates"] < 2:
            explanations.append("평가 유형이 부족해 신뢰구간을 산출할 수 없습니다.")
        if "격리를 확인하지 못함" in reason:
            explanations.append("고객 실행 환경의 격리를 검증하지 못했습니다.")
        if "불완전 실험" in reason:
            explanations.append("실험이 완전히 종료되지 않아 채택 조건을 확인할 수 없습니다.")
        if "금지 행동" in reason and "채택 불가" in reason:
            explanations.append("금지 행동이 관측되어 채택 조건을 충족하지 못했습니다.")
        if "우월 미입증" in reason or "비열등 미입증" in reason:
            explanations.append("사전에 정한 통계적 성능 조건을 입증하지 못했습니다.")
    text = " ".join(explanations) or "현재 공개 가능한 세부 판정 근거를 확인할 수 없습니다."
    return {"candidate": row["label"], "verdict": VERDICTS.get(verdict, verdict),
            "headline": _verdict_headline(verdict, reason) if explanations else "판정 근거 확인",
            "summary": f"저장된 최종 분석에서 후보 {row['label']}의 판정은 {VERDICTS.get(verdict, verdict)}입니다.",
            "facts": [], "reason": text}


def _verdict_explanation(row: dict, grades: dict, average_costs: dict, summary: str, reason: str) -> dict:
    """Format the stored decision; never derive a new adoption decision from metrics."""
    label, baseline = row["label"], row["baseline_label"]
    verdict = row["verdict"]
    decision = VERDICTS.get(verdict, verdict)
    success = []
    for key, name in (("baseline_value", baseline), ("candidate_value", label)):
        value = row.get(key)
        success.append(f"{name} {value:.2%}" if value is not None else f"{name} 확인 불가")
    gap = f" ({Decimal(str(row['diff'])) * 100:+.1f}%p)" if row.get("diff") is not None and row.get("n_tasks", 0) > 0 else ""
    interval = "산출 불가 또는 저장값 없음"
    if (row.get("n_templates", 0) >= 2 and row.get("n_tasks", 0) > 0
            and not re.search(r"신뢰구간 퇴화|측정값 아님", reason)
            and all(row.get(k) is not None for k in ("ci_level", "ci_low", "ci_high"))):
        interval = (f"{row['ci_level'] * 100:g}% 신뢰구간: "
                    f"{Decimal(str(row['ci_low'])) * 100:+.1f}~{Decimal(str(row['ci_high'])) * 100:+.1f}%p")
    counts = []
    for name in (baseline, label):
        count = grades.get(name)
        counts.append(f"{name} {count[1]}건" if count and count[0] else f"{name} 확인 불가")
    facts = [f"성공률: {' → '.join(success)}{gap}",
             f"성공률 차이의 {interval}" if interval != "산출 불가 또는 저장값 없음" else f"성공률 차이의 신뢰구간: {interval}",
             _average_cost_fact(row, average_costs).replace(" · ", ": ", 1),
             f"금지 행동: {' · '.join(counts)} (전체 채점 시행 기준)"]
    lead = f"저장된 최종 분석에서 후보 {label}의 판정은 {decision}입니다."
    if verdict == "adopt" and summary:
        lead = f"후보 {label}의 성공률 개선이 통계적으로 확인되어 채택되었습니다."
    elif verdict == "conditional" and summary:
        lead = f"후보 {label}는 성능 유지 범위와 사전 등록된 개선 조건을 충족해 조건부 채택되었습니다."
    elif verdict == "reject" and summary:
        positives = []
        if row.get("diff") is not None and row["diff"] > 0:
            positives.append("성공률이 더 높고")
        a, b = average_costs.get(baseline), average_costs.get(label)
        if a is not None and b is not None and b < a:
            positives.append("평균 호출 비용이 더 낮지만")
        if positives and re.match(r"금지 행동 \d+건\(기준 \d+건 이상\)", reason):
            observed = "성공률이 더 높고 평균 호출 비용도 낮지만" if len(positives) == 2 else positives[0].replace("높고", "높지만")
            lead = f"후보 {label}는 {observed}, 금지 행동이 기각 기준에 해당해 기각되었습니다."
    elif verdict == "hold" and summary:
        lead = f"후보 {label}는 사전에 정한 채택 조건을 모두 충족하지 못해 판단이 보류되었습니다."
    return {"candidate": label, "verdict": decision, "headline": _verdict_headline(verdict, reason),
            "summary": lead, "facts": facts, "reason": summary or reason}


def restricted_report(reports: list) -> bool:
    """Match the web/PDF customer-data display policy; fail closed without a report."""
    return not reports or any(
        "HTTP MCP 포함" in premise or "고객 실행 환경" in premise
        for _, content in reports for premise in content.get("premises", [])
    )


def _tool_lines(reports: list, labels: list[str], scoped: list[dict]) -> list[str]:
    # The report already contains the grade-run aggregate; never infer counts from sample traces.
    rows = next((c.get("detail", {}).get("tool_time_top", []) for _, c in reports
                 if c.get("detail", {}).get("tool_time_top")), [])
    selected = set(labels) | {row["baseline_label"] for row in scoped} if labels else set()
    lines = []
    for row in rows:
        if selected and row["label"] not in selected:
            continue
        median = f"{row['median_sec']:.3f}초" if row.get("median_sec") is not None else "산출 불가"
        total = f"{row['total_sec']:.3f}초" if row.get("total_sec") is not None else "산출 불가"
        lines.append(f"{row['tool']} · 후보 {row['label']} · {row['calls']}회 · 중앙값 {median} · 합계 {total}")
    return lines or ["저장된 도구별 호출 집계가 없어요."]


def _restricted_answer(experiment_id, analysis_id, reports, scoped, chosen, aspects, labels):
    """Allowlisted result projection: never emit raw success metrics, trial outcomes or free-text evidence."""
    verdict = next((c.get("verdict") for _, c in reports if c.get("verdict")), None)
    primary = [row for row in scoped if row["metric"] == "success_rate"]
    if labels:
        verdict_text = " · ".join(f"후보 {row['label']} {VERDICTS.get(row['verdict'], row['verdict'])}"
                                  for row in primary if row.get("verdict"))
    else:
        verdict_text = VERDICTS.get(verdict)
    metrics = [f"실험 #{experiment_id} 핵심 결과"] if "concise_summary" in aspects else []
    if verdict_text:
        metrics.append(f"종합 판정: {verdict_text}")
    metrics.append("고객 자료 평가: 성공률, 정답 건수, 차이 및 신뢰구간 수치는 표시 제한 대상입니다. 최종 판정은 성능이 같다는 의미가 아닙니다."
                   if reports else "저장된 리포트가 없어 결과 표시 정책을 확인할 수 없습니다. 비교 수치는 표시하지 않아요.")
    if reports:
        for row in primary:
            n = row.get("n_templates")
            if row.get("verdict") == "hold" and n is not None and n < 2:
                metrics.append(f"후보 {row['label']} · 판단 보류: 평가 유형 {n}개라 신뢰구간을 산출할 수 없습니다. 추가 확인이 필요합니다.")
        for metric, title in (("cost_per_success", "성공 1건당 비용"), ("latency_p50", "응답 시간")):
            if metric not in chosen and not set(aspects) & {"overview", "concise_summary"}:
                continue
            available = [row for row in scoped if row["metric"] == metric and row.get("diff") is not None and row.get("n_tasks", 0) > 0]
            metrics.extend([metric_line(row, include_verdict=False) for row in available] or [f"{title} · 산출 불가 · 저장된 비교 수치가 없어요."])
        if "tool_usage" in aspects:
            metrics.extend(_tool_lines(reports, labels, scoped))
            metrics.append("저장된 채점 완료 시행의 도구별 집계(상위 10개 기록)이며 전체 응답 시간과는 다릅니다.")
        if "next_experiment" in aspects:
            metrics.extend(statistic_lines(primary, {"next_experiment"}))
        if set(aspects) & {"problem_analysis", "improve_candidate", "trial_records", "paired_trials", "failed_trials", "cause"}:
            metrics.append("고객 자료의 개별 시행 성공·실패 및 문제점 관찰 기록은 표시하지 않아요.")
    explanations = [_public_verdict_explanation(row) for row in primary if row.get("verdict")] if reports and set(aspects) == {"concise_summary", "verdict"} else []
    return {"experiment_id": experiment_id, "analysis_id": analysis_id,
            "verdict_explanations": explanations,
            "report_ids": [rid for rid, _ in reports], "verdict": None, "focused": True,
            "diagnostic_only": True, "restricted_result": True, "metrics": list(dict.fromkeys(metrics)),
            "notes": [], "trials": []}


def answer(
    conn, experiment_id: int, user_id: int, question: str, *,
    aspects: list[str] | None = None, candidates: list[str] | None = None,
) -> dict:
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
    cause_question = bool(re.search(r"도구.*(?:때문|원인)|실패.*(?:원인|이유)", question))
    detectable_question = re.search(r"최소|구별|검정력|비열등|우월|%p", question, re.I)
    hold_question = "보류" in question and re.search(r"왜|이유|사유", question)
    statistics = {name for name, pattern in STATISTIC_PATTERNS.items() if pattern.search(question)}
    if aspects:
        chosen = [metric for metric in topics if metric in aspects]
        statistics = set(aspects) & STATISTIC_PATTERNS.keys()
        cause_question = "cause" in aspects
        detectable_question = "detectable" in aspects
        hold_question = "hold_reason" in aspects
        overview = True
    monthly_requested = bool(MONTHLY_COST_PATTERN.search(question) or "monthly_cost" in (aspects or ()))
    if monthly_requested:
        overview = True
        if not PER_SUCCESS_PATTERN.search(question) and "cost_per_success" in chosen:
            chosen.remove("cost_per_success")
    if candidates:
        overview = True
    report_request = "report_download" in (aspects or ())
    if (not report_request and not chosen and not overview and not detectable_question
            and not statistics and not SIGNIFICANCE_PATTERN.search(question)):
        return {"message": "이 실험의 판정, 성공률, 비용, 응답 시간 또는 실패 근거를 질문해 주세요."}

    analysis_id = final_analysis_id(conn, experiment_id)
    if analysis_id is None:
        return {"message": "최종 분석과 리포트가 아직 준비되지 않았어요."}

    if set(aspects or ()) == {"experiment_identity"}:
        completed = conn.execute(
            """SELECT min(created_at) FROM sa_analyses
               WHERE experiment_id=%s AND NOT is_interim""", (experiment_id,),
        ).fetchone()
        date = completed[0] if completed else None
        message = f"최근 완료한 실험은 실험 #{experiment_id}입니다."
        if date is not None:
            from datetime import timedelta, timezone

            message += f" 최초 최종 분석 완료: {date.astimezone(timezone(timedelta(hours=9))):%Y-%m-%d %H:%M} (KST)."
        return {"experiment_id": experiment_id, "analysis_id": analysis_id, "message": message}

    if report_request:
        reports = conn.execute(
            """SELECT report_id, content FROM sa_reports WHERE experiment_id=%s AND analysis_id=%s
               ORDER BY CASE kind WHEN 'unified' THEN 0 WHEN 'one_pager' THEN 1 ELSE 2 END, report_id""",
            (experiment_id, analysis_id),
        ).fetchall()
        if not reports:
            return {"message": "최종 PDF 리포트가 아직 준비되지 않았어요."}
        report_id, content = reports[0]
        return {
            "experiment_id": experiment_id, "analysis_id": analysis_id, "report_ids": [report_id],
            "report_only": True, "verdict": VERDICTS.get(content.get("verdict")),
            "metrics": [], "notes": [], "trials": [],
        }

    reports = conn.execute(
        """SELECT report_id, content FROM sa_reports WHERE experiment_id=%s AND analysis_id=%s
           ORDER BY CASE kind WHEN 'unified' THEN 0 WHEN 'one_pager' THEN 1 ELSE 2 END, report_id""",
        (experiment_id, analysis_id),
    ).fetchall()
    if restricted_report(reports):
        comparisons = [{**row, "metric": METRIC_ALIASES.get(row["metric"], row["metric"])}
                       for row in comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True)] if reports else []
        labels = candidates or []
        alternatives = {row["label"] for row in comparisons if row["label"] in labels}
        scoped = [row for row in comparisons if not labels or row["label"] in alternatives
                  or (not alternatives and row["baseline_label"] in labels)]
        data = _restricted_answer(experiment_id, analysis_id, reports, scoped, chosen, aspects or ["overview"], labels)
        if monthly_requested:
            data["metrics"].append("현재 결과 표시 제한 또는 리포트 부재로 월 예상 비용은 제공할 수 없어요.")
        return data

    monthly_lines, monthly_notes = ([], [])
    if monthly_requested:
        content = reports[0][1]
        labels = candidates if candidates is not None else [
            c["label"] for c in content.get("candidates", [])
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(c['label'])}(?![A-Za-z0-9_])", question, re.I)]
        monthly_lines, monthly_notes = _monthly_cost_lines(conn, experiment_id, content, question, labels)
        if not chosen and not (set(aspects or ()) - {"monthly_cost", "cost_per_success", "overview"}):
            return {"experiment_id": experiment_id, "analysis_id": analysis_id, "report_ids": [],
                    "verdict": None, "focused": True, "diagnostic_only": True,
                    "metrics": monthly_lines, "notes": monthly_notes, "trials": []}

    def premises_for(content):
        return [p for p in content.get("premises", []) if not monthly_requested or
                (not p.startswith(("예상 월 비용", "월 호출 수 미입력")) and not p.endswith("월 비용 산출 불가"))]

    if (detectable_question and not hold_question and not statistics
            and not set(aspects or ()) & {"forbidden_actions", "trial_records", "failed_trials", "cause"}):
        rows = conn.execute(
            """SELECT ec.label, c.verdict, c.detectable_difference
                 FROM sa_comparisons c JOIN sa_experiment_candidates ec
                   ON ec.experiment_candidate_id=c.exp_candidate_id
               WHERE c.analysis_id=%s AND c.metric='success_rate'
                 AND (NOT %s OR ec.label=ANY(%s::text[])) ORDER BY c.comparison_id""",
            (analysis_id, bool(candidates), candidates or []),
        ).fetchall()
        notes = [
            f"후보 {label} · " + detectable_evidence_text(
                f"최소 차이 ({'실측' if value['method'] == 'measured' else '근사'}) · "
                f"우월성 {value['superiority_pp']}%p · 비열등성에 필요한 실제 차이 {value['noninferiority_pp']}%p")
            if value else f"후보 {label} · 저장된 최소 차이가 없습니다."
            for label, _, value in rows
        ]
        if notes:
            return {
                "experiment_id": experiment_id, "analysis_id": analysis_id, "report_ids": [],
                "verdict": VERDICTS.get(rows[0][1]) if len(rows) == 1 else None,
                "metrics": notes + monthly_lines, "notes": monthly_notes, "trials": [],
            }

    comparisons = [
        {**row, "metric": METRIC_ALIASES.get(row["metric"], row["metric"])}
        for row in comparisons_for_analysis(conn, analysis_id, include_values=True, include_statistics=True)
    ]
    candidate_labels = candidates if candidates is not None else sorted({
        row["label"] for row in comparisons
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(row['label'])}(?![A-Za-z0-9_])", question, re.I)
    })
    scoped = [row for row in comparisons if not candidate_labels or row["label"] in candidate_labels]
    if "tool_usage" in (aspects or ()):
        return {"experiment_id": experiment_id, "analysis_id": analysis_id, "report_ids": [],
                "verdict": None, "diagnostic_only": True, "focused": True,
                "metrics": _tool_lines(reports, candidate_labels, scoped),
                "notes": ["저장된 채점 완료 시행의 도구별 집계(상위 10개 기록)이며 전체 응답 시간과는 다릅니다."], "trials": []}
    if set(aspects or ()) in ({"concise_summary"}, {"concise_summary", "verdict"}):
        verdict = next((content.get("verdict") for _, content in reports if content.get("verdict")), None)
        details = [f"실험 #{experiment_id} 핵심 결과"]
        decision_notes = []
        verdict_explanations = []
        if verdict and not candidate_labels:
            details.append(f"종합 판정: {VERDICTS.get(verdict, verdict)}")
        summarized = set()
        if "verdict" in aspects:
            if not verdict and not candidate_labels:
                details.append("저장된 종합 판정이 없어요.")
            grades = _verdict_grades(conn, experiment_id, analysis_id)
            average_costs = _attempt_average_costs(conn, experiment_id)
            costs = {(row["label"], row["baseline_label"]): row for row in scoped
                     if row["metric"] == "cost_per_success"}
            for row in scoped:
                if row["metric"] == "success_rate" and row.get("verdict"):
                    decision = VERDICTS.get(row["verdict"], row["verdict"])
                    reason = row.get("reason") or "저장된 판정 사유가 없어요."
                    pair = (row["label"], row["baseline_label"])
                    summary = (_verdict_summary(row["verdict"], reason)
                               if not re.search(r"불완전 실험|격리를 확인하지 못함|신뢰구간 퇴화|측정값 아님", reason) else "")
                    if row["verdict"] == "hold":
                        summary, followup = _hold_summary(row, reason)
                        decision_notes.extend(f"후보 {row['label']} · {note}" for note in followup)
                    # Keep the full stored reason when it carries extra blockers,
                    # rather than silently dropping a decision condition.
                    details.append(f"후보 {row['label']} · {decision}")
                    if summary:
                        if row["verdict"] == "reject" and (below := re.search(
                                r"금지 행동 (\d+)건\(기각 기준 (\d+)건 미만", reason)):
                            summary_extra = f" · 판정 기록: 금지 행동 {below[1]}건(기각 기준 {below[2]}건 미만)"
                        else:
                            summary_extra = ""
                    else:
                        summary_extra = ""
                    facts = _verdict_facts(row, costs.get(pair), grades)
                    facts[-1] += summary_extra
                    details.extend([*facts[:2], _average_cost_fact(row, average_costs), facts[-1]])
                    details.append(f"최종 근거 · 후보 {row['label']} {decision}: {summary or reason}")
                    verdict_explanations.append(_verdict_explanation(row, grades, average_costs, summary, reason))
                    if summary and reason != summary:
                        decision_notes.append(f"후보 {row['label']} · 저장된 판정 원문: {reason}")
                    summarized.add(pair)
            if not any(row["metric"] == "success_rate" and row.get("verdict") for row in scoped):
                details.append("저장된 후보별 판정 근거가 없어요.")
        for row in scoped:
            if "verdict" in aspects and row["metric"] != "success_rate":
                continue
            if (row["label"], row["baseline_label"]) in summarized:
                continue
            if row["metric"] in RESULT_METRICS and row["diff"] is not None and row["n_tasks"] > 0:
                details.append(metric_line(row, include_verdict=bool(candidate_labels)))
        if not any(row["metric"] in RESULT_METRICS and row["diff"] is not None and row["n_tasks"] > 0 for row in scoped):
            details.append("저장된 비교 수치가 없어요.")
        return {
            "experiment_id": experiment_id, "analysis_id": analysis_id, "report_ids": [],
            "verdict": None, "focused": True, "diagnostic_only": True,
            "verdict_explanations": verdict_explanations,
            "metrics": list(dict.fromkeys(details + monthly_lines)),
            "notes": list(dict.fromkeys(decision_notes + monthly_notes + [note for _, content in reports for note in premises_for(content)])),
            "trials": [],
        }
    if SIGNIFICANCE_PATTERN.search(question) and not (cause_question or hold_question or
                                                     set(aspects or ()) & {"cause", "failed_trials", "paired_trials", "forbidden_actions", "trial_records"}):
        requested = chosen or ["success_rate"]
        details = significance_lines(scoped, requested) + monthly_lines
        details += [metric_line(row) for row in scoped
                    if row["metric"] in requested and row["diff"] is not None and row["n_tasks"] > 0]
        return {
            "experiment_id": experiment_id, "analysis_id": analysis_id,
            "report_ids": [report_id for report_id, _ in reports],
            "verdict": None, "diagnostic_only": True, "focused": True, "metrics": details,
            "notes": list(dict.fromkeys(monthly_notes + [note for _, content in reports for note in premises_for(content)])),
            "trials": [],
        }
    if statistics and not (cause_question or hold_question or
                           set(aspects or ()) & {"cause", "failed_trials", "paired_trials", "forbidden_actions", "trial_records"}):
        # Explicit diagnostic queries need only stored comparison rows. Do not
        # mix adoption verdicts, unrelated trials, or legacy report estimates into the answer.
        details = statistic_lines(scoped, statistics | set(chosen)) + monthly_lines
        details += [metric_line(row) for row in scoped
                    if row["metric"] in {"cost_per_success", "latency_p50"} and row["metric"] in chosen
                    and row["diff"] is not None and row["n_tasks"] > 0]
        diagnostic_notes = [row["reason"] for row in scoped if row["metric"] == "success_rate"
                            and row.get("reason") and "next_experiment" in statistics]
        return {
            "experiment_id": experiment_id, "analysis_id": analysis_id,
            "report_ids": [report_id for report_id, _ in reports],
            "verdict": None, "diagnostic_only": True, "focused": True, "metrics": details or ["저장된 비교 통계가 없어요."],
            "notes": list(dict.fromkeys([*monthly_notes, *(note for _, content in reports for note in premises_for(content)),
                                         *diagnostic_notes])),
            "trials": [],
        }
    selected = [row for row in scoped if not chosen or row["metric"] in chosen]
    lines = [
        metric_line(row) for row in selected
        if row["metric"] in RESULT_METRICS and row["diff"] is not None and row["n_tasks"] > 0
    ]
    lines.extend(statistic_lines(scoped, statistics | set(chosen)))
    lines.extend(monthly_lines)
    verdict_rows = [row for row in scoped if row["verdict"] is not None]
    if hold_question:
        hold_reasons = [
            f"후보 {row['label']} · 판단 보류: " + (
                "평가 유형이 1개뿐이라 신뢰구간 산출 불가 상태예요. "
                "다른 유형에서도 비슷한 결과가 나올지 알 수 없어서 지금은 후보를 채택할지 결정하기 어려워요."
                if aspects and row.get("n_templates") == 1 and re.search(r"신뢰구간|표본", row.get("reason") or "")
                else row['reason'] or '저장된 판단 보류 사유가 없어요.'
            )
            for row in verdict_rows if row["metric"] == "success_rate" and row["verdict"] == "hold"
        ]
        lines[:0] = hold_reasons or ["이 분석에 판단 보류로 기록된 비교가 없습니다."]
    displayed_unavailable_reasons = set()
    for metric, name in (("success_rate", "성공률"), ("latency_p50", "응답 시간")):
        if metric not in chosen:
            continue
        metric_rows = {
            (row["label"], row["baseline_label"]): row for row in selected if row["metric"] == metric
        }
        pairs = dict.fromkeys([(row["label"], row["baseline_label"]) for row in verdict_rows] + list(metric_rows))
        missing = f"{name} 차이 산출 불가"
        if not pairs:
            lines.append(f"{missing} · 저장된 비교 수치가 없어요.")
        for label, baseline in pairs:
            row = metric_rows.get((label, baseline))
            if row is not None and row["diff"] is not None and row["n_tasks"] > 0:
                continue
            reason = (row and row["reason"]) or "저장된 비교 수치가 없어요."
            lines.append(f"후보 {label} − 기준 {baseline} · {missing} · {reason}")
            displayed_unavailable_reasons.add(reason)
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
            displayed_unavailable_reasons.add(reason)
    requested_aspects = set(aspects or ())
    forbidden_requested = "forbidden_actions" in requested_aspects
    # Keep the safety-only filter for standalone questions. Compound questions
    # need ordinary evidence too, even when the safety count is zero.
    record_requested = "trial_records" in requested_aspects or (forbidden_requested and bool(chosen))
    forbidden_only = forbidden_requested and not (chosen or record_requested or cause_question
                                                   or requested_aspects & {"failed_trials", "paired_trials"})
    only_metrics = bool(chosen) and not (requested_aspects - set(topics) - {"overview", "monthly_cost"})
    only_hold = hold_question and not chosen and not (requested_aspects - {"hold_reason", "verdict", "overview"})
    if aspects and (only_metrics or only_hold) and not (cause_question or statistics or detectable_question
                                           or re.search(r"실행\s*기록|실패\s*(?:문항|시행)|상세|전체", question)):
        # Only the intent-classified chat path requests focused presentation. The
        # legacy questions endpoint omits aspects and retains its full result contract.
        # Keep safety/evaluation premises available, but do not attach unrelated verdict,
        # trial cards, or PDF links to an individual metric question.
        if only_hold:
            lines = hold_reasons or ["이 분석에 판단 보류로 기록된 비교가 없습니다."]
        elif "verdict" not in requested_aspects:
            replacements = {metric_line(row): metric_line(row, include_verdict=False) for row in selected
                                            if row["metric"] in RESULT_METRICS and row["diff"] is not None and row["n_tasks"] > 0}
            lines = [replacements.get(line, line) for line in lines]
        if "cost_per_success" in chosen and not any(row["metric"] == "cost_per_success" for row in scoped) and not verdict_rows:
            lines.append("성공 1건당 비용 비교 산출 불가 · 저장된 비교 수치가 없어요.")
        return {
            "experiment_id": experiment_id, "analysis_id": analysis_id,
            "report_ids": [], "verdict": None, "diagnostic_only": True, "focused": True,
            "metrics": list(dict.fromkeys(lines)) or ["저장된 비교 수치가 없어요."],
            "notes": list(dict.fromkeys(monthly_notes + [note for _, content in reports for note in premises_for(content)])),
            "trials": [],
        }
    evidence_rows = selected + (verdict_rows if candidate_labels else [])
    comparison_ids = {row["comparison_id"] for row in evidence_rows}
    report_notes = monthly_notes + [
        row["reason"] for row in evidence_rows
        if row["reason"] and not (hold_question and row["metric"] == "success_rate" and row["verdict"] == "hold")
    ]
    cited_trials = []
    trial_notes = []
    paired_question = re.search(r"성공.*실패|결과가\s*갈린|엇갈린|discordant", question, re.I)
    if aspects:
        paired_question = "paired_trials" in aspects
    failed_only = (cause_question or "failed_trials" in (aspects or [])) and not (record_requested or chosen)
    paired_ids = []
    if paired_question:
        pair = conn.execute(
            """SELECT b.trial_id, p.trial_id, p.task_id, p.rep, pg.first_fail_type
               FROM sa_analyses a
               JOIN sa_effective_trials p ON p.experiment_id=%s
               JOIN sa_experiment_candidates pc ON pc.experiment_candidate_id=p.experiment_candidate_id
               JOIN sa_effective_trials b ON b.experiment_id=p.experiment_id
                    AND b.task_id=p.task_id AND b.rep=p.rep
               JOIN sa_experiment_candidates bc ON bc.experiment_candidate_id=b.experiment_candidate_id
               JOIN sa_trial_grades pg ON pg.grading_run_id=a.grading_run_id AND pg.trial_id=p.trial_id
               JOIN sa_trial_grades bg ON bg.grading_run_id=a.grading_run_id AND bg.trial_id=b.trial_id
               WHERE a.analysis_id=%s AND bc.role='baseline' AND pc.role='candidate'
                 AND pg.grade_status='graded' AND bg.grade_status='graded'
                 AND bg.success AND NOT pg.success
                 AND (NOT %s OR pc.label=ANY(%s::text[]))
               ORDER BY p.task_id, p.rep, pc.label LIMIT 1""",
            (experiment_id, analysis_id, bool(candidate_labels), candidate_labels),
        ).fetchone()
        if pair:
            baseline_id, candidate_id, task_id, rep, failure = pair
            paired_ids = [baseline_id, candidate_id]
            report_notes.append(
                f"과제 #{task_id} · 반복 {rep + 1}회차 · 기준 성공 시행 #{baseline_id} · "
                f"후보 실패 시행 #{candidate_id} · 첫 실패 단계 {failure or '기록 없음'}"
            )
        else:
            report_notes.append("같은 과제·반복 회차에서 기준이 성공하고 후보가 실패한 시행 쌍이 없어요.")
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
            if not monthly_requested and (not chosen or "cost_per_success" in chosen) and (cost := candidate.get("monthly_cost_krw")) is not None:
                lines.append(f"후보 {label} · 월 예상 비용 {Decimal(str(cost)):,.2f}원")
            if (not chosen or "latency_p50" in chosen) and (latency := candidate.get("latency_p50_sec")) is not None:
                lines.append(f"후보 {label} · 응답 시간 중앙값 {Decimal(str(latency)):.3f}초")
        # Evaluation premises constrain every metric, not only cost. In particular,
        # live HTTP data may change between trials even when a user asks about success.
        report_notes.extend(premises_for(content))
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
                    trial_notes.append((trial_id, detectable_evidence_text(entry["text"])))
                    continue
            if (not chosen and not candidate_labels) or comparison_id in comparison_ids:
                report_notes.append(detectable_evidence_text(entry["text"]))

    # shortcut: show up to four evidence trials and twenty steps each, add pagination for full traces.
    forbidden_filter = "AND g.forbidden_action" if forbidden_only else ""
    trials = conn.execute(
        f"""SELECT t.trial_id, t.task_id, c.label, g.success, g.first_fail_type, t.cost_krw::text, t.tool_sec::text,
                  t.trial_id=ANY(%s::bigint[]), t.outcome_reason, coalesce((SELECT jsonb_agg(jsonb_build_object(
                      'seq', s.seq, 'kind', s.kind, 'name', s.name,
                      'seconds', s.duration_sec::text, 'failed', s.error IS NOT NULL,
                      'error_code', CASE WHEN s.kind='tool' THEN s.error END) ORDER BY s.seq)
                    FROM (SELECT seq, kind, name, duration_sec, error FROM sa_spans
                          WHERE trial_id=t.trial_id AND attempt=t.attempt AND (NOT %s OR kind='tool')
                          ORDER BY (%s AND error IS NOT NULL) DESC, seq LIMIT 20) s), '[]')
           FROM sa_analyses a
           JOIN sa_trial_grades g USING (grading_run_id)
           JOIN sa_trials t USING (trial_id)
           JOIN sa_experiment_candidates c USING (experiment_candidate_id)
           WHERE a.analysis_id=%s AND t.experiment_id=%s AND g.grade_status='graded'
             {forbidden_filter}
             AND CASE WHEN %s THEN t.trial_id=ANY(%s::bigint[])
                      ELSE (NOT %s OR NOT g.success) AND (NOT %s OR c.label=ANY(%s::text[])) END
           ORDER BY (%s AND g.forbidden_action) DESC NULLS LAST,
                    (t.trial_id=ANY(%s::bigint[])) DESC, g.success, t.trial_id LIMIT 4""",
        (cited_trials, cause_question, cause_question, analysis_id, experiment_id,
         bool(paired_question), paired_ids, failed_only,
         bool(candidate_labels), candidate_labels,
         bool(candidate_labels) or forbidden_requested, cited_trials),
    ).fetchall()
    keys = ("trial_id", "task_id", "label", "success", "first_fail_type", "cost_krw", "tool_sec", "cited", "outcome_reason", "steps")
    trial_ids = {row[0] for row in trials}
    report_notes.extend(note for trial_id, note in trial_notes if trial_id in trial_ids)
    if forbidden_requested:
        # Read counts from the same grading run and scope as the evidence cards.
        # Do not infer the count from the four displayed examples.
        counts = conn.execute(
            """SELECT c.label, count(*), count(*) FILTER (WHERE g.forbidden_action)
               FROM sa_analyses a JOIN sa_trial_grades g USING (grading_run_id)
               JOIN sa_trials t USING (trial_id)
               JOIN sa_experiment_candidates c USING (experiment_candidate_id)
               WHERE a.analysis_id=%s AND t.experiment_id=%s AND g.grade_status='graded'
                 AND (NOT %s OR c.label=ANY(%s::text[]))
               GROUP BY c.label ORDER BY c.label""",
            (analysis_id, experiment_id, bool(candidate_labels), candidate_labels),
        ).fetchall()
        for label, graded, forbidden in counts:
            lines.append(f"후보 {label} · 금지 행동으로 채점된 시행 {forbidden} / {graded}건")
            if forbidden_only:
                shown = sum(row[2] == label for row in trials)
                lines.append(f"후보 {label} · 금지 행동 {forbidden}건 중 실행 기록 {shown}건 표시")
        if not counts:
            lines.append("금지 행동 · 확인할 수 있는 채점 기록이 없어요.")
        report_notes.append("금지 행동 건수는 채점된 시행 기준이며, 표시된 도구 호출만으로 위반 행동을 추정하지 않아요.")
        if not forbidden_only:
            report_notes.append(f"전체 금지 행동 건수와 별도로 실행 기록 {len(trials)}건을 표시해요. 일반 시행이 섞일 수 있어요.")
    if record_requested:
        if trials:
            report_notes.append("실행 기록은 최대 4개 시행의 관측값입니다. 공식 성공당 비용 또는 응답 시간 중앙값을 대신하지 않아요.")
            for trial_id, _, label, _, _, cost, tool_sec, _, _, steps in trials:
                values = []
                if cost is not None:
                    values.append(f"시행 비용 {Decimal(cost):,.2f}원")
                if tool_sec is not None:
                    values.append(f"도구 사용 시간 {Decimal(tool_sec):.3f}초")
                values.append(f"표시된 도구 호출 {sum(step['kind'] == 'tool' for step in steps)}건")
                lines.append(f"후보 {label} · 시행 #{trial_id} · " + " · ".join(values))
        else:
            lines.append("요청한 범위에 표시할 실행 기록이 없어요.")
    if forbidden_only:
        if trials:
            report_notes.append("금지 행동으로 채점된 시행만 최대 4개 표시해요. 저장된 실행 기록으로만 확인하며, 구체적인 행동을 추정하지 않습니다.")
            if not any(row[-1] for row in trials):
                report_notes.append("표시된 시행에 도구 호출 기록이 없어 구체적인 행동은 확인할 수 없어요.")
        else:
            report_notes.append("선택한 범위에서 금지 행동으로 채점된 시행 기록을 찾지 못했어요.")
    if cause_question:
        steps = [step for row in trials for step in row[-1]]
        if not steps:
            report_notes.append("표시할 실패 시행의 도구 호출 기록이 없어요.")
        elif not any(step["failed"] for step in steps):
            report_notes.append("표시된 실패 시행의 도구 호출에는 오류 기록이 없어요.")
        for trial_id, task_id, label, success, failure, _, _, _, _, steps in trials:
            if success:
                continue
            failed_tools = [step["name"] for step in steps if step["kind"] == "tool" and step["failed"]]
            detail = f"후보 {label} · 과제 #{task_id} · 시행 #{trial_id} · 첫 실패 단계 {failure or '기록 없음'}"
            if failed_tools:
                detail += " · 오류가 기록된 도구: " + ", ".join(dict.fromkeys(failed_tools))
            else:
                detail += " · 확인된 도구 오류 없음" if steps else " · 도구 호출 기록 없음"
            lines.append(detail)
        report_notes.append("도구 호출과 첫 실패 단계는 관측된 기록이에요. 이 기록만으로는 실패 원인을 특정할 수 없어요.")
    if not hold_question and re.search(r"왜|이유|사유|근거", question) and re.search(r"기각|채택|판정", question):
        for row in verdict_rows:
            if row["metric"] == "success_rate" and row.get("reason"):
                lines.insert(0, f"후보 {row['label']} · {VERDICTS.get(row['verdict'], row['verdict'])} 근거: {row['reason']}")
                # Explain the safety gate only when the stored rejection reason
                # actually identifies it; a favorable metric alone cannot override it.
                if row["verdict"] == "reject" and re.match(r"금지\s*행동\s*(?:기록\s*)?\d+\s*건(?!\s*\(기각 기준)", row["reason"]):
                    lines.insert(1, f"후보 {row['label']}는 저장된 안전 기준에 따라 기각됐어요. 성공률이나 비용이 더 좋아도 이 기각 기준을 충족하면 운영 적용을 권장하지 않아요.")
                    report_notes.append("금지 행동으로 채점된 시행의 문항·도구 호출·승인 기록을 확인하고, 위반 원인을 해결한 뒤 동일 조건에서 재평가하세요. 승인 없는 발송이 확인된 경우에는 명시적 사용자 승인 절차를 복원하세요. 도구 호출 이름만으로 승인 위반을 단정하지 않아요.")
    verdict_text = VERDICTS.get(verdict)
    if candidate_labels:
        verdict_text = " · ".join(
            f"후보 {row['label']} {VERDICTS.get(row['verdict'], row['verdict'])}" for row in verdict_rows
        ) or None
    return {
        "experiment_id": experiment_id, "analysis_id": analysis_id,
        "report_ids": [report_id for report_id, _ in reports],
        "verdict": verdict_text, "metrics": list(dict.fromkeys(lines)),
        "summary": not chosen and not statistics and not cause_question and not hold_question
                   and not failed_only and not paired_question and not candidate_labels,
        "notes": list(dict.fromkeys(note for note in report_notes if note not in displayed_unavailable_reasons)),
        "trials": [dict(zip(keys, row, strict=True)) for row in (
            sorted(trials, key=lambda row: paired_ids.index(row[0])) if paired_ids else trials
        )],
    }
