"""Render practice-only observations. Never calculate a rate or infer causality."""
from slotagent.chatbot.results import restricted_report
from slotagent.orchestrator import improve, insight

STATUS = {
    "not_ready": "최종 분석이 아직 끝나지 않았어요.",
    "no_practice_tasks": "볼 수 있는 연습 문항이 없어 문제점을 분석할 수 없어요.",
    "no_pairs": "두 후보가 모두 채점된 연습 문항이 없어 비교할 수 없어요.",
    "no_difference": "비교한 연습 문항에서는 성공·실패가 엇갈리지 않았어요.",
}


def combine(result: dict, observation: dict) -> dict:
    """Keep official results distinct from practice-only observations in one read."""
    if "message" in result or result.get("restricted_result"):
        return result
    if (result.get("experiment_id") != observation.get("experiment_id")
            or result.get("analysis_id") is None
            or result.get("analysis_id") != observation.get("analysis_id")):
        return {**result, "notes": [*result.get("notes", []),
                                    "문제점 조회의 분석 시점이 일치하지 않아 함께 표시하지 않았어요. 다시 조회해 주세요."]}
    observed = [f"연습 문항 관찰 · {line}" for line in observation.get("metrics", [])]
    return {**result, "summary": False,
            "metrics": [*result.get("metrics", []),
                        "문제점 및 개선 방향 (연습 문항 관찰이며 전체 실험 판정·성공률과 별개)", *observed],
            "notes": list(dict.fromkeys([*result.get("notes", []), *observation.get("notes", [])])),
            "improvement_offer": bool(observation.get("improvement_offer"))}


def _eligible(conn, experiment_id: int) -> bool:
    # The authoritative draft endpoint checks these conditions again on approval.
    status = conn.execute("SELECT status FROM sa_experiments WHERE experiment_id=%s", (experiment_id,)).fetchone()
    kinds = [k for (k,) in conn.execute(
        """SELECT c.component_kind FROM sa_experiment_candidates ec JOIN sa_candidates c USING (candidate_id)
           WHERE ec.experiment_id=%s AND ec.role='candidate'""", (experiment_id,)).fetchall()]
    return bool(status and status[0] == "done" and kinds and set(kinds) <= set(improve.EDITABLE_KINDS))


def answer(conn, experiment_id: int, user_id: int, *, candidates: list[str], offer: bool = False) -> dict:
    data = insight.problems(conn, experiment_id, user_id)
    if conn is not None and data.get("analysis_id") is not None:
        reports = conn.execute(
            "SELECT report_id, content FROM sa_reports WHERE experiment_id=%s AND analysis_id=%s",
            (experiment_id, data["analysis_id"]),
        ).fetchall()
        if restricted_report(reports):
            return {"experiment_id": experiment_id, "analysis_id": data["analysis_id"], "report_ids": [],
                    "verdict": None, "focused": True, "diagnostic_only": True, "restricted_result": True,
                    "metrics": ["고객 자료 평가 또는 표시 정책 미확인: 개별 시행 성공·실패 및 문제점 관찰은 표시하지 않아요."],
                    "notes": [], "trials": [], "improvement_offer": False}
    # If the question names both the reference and selected alternatives, only
    # show the requested alternatives rather than every comparison to that reference.
    selected_alternatives = {row["candidate"] for row in data["comparisons"] if row["candidate"] in candidates}
    rows = [row for row in data["comparisons"] if not candidates or row["candidate"] in selected_alternatives
            or (not selected_alternatives and row["baseline"] in candidates)]
    if candidates and not rows and data["status"] in {"ready", "no_difference", "no_pairs"}:
        message = "선택한 후보의 비교 기록이 없어요. 기준과 비교할 후보 이름을 확인해 주세요."
        rows = []
    else:
        message = STATUS.get(data["status"])
    metrics = []
    observable_loss = False
    if message:
        metrics.append(message)
    for row in rows:
        baseline, candidate = row["baseline"], row["candidate"]
        metrics.append(f"후보 {candidate} − 기준 {baseline}: 연습 문항 {row['compared_tasks']}개 중 {row['diverging_tasks']}개에서 결과가 엇갈렸어요.")
        metrics.append(f"반복을 포함한 비교 {row['compared_pairs']}짝 중 {row['diverging_pairs']}짝이 엇갈렸어요. 기준만 성공 {row['baseline_only_success']}짝, 후보만 성공 {row['candidate_only_success']}짝.")
        if not row["compared_pairs"] or not row["diverging_pairs"]:
            continue
        if not row["tool_log_complete"]:
            metrics.append("도구 기록이 완전하지 않아 도구 사용 차이는 비교하지 않았어요.")
            continue
        differences = [(group, card, diff) for group in row["groups"] for card in group["cards"] for diff in card["differences"]]
        observable_loss |= (not candidates or candidate in candidates) and any(g["loser"] == candidate for g, _, _ in differences)
        if not differences:
            metrics.append("도구 사용 차이로는 결과가 엇갈린 이유를 설명할 수 없어요.")
        for group, card, diff in sorted(differences, key=lambda item: item[2]["pairs"], reverse=True)[:3]:
            metrics.append(f"{card['tool']}: {diff['tasks']}개 문항({diff['pairs']}짝)에서 {diff['text']} (성공 쪽 {group['winner']}, 실패 쪽 {group['loser']}). 먼저 확인해 볼 곳: {diff['look']}.")
        if row["unexplained_pairs"]:
            metrics.append(f"도구 사용 차이로 설명되지 않은 짝: {row['unexplained_pairs']}짝.")
    eligible = offer and observable_loss and _eligible(conn, experiment_id)
    if offer and not eligible:
        metrics.append("현재 확인된 근거와 지원 조건으로는 도구 개선 초안 생성을 제안하기 어려워요.")
        if observable_loss:
            metrics.append("자동 초안은 도구 묶음·도구 검색 구성에 한해 지원해요. 에이전트 전체, 모델 또는 프롬프트 변경은 직접 구성한 뒤 별도 비교해 주세요.")
    if eligible:
        metrics.append("연습 문항의 도구 차이를 바탕으로 이 실험의 지원 대상 후보 전체에 대한 개선 초안을 요청할 수 있어요. 모델 비용이 발생하며, 아래에서 직접 동의해야 시작합니다.")
    return {"experiment_id": experiment_id, "analysis_id": data["analysis_id"], "report_ids": [],
            "verdict": None, "diagnostic_only": True, "focused": True, "practice_insight": True, "metrics": metrics,
            "notes": [data["notice"], "연습 문항의 관찰 수이며 전체 실험의 성공률·판정과 다릅니다. 도구별 짝 수는 중복될 수 있습니다.",
                      f"공개 제한으로 제외된 연습 문항: {data['excluded_tasks']}개."],
            "trials": [], "improvement_offer": bool(eligible)}
