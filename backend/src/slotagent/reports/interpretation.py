"""Read-only interpretation of the existing report display projection.

The caller supplies content after comparison/follow-up projection. The result is
an independent presentation object, not part of the persisted report contract.
"""

import re

from slotagent.reports import FOLLOWUP_PREFIX

_DECISIONS = {
    "adopt": ("채택", "저장된 평가 기준에서 채택으로 판정되었습니다. 적용 전에 운영 조건을 확인하세요."),
    "conditional": ("조건부 채택", "저장된 평가 기준에서 조건부 채택으로 판정되었습니다. 판정 근거와 적용 조건을 확인하세요."),
    "hold": ("판단 보류", "현재 결과로는 판단을 보류합니다. 저장된 보류 사유와 후속 실험 정보를 확인하세요."),
    "reject": ("기각", "저장된 평가 기준에서 기각으로 판정되었습니다. 기각 근거와 개선 가능성을 확인하세요."),
}
_UNAVAILABLE = (None, "", "산출 불가", "해당 없음", "표시 제한")


def _restricted(content, pairs):
    # Match the current PDF guard; these markers do not classify the actual data source.
    return (
        any("HTTP MCP 포함" in p or "고객 실행 환경" in p for p in content.get("premises", []))
        or any("격리 기록 미확인" in e.get("text", "") for e in content.get("evidence", []))
        or any(
            row.get(key) == "표시 제한"
            for pair in pairs
            for row in pair.get("rows", [])
            for key in ("baseline", "candidate", "change", "interval")
        )
    )


def _display_direction(delta):
    """Read only the sign of the formatted delta, including rounded zero."""
    match = re.match(r"^([+-])([\d,.]+)", delta or "")
    if not match:
        return None
    if not any(ch in "123456789" for ch in match[2]):
        return "zero"
    return "up" if match[1] == "+" else "down"


def _observation(row):
    metric = row["metric"]
    if any(row.get(key) in _UNAVAILABLE for key in ("baseline", "candidate", "change")):
        return f"{metric}: 비교값 산출 불가. 미기록 값을 0으로 해석하지 않습니다."
    delta = row["change"]
    note = ""
    if metric == "예상 월 비용":
        note = " (저장된 추정값이며 실제 청구액 아님)"
    elif metric == "풀이 시간 중앙값":
        basis = next((v for v in ("전체 경과 시간", "LLM+도구 시간") if v in row.get("note", "")), None)
        note = f" ({basis or '시간 기준 미기록'})"
    # Read the display sign only; never recompute deltas or infer significance.
    direction = _display_direction(delta)
    meaning = {"up": "후보가 기준보다 높게", "down": "후보가 기준보다 낮게",
               "zero": "표시 정밀도에서 차이 없이"}.get(direction)
    if meaning:
        return f"{metric}: {meaning} 관측됨 (변화량 {delta}){note}."
    return f"{metric}: 기준 대비 후보 변화량 {delta}{note}."


def _executive_summary(content, pairs):
    """Summarize the cover's first comparison, without deriving a new verdict."""
    pair = pairs[0]
    rows = {row["metric"]: row for row in pair.get("rows", [])}
    observations = []
    for metric in ("성공률", "예상 월 비용"):
        row = rows.get(metric, {})
        if any(row.get(key) in _UNAVAILABLE for key in ("baseline", "candidate", "change")):
            observations.append(f"{metric} 변화량 산출 불가")
            continue
        direction = _display_direction(row["change"])
        meaning = {"up": "증가", "down": "감소", "zero": "표시 정밀도에서 차이 없음"}.get(direction, "변화")
        estimate = ", 추정값" if metric == "예상 월 비용" else ""
        observations.append(f"{metric} {row['change']}({meaning}{estimate})")
    prefix = "첫 번째 비교 · " if len(pairs) > 1 else ""
    sentences = [
        f"{prefix}{pair['baseline_label']} 대비 {pair['candidate_label']}: "
        + ", ".join(observations) + "입니다."
    ]
    reason = content.get("headline")
    if reason:
        # The full stored reason remains in the detailed section.
        sentences.append("판정 근거: " + (reason[:100] + "…" if len(reason) > 100 else reason.rstrip(".") + "."))
    next_step = {
        "adopt": "적용 전 운영 조건과 상세 판정 근거를 확인하세요.",
        "conditional": "적용 조건과 상세 판정 근거를 확인한 뒤 적용 여부를 결정하세요.",
        "hold": "보류 사유와 후속 실험 정보를 확인한 뒤 판단하세요.",
        "reject": "기각 근거와 개선 가능성을 확인하세요.",
    }.get(content.get("verdict"), "저장된 판정과 상세 근거를 확인하세요.")
    sentences.append("후보별 판정은 상세 비교를 확인하세요." if len(pairs) > 1 else next_step)
    return sentences


def _pair_interpretation(pair, content):
    rows = {row["metric"]: row for row in pair.get("rows", [])}
    decision = pair.get("verdict")
    label, guidance = _DECISIONS.get(decision, ("판정 미기록", "저장된 판정을 확인하세요."))
    primary = rows.get("성공률", {})
    comparison_id = primary.get("comparison_id")
    interval = primary.get("interval")
    observations = [_observation(rows[metric]) for metric in (
        "성공률", "성공 1건당 비용", "풀이 시간 중앙값", "예상 월 비용"
    ) if metric in rows]
    uncertainty = (
        "성공률 신뢰구간 산출 불가 또는 미기록. 관측 차이만으로 우위를 확정하지 않습니다."
        if interval in _UNAVAILABLE
        else f"저장된 성공률 신뢰구간: {interval}. 관측 차이와 기존 판정 근거를 함께 확인하세요."
    )
    followup = []
    hold_reason = None
    if decision == "hold":
        if comparison_id is not None:
            hold_reason = next((item.get("hold_reason") for item in
                                (content.get("detail") or {}).get("pilot_comparisons", [])
                                if item.get("comparison_id") == comparison_id and item.get("hold_reason")), None)
        for entry in content.get("evidence", []):
            prefix = FOLLOWUP_PREFIX + " · "
            if (comparison_id is not None and entry.get("comparison_id") == comparison_id
                    and entry.get("text", "").startswith(prefix)):
                followup.append(entry["text"].removeprefix(prefix))
        if not followup:
            followup.append("저장된 추가 필요 유형/비용 정보 없음. 추가 필요량을 임의로 추정하지 않습니다.")
    return {
        "baseline_label": pair["baseline_label"],
        "candidate_label": pair["candidate_label"],
        "decision": label,
        "guidance": guidance,
        "hold_reason": hold_reason,
        "observations": observations,
        "uncertainty": uncertainty,
        "followup": followup,
        "comparison_ids": list(dict.fromkeys(
            row["comparison_id"] for row in rows.values() if row.get("comparison_id") is not None
        )),
    }


def build_result_interpretation(content):
    """Return a deterministic, JSON-compatible summary without mutating content."""
    pairs = content.get("comparison_table") or []
    if _restricted(content, pairs):
        return {
            "status": "restricted",
            "summary": "기존 리포트의 표시 제한을 준수하여 추가 비교 해석을 제공하지 않습니다. 허용된 상세 결과를 확인하세요.",
            "executive_summary": ["비교 해석은 표시 제한 대상입니다.", "허용된 상세 결과를 확인하세요."],
            "decision_reason": None,
            "pairs": [],
            "cautions": [],
        }
    if not pairs:
        return {
            "status": "unavailable",
            "summary": "저장된 비교 데이터가 없어 종합 비교 해석을 제공할 수 없습니다.",
            "executive_summary": ["저장된 비교 데이터가 없어 핵심 해석을 제공할 수 없습니다.", "상세 평가 결과를 확인하세요."],
            "decision_reason": None,
            "pairs": [],
            "cautions": [],
        }
    label, guidance = _DECISIONS.get(content.get("verdict"), ("판정 미기록", "저장된 판정을 확인하세요."))
    cautions = ["평가에 포함된 문항과 실행 조건에 한정된 결과이며 운영 성과를 보장하지 않습니다."]
    if len(pairs) > 1:
        cautions.append("대표 판정은 전체 후보의 순위나 승자를 의미하지 않습니다. 후보별 비교를 확인하세요.")
    caveats = content.get("caveats") or {}
    if caveats.get("exploratory") is True:
        cautions.append("탐색적 실험 결과입니다.")
    if caveats.get("grader_validated") is False:
        cautions.append("채점 검증 미완료 상태입니다.")
    if content.get("risks"):
        cautions.append("저장된 위험 요인이 있으므로 상세 리포트의 근거를 함께 확인하세요.")
    return {
        "status": "available",
        "summary": f"기존 대표 판정: {label}. {guidance}",
        "executive_summary": _executive_summary(content, pairs),
        "decision_reason": content.get("headline") or None,
        "pairs": [_pair_interpretation(pair, content) for pair in pairs],
        "cautions": cautions,
    }
