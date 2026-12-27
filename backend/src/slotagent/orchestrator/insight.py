"""① 챗봇용 문제점 조회: 끝난 비교에서 성공이 엇갈린 연습(dev) 문항과 도구 사용 차이. 본체는 orchestrator.diagnose.

- LLM 을 부르지 않고 저장하지 않습니다. 관찰이며 판정·통계에 쓰지 않습니다.
- held 문항은 읽지 않습니다(열람 기록도 안 남음). 다른 팩에서 held 인 유형과 공개 제한 유형은 읽은 뒤 뺍니다.
- 그래서 수치는 결과 화면·리포트(전체 문항)와 다를 수 있습니다. 성공률처럼 말하지 않습니다.
"""

from __future__ import annotations

from slotagent.api.eng_limits import check_result_access
from slotagent.engine.advance import final_analysis_id
from slotagent.grading.eng_explain import PUBLIC_ONLY, TREAT_AS_HELD
from slotagent.orchestrator import diagnose


def problems(conn, experiment_id: int, user_id: int) -> dict:
    """status: not_ready(최종 분석 전) · no_practice_tasks(볼 수 있는 연습 문항 없음) · no_pairs(둘 다 채점된 짝 없음)
    · no_difference(엇갈린 짝 없음) · ready. 남의 실험·기간이 지난 결과는 CheckError."""
    check_result_access(conn, user_id, experiment_id)
    out = {"status": "not_ready", "experiment_id": experiment_id, "analysis_id": None,
           "notice": diagnose.NOTICE, "excluded_tasks": 0, "comparisons": []}
    analysis_id = final_analysis_id(conn, experiment_id)
    if analysis_id is None:
        return out
    out["analysis_id"] = analysis_id
    run_id = conn.execute("SELECT grading_run_id FROM sa_analyses WHERE analysis_id=%s", (analysis_id,)).fetchone()[0]
    # 다시 실행한 풀이가 있으면 통계와 같이 마지막 풀이만 봄
    current = {r[0] for r in conn.execute("SELECT trial_id FROM sa_effective_trials WHERE experiment_id=%s", (experiment_id,))}
    loaded = [t for t in diagnose.load_trials(conn, run_id, split="dev") if t["trial_id"] in current]
    hidden = TREAT_AS_HELD | PUBLIC_ONLY | {r[0] for r in conn.execute("SELECT code FROM sa_templates WHERE split='held'")}
    trials = [t for t in loaded if t["template"] not in hidden]
    out["excluded_tasks"] = len({t["task"] for t in loaded} - {t["task"] for t in trials})
    if not trials:
        return out | {"status": "no_practice_tasks"}
    roles = conn.execute("SELECT label, role FROM sa_experiment_candidates WHERE experiment_id=%s ORDER BY label",
                         (experiment_id,)).fetchall()
    baseline = next(label for label, role in roles if role == "baseline")
    out["comparisons"] = [_comparison(trials, baseline, label) for label, role in roles if role == "candidate"]
    rows = out["comparisons"]
    status = "ready" if any(c["diverging_pairs"] for c in rows) else \
        "no_difference" if any(c["compared_pairs"] for c in rows) else "no_pairs"
    return out | {"status": status}


def _comparison(trials: list[dict], baseline: str, candidate: str) -> dict:
    mine = [t for t in trials if t["label"] in (baseline, candidate) and t["success"] is not None]
    sides: dict[tuple, dict] = {}
    for t in mine:
        sides.setdefault((t["task"], t["rep"]), {})[t["label"]] = t["success"]
    pairs = {key: side for key, side in sides.items() if len(side) == 2}
    split = {key: side for key, side in pairs.items() if side[baseline] != side[candidate]}
    # 외부 에이전트는 관문을 지난 도구만 기록돼, 기록에 없다고 안 불렀다고 말할 수 없음
    complete = not any((t["snapshot"].get("whole_agent") or {}).get("run_by") == "cli" for t in mine)
    diag = diagnose.diagnose(mine, baseline=baseline, candidate=candidate)
    return {
        "baseline": baseline, "candidate": candidate,
        "compared_tasks": len({task for task, _ in pairs}), "diverging_tasks": len({task for task, _ in split}),
        "compared_pairs": len(pairs), "diverging_pairs": len(split),
        "candidate_only_success": sum(side[candidate] for side in split.values()),
        "baseline_only_success": sum(side[baseline] for side in split.values()),
        "tool_log_complete": complete,
        "unexplained_pairs": diag["uncovered"] if complete else None,
        "groups": _groups(diag) if complete else [],
    }


def _groups(diag: dict) -> list[dict]:
    """이긴 쪽별 도구 카드. diagnose.render 와 같은 기준(짝마다 대표 관찰만)과 문장."""
    groups = []
    labels = (diag["baseline"], diag["candidate"])
    for winner, loser in (labels, labels[::-1]):
        cards = []
        for row in diag["tools"]:
            found = [(r["code"], [e for e in r["evidence"] if e["top"]]) for r in row["reasons"]
                     if r["code"] in diagnose.WINS and r["winner"] == winner]
            differences = [{"code": code, "pairs": len(top), "tasks": len({e["task"] for e in top}),
                            "text": diagnose.CARD[code].format(loser=loser), "look": diagnose.LOOK[code]}
                           for code, top in found if top]
            if differences:
                cards.append({"tool": row["tool"], "differences": differences})
        if cards:
            groups.append({"winner": winner, "loser": loser, "cards": cards})
    return groups
