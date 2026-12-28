"""Render stored analysis diagnostics without computing or changing verdicts."""

import re

SIGNIFICANCE_PATTERN = re.compile(r"통계적(?:으로)?\s*유의|유의미|유의성")

STATISTIC_PATTERNS = {
    "success_conclusion": re.compile(r"성공률\s*(?:의\s*)?(?:결론|판정|우월|비열등)|success_conclusion", re.I),
    "next_experiment": re.compile(
        r"다음\s*실험|추가(?:로)?\s*(?:필요|문항|유형|비용)|(?:문항|유형).*더\s*(?:필요|해야)|next_experiment", re.I
    ),
    "isolation_unverified": re.compile(r"격리\s*(?:기록|미확인|미검증|제외|확인)|isolation_unverified", re.I),
}

NEXT_STATUS = {
    "finish_first": "남은 풀이를 먼저 끝내야 합니다.",
    "not_applicable": "문항을 늘려서 해결할 수 있는 보류 사유가 아닙니다.",
    "size_enough": "계산상 현재 유형 수로 충분합니다. 실패 원인을 먼저 확인하세요.",
}


def significance_lines(rows: list[dict], metrics: list[str]) -> list[str]:
    """Explain the available evidence, not a newly calculated hypothesis test."""
    names = {"success_rate": "성공률", "cost_per_success": "성공 1건당 비용", "latency_p50": "응답 시간"}
    lines = []
    for metric in metrics or ["success_rate"]:
        if metric not in names:
            continue
        name = names[metric]
        matches = [row for row in rows if row["metric"] == metric]
        if not matches:
            lines.append(f"{name}: 저장된 비교 통계가 없어 통계적 유의성을 판단할 수 없어요.")
        for row in matches:
            prefix = f"후보 {row['label']} − 기준 {row['baseline_label']} · {name}"
            n = row.get("n_templates")
            lo, hi = row.get("ci_low"), row.get("ci_high")
            if n is not None and n < 2:
                detail = (f"평가 유형이 {n}개뿐이라 신뢰구간(차이의 불확실성 범위)을 산출할 수 없어 "
                          "통계적 유의성을 판단할 수 없어요. 이번 결과만으로 두 에이전트의 실력이 다르다고 단정할 수 없습니다.")
            elif row.get("diff") is None or lo is None or hi is None or n is None:
                detail = "저장된 차이 또는 신뢰구간이 없어 통계적 유의성을 판단할 수 없어요."
            elif lo <= 0 <= hi:
                detail = "저장된 차이의 신뢰구간에 0이 포함되어 이 구간만으로는 명확한 차이를 확인할 수 없어요."
            else:
                detail = "저장된 차이의 신뢰구간에 0이 포함되지 않아요. 다만 별도 검정·보정 결과 없이 유의성을 확정하지 않습니다."
            if metric != "success_rate":
                detail += " 비용·시간 비교는 참고용이며 채택 판정과는 별개예요."
            lines.append(f"{prefix}: {detail}")
    return lines


def statistic_lines(rows: list[dict], aspects: set[str]) -> list[str]:
    lines = []
    for row in rows:
        prefix = f"후보 {row['label']} − 기준 {row['baseline_label']}"
        diagnostics = row.get("diagnostics") or {}
        if row["metric"] == "success_rate":
            if "success_conclusion" in aspects:
                conclusion = (diagnostics.get("success_conclusion") or {}).get("text")
                lines.append(f"{prefix} · 성공률 결론(채택 판정과 별개): "
                             f"{conclusion or '저장된 결론 없음'}")
            if "next_experiment" in aspects:
                next_run = diagnostics.get("next_experiment") or {}
                status = next_run.get("status")
                extra = row.get("extra_needed") or {}
                if status == "more_templates":
                    total, templates, tasks, cost = (
                        next_run.get("total_templates"), extra.get("templates"),
                        extra.get("tasks"), extra.get("cost_krw"),
                    )
                    cost_text = (f"추정 {cost:,.2f}원" if cost is not None
                                 and "추정 불가" not in (row.get("reason") or "") else "추정 불가")
                    detail = (f"더 확실한 성공률 비교를 위해 새 실험을 권장해요.\n"
                              f"평가 유형: 전체 유형 {total}개 (현재 대비 추가 유형 {templates}개)\n"
                              f"추가 문항 {tasks}개 · 추가 비용 {cost_text}\n"
                              "새 실험을 설계하기 위한 참고값이며, 기존 실험의 판정을 변경하는 것은 아니에요."
                              if None not in (total, templates, tasks) else "저장된 필요량이 불완전합니다.")
                elif not status and row.get("verdict") == "hold" and extra.get("templates") and extra.get("tasks") is not None:
                    # Legacy analyses stored the estimate but did not store a next_experiment diagnostic.
                    # Use the same read-only presentation as the report, including unknown-cost handling.
                    from slotagent.reports import _followup_text

                    detail = _followup_text(f"{row['baseline_label']}/{row['label']}", extra, diagnostics, row.get("reason"))
                elif (not status and row.get("verdict") == "hold"
                      and row.get("n_templates") == 1
                      and re.search(r"신뢰구간|표본", row.get("reason") or "")):
                    detail = ("추가 실험이 필요해요.\n"
                              "이유: 평가 유형이 1개뿐이라 다른 유형에서도 같은 결과가 나올지 알 수 없어요. "
                              "신뢰구간(차이의 불확실성 범위)도 계산할 수 없습니다.\n"
                              "추천: 새 실험에서 더 다양한 평가 유형을 추가해야 합니다.\n"
                              "추가 유형·문항 수와 비용은 저장된 계획이 없어 추정하지 않습니다.")
                else:
                    detail = NEXT_STATUS.get(status, "저장된 다음 실험 계획 없음")
                lines.append(f"{prefix} · 다음 실험: {detail}")
            if "isolation_unverified" in aspects:
                count = ((row.get("exclusions") or {}).get("by_reason") or {}).get("isolation_unverified")
                detail = f"{count}개 시행 쌍" if count is not None else "저장된 집계 없음"
                lines.append(f"{prefix} · 격리 기록 미확인 제외: {detail}")
        elif row["metric"] in {"cost_per_success", "latency_p50"} and row["metric"] in aspects:
            metric = "성공 1건당 비용" if row["metric"] == "cost_per_success" else "풀이 시간 중앙값"
            unit = "원" if row["metric"] == "cost_per_success" else "초"
            if row["metric"] == "latency_p50" and row.get("n_tasks", 0) > 0:
                baseline, candidate = row.get("baseline_value"), row.get("candidate_value")
                if baseline is not None and candidate is not None:
                    lines.append(f"{prefix} · {metric}: 기준 {baseline:,.2f}{unit}, 후보 {candidate:,.2f}{unit}")
            ratio = diagnostics.get("ratio")
            low, high, level = (diagnostics.get(k) for k in ("ratio_ci_low", "ratio_ci_high", "ratio_ci_level"))
            if ratio is not None:
                interval = (f" ({level * 100:g}% 구간 {low:.3f}~{high:.3f}배)"
                            if None not in (low, high, level) else " (저장된 구간 없음)")
                lines.append(f"{prefix} · {metric} 후보/기준 비율 {ratio:.3f}배{interval} · 참고용")
            basis = {"wall_sec": "전체 경과 시간", "llm_sec+tool_sec": "LLM 시간 + 도구 시간"}.get(
                diagnostics.get("time_basis")
            )
            if basis and row["metric"] == "latency_p50":
                lines.append(f"{prefix} · 시간 측정 기준: {basis}")
    return lines
