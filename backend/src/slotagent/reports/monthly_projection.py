"""Transient PDF simulation using the same measured attempt costs as the web UI."""

import math


MAX_SAFE_INTEGER = 2**53 - 1


def with_monthly_projection(report: dict, calls: int, attempt_costs: dict) -> dict:
    """Copy only presentation fields; never write back to the saved report."""
    content = report["content"]
    estimates = {}
    for item in attempt_costs["candidates"]:
        average = item["avg_cost_krw"]
        if average is None or not math.isfinite(average) or average < 0:
            continue
        amount = average * calls
        if not math.isfinite(amount) or amount > MAX_SAFE_INTEGER:
            continue
        # JavaScript Math.round for non-negative costs (round half up).
        whole = math.floor(amount)
        rounded = whole + (amount - whole >= 0.5)
        if rounded <= MAX_SAFE_INTEGER:
            estimates[item["label"]] = rounded

    candidates = []
    for original in content.get("candidates", []):
        candidate = {key: value for key, value in original.items() if key != "monthly_cost_krw"}
        if candidate["label"] in estimates:
            candidate["monthly_cost_krw"] = estimates[candidate["label"]]
        candidates.append(candidate)

    note = f"입력한 월 {calls:,}회 기준 추정값 · 실제 청구액 아님"

    def money(value, *, signed=False):
        if value is None:
            return "산출 불가"
        return f"{value:+,}원" if signed and value > 0 else f"{value:,}원"

    pairs = []
    for pair in content.get("comparison_table", []):
        a, b = estimates.get(pair["baseline_label"]), estimates.get(pair["candidate_label"])
        rows = [row for row in pair["rows"] if row["metric"] != "예상 월 비용"]
        rows.append({"metric": "예상 월 비용", "baseline": money(a), "candidate": money(b),
                     "change": money(b - a if a is not None and b is not None else None, signed=True),
                     "interval": "해당 없음", "note": note})
        pairs.append({**pair, "rows": rows})

    premises = [p for p in content.get("premises", [])
                if not p.startswith(("예상 월 비용", "월 호출 수 미입력")) and not p.endswith("월 비용 산출 불가")]
    premises.append(f"예상 월 비용 = 풀이 1회 평균 기록 비용 × 월 {calls:,}회 (다운로드 시 입력한 가정). 실제 청구액 아님.")
    return {**report, "content": {**content, "candidates": candidates, "comparison_table": pairs, "premises": premises}}
