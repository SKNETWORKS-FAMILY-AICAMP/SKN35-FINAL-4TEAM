"""Read-only sample projection; never accesses production experiment data."""
from slotagent.reports.pdf import render_report_pdf

# Keep these sample-only values aligned with frontend mocks/demo.ts and example-verdict.ts.
SAMPLE = {
    "B": ("지금 쓰는 도구 26개", 76, 2.15, 1.9),
    "C": ("필요한 것만 8개", 91, 1.46, 1.8),
    "A": ("직접 만든 도구 1개", 72, 0.69, 1.7),
}


def demo_report(selection: str, preference: str, daily_calls: int) -> dict:
    ids = [i for i in ("C", "A") if i in selection]
    best = ids[0]
    verdict = "conditional" if best == "C" and preference == "cost" else "hold"
    criterion = {"cost": "비용", "speed": "속도", "none": "성능"}[preference]
    reason = (
        "정답률 저하 허용 범위 안에서 비용이 줄었지만, 성능 향상은 확정할 수 없어 조건부 채택입니다."
        if verdict == "conditional" else
        "정답률이 5%p 넘게 떨어질 가능성이 있어 추가 검증이 필요합니다." if best == "A" else
        "응답 시간 차이의 신뢰구간이 없어 속도 개선을 확정할 수 없습니다." if preference == "speed" else
        "정답률 차이의 범위가 0을 포함해 성능 향상을 확정할 수 없습니다."
    )
    candidates = []
    for i in ["B", *ids]:
        name, k, cost, seconds = SAMPLE[i]
        candidates.append(dict(label=i, name=name, role="baseline" if i == "B" else "candidate",
                               success={"k": k, "n": 92}, monthly_cost_krw=round(cost * daily_calls * 30, 2),
                               latency_p50_sec=seconds))
    pairs = []
    for i in ids:
        _, k, cost, seconds = SAMPLE[i]
        _, bk, bc, bs = SAMPLE["B"]
        lo, hi = (-23.3, 12.5) if i == "A" else (-1.2, 40.2) if len(ids) > 1 else (0, 37)
        def row(metric, base, candidate, change, interval, note):
            return dict(metric=metric, baseline=base, candidate=candidate, change=change,
                        interval=interval, note=note)
        pairs.append(dict(baseline_label="B", candidate_label=i,
                          verdict=verdict if i == best else "hold", rows=[
            row("성공률", f"{bk/92:.1%}", f"{k/92:.1%}", f"{(k-bk)/92*100:+.1f}%p",
                "산출 불가", f"예시 기록 범위 {lo:+.1f} ~ {hi:+.1f}%p (재계산하지 않음)"),
            row("풀이 시간 중앙값", f"{bs:.1f}초", f"{seconds:.1f}초", f"{seconds-bs:+.1f}초",
                "산출 불가", "예시 기록 중앙값"),
            row("예상 월 비용", f"{bc*daily_calls*30:,.2f}원", f"{cost*daily_calls*30:,.2f}원",
                f"{(cost-bc)*daily_calls*30:+,.2f}원", "해당 없음", "가정값 · 실제 청구액 아님"),
        ]))
    return {"content": {
        "verdict": verdict, "headline": f"예시 판정 · {criterion} 기준: {reason}",
        "candidates": candidates, "comparison_table": pairs, "evidence": [],
        "premises": [
            "예상 월 비용 = 예시 1회 비용 × 하루 {:,}회 × 30일. 실제 청구액 아님.".format(daily_calls),
            "예시 기록: GitHub 연습 데이터, GPT-4.1 mini, 46문제 × 2회, 후보별 92회.",
            "SlotAgent 실험으로 실행한 결과가 아니며 채점 검증 전 기록입니다.",
            "예시 범위는 기존 기록에서 가져왔으며 정식 통계적 신뢰구간을 다시 계산하지 않았습니다.",
        ],
        "risks": [
            "C: 작성자로 PR 찾기 8회 중 1회 실패. 사람이 답을 확인해야 합니다." if best == "C" else
            "A: 20회 실패 중 18회는 필요한 도구가 없었습니다.",
            "예시 기록으로 실제 서비스 성능이나 안전성을 보장할 수 없습니다.",
        ],
        "caveats": {"grader_validated": False, "exploratory": True},
    }}


def render_demo_pdf(selection: str, preference: str, daily_calls: int) -> bytes:
    return render_report_pdf(demo_report(selection, preference, daily_calls), demo=True)
