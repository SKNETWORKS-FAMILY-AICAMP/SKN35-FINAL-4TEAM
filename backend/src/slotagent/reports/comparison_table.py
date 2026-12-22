"""One display projection for web and PDF, based on immutable comparison rows."""

from slotagent.stats.sample_size import MIN_COMPUTABLE_TEMPLATES

METRICS = (
    ("success_rate", "성공률", 100, 1, "%", "%p"),
    ("cost_per_success_krw", "성공 1건당 비용", 1, 4, "원", "원"),
    ("latency_p50_sec", "풀이 시간 중앙값", 1, 3, "초", "초"),
)


def _format(value, scale, digits, unit, signed=False):
    if value is None:
        return "산출 불가"
    number = float(value) * scale
    return f"{number:+,.{digits}f}{unit}" if signed else f"{number:,.{digits}f}{unit}"


def with_comparison_table(conn, analysis_id, content):
    """Project stored values only; old snapshots are enriched without writing them."""
    if "comparison_table" in content:
        return content
    rows = conn.execute(
        """SELECT c.comparison_id, b.label, e.label, c.metric, c.baseline_value, c.candidate_value,
                  c.diff, c.ci_low, c.ci_high, c.ci_level, c.n_tasks, c.n_templates, c.verdict, c.diagnostics
             FROM sa_comparisons c JOIN sa_experiment_candidates b ON b.experiment_candidate_id=c.baseline_id
             JOIN sa_experiment_candidates e ON e.experiment_candidate_id=c.exp_candidate_id
            WHERE c.analysis_id=%s AND c.metric IN ('success_rate','cost_per_success_krw','latency_p50_sec')
            ORDER BY c.comparison_id""", (analysis_id,),
    ).fetchall()
    pairs = {}
    for cid, base, candidate, metric, a, b, diff, lo, hi, level, tasks, templates, verdict, diag in rows:
        pairs.setdefault((base, candidate), {})[metric] = (cid, a, b, diff, lo, hi, level, tasks, templates, verdict, diag)
    monthly = {c["label"]: c.get("monthly_cost_krw") for c in content.get("candidates", [])}
    evidence_ids = {e.get("comparison_id") for e in content["evidence"]}
    evidence = list(content["evidence"])
    customer_data = any("HTTP MCP 포함" in p or "고객 실행 환경" in p for p in content.get("premises", []))
    table = []
    for (base, candidate), values in pairs.items():
        primary = values.get("success_rate")
        if primary is None or primary[9] is None:
            continue
        items = []
        for metric, name, scale, digits, unit, delta_unit in METRICS:
            row = values.get(metric)
            item = {"metric": name, "baseline": "산출 불가", "candidate": "산출 불가", "change": "산출 불가",
                    "interval": "산출 불가", "note": "저장된 측정값 없음"}
            if row is not None:
                cid, a, b, diff, lo, hi, level, tasks, templates, _, diag = row
                item["comparison_id"] = cid
                item["note"] = f"포함 {tasks}문항 / {templates}유형 · 비교 #{cid}"
                if metric == "latency_p50_sec":
                    basis = (diag or {}).get("time_basis")
                    item["note"] += {"wall_sec": " · 전체 경과 시간", "llm_sec+tool_sec": " · LLM+도구 시간"}.get(basis, " · 시간 기준 미기록")
                if tasks and a is not None and b is not None:
                    item.update(baseline=_format(a, scale, digits, unit), candidate=_format(b, scale, digits, unit),
                                change=_format(diff, scale, digits, delta_unit, True))
                    if templates >= MIN_COMPUTABLE_TEMPLATES and None not in (lo, hi, level):
                        item["interval"] = (f"{float(level):.1%} [{_format(lo, scale, digits, delta_unit, True)}, "
                                            f"{_format(hi, scale, digits, delta_unit, True)}]")
                if metric == "success_rate" and customer_data:
                    item.update(baseline="표시 제한", candidate="표시 제한", change="표시 제한", interval="표시 제한")
                    item["note"] += " · 고객 자료 성공률 비표시"
                if cid not in evidence_ids:
                    evidence.append({"comparison_id": cid, "text": f"{base}/{candidate} · {name} · 저장된 비교표 근거"})
                    evidence_ids.add(cid)
            items.append(item)
        a, b = monthly.get(base), monthly.get(candidate)
        items.append({"metric": "예상 월 비용", "baseline": _format(a, 1, 2, "원"), "candidate": _format(b, 1, 2, "원"),
                      "change": _format(b - a if a is not None and b is not None else None, 1, 2, "원", True),
                      "interval": "해당 없음", "note": "리포트 저장 추정값 · 실제 청구액 아님"})
        table.append({"baseline_label": base, "candidate_label": candidate, "verdict": primary[9], "rows": items})
    return {**content, "evidence": evidence, "comparison_table": table}
