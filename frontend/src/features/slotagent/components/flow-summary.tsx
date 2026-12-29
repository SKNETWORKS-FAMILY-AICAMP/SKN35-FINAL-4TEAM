import { candidates, won, type CandidateId, type TrialDesign } from "../mocks/demo";

const PREFERENCE_SHORT: Record<string, string> = { cost: "비용 · 돈이 덜 드는 쪽", speed: "속도 · 더 빨리 답하는 쪽", none: "정답률 · 더 많이 맞히는 쪽" };

/** 새 비교 1~3단계 오른쪽에 붙는 "이번 비교" 카드. 단계마다 고른 값이 채워지고, 비용과 "실제로 나가는 돈 0원"은 여기서만 말한다. */
export function FlowSummary({ step, agentName, ids, preference, design }: {
  step: 0 | 1 | 2; agentName?: string; ids?: CandidateId[]; preference?: string; design?: TrialDesign;
}) {
  const valid = !!design && Number.isInteger(design.tasks) && design.tasks >= 1 && design.tasks <= 200 && Number.isInteger(design.budget) && design.budget >= 1 && design.budget <= 1000000;
  const unitCost = (ids ?? []).reduce((sum, id) => sum + candidates[id].perRun, 0);
  const estimate = design ? unitCost * design.tasks * design.repeats : 0;
  const over = valid && !!design && estimate > design.budget;
  const later = (n: number) => <dd className="is-empty">{n}단계에서 정합니다</dd>;
  return <aside className="card flow-summary" aria-labelledby="flow-summary-title">
    <h2 id="flow-summary-title">이번 비교</h2>
    <dl>
      <div><dt>에이전트</dt>{agentName ? <dd>{agentName}</dd> : <dd className="is-empty">아직 안 골랐습니다</dd>}</div>
      <div><dt>함께 시험할 도구</dt>{step >= 1 && ids ? <dd>{ids.length > 1 ? ids.map((id) => `${candidates[id].name} ${candidates[id].size}개`).join(" · ") : "후보를 골라 주십시오"}</dd> : later(2)}</div>
      <div><dt>가장 중요한 것</dt>{step >= 2 && preference ? <dd>{PREFERENCE_SHORT[preference] ?? preference}</dd> : later(3)}</div>
      <div><dt>규모</dt>{step >= 2 && design && ids ? <dd>{valid ? `${design.tasks}문제 × ${design.repeats}번 × 도구 ${ids.length}개 = ${design.tasks * design.repeats * ids.length}번` : "입력을 확인해 주십시오"}</dd> : later(3)}</div>
    </dl>
    {step >= 2 && design && <div className={`flow-cost${over ? " over" : ""}`}>
      <span>예상 비용</span>
      <b>{valid ? `약 ${won(estimate)}` : "입력하면 계산합니다"}</b>
      {valid && <span className="flow-meter" aria-hidden="true"><i style={{ width: `${Math.min(100, (estimate / design.budget) * 100)}%` }} /></span>}
      {valid && <small>예산 {won(design.budget)} {over ? "초과" : "안"}</small>}
    </div>}
    <p className="flow-zero">예시 기록이라 실제로 나가는 돈은 0원입니다.</p>
    {step >= 2 && <p className="flow-note">예상 비용은 예시 기록에서 도구마다 1번 답할 때 든 평균 비용 × 문제 수 × 반복 횟수입니다. 실제 견적이 아니고, 바꿔도 예시 결과의 숫자는 그대로입니다.</p>}
  </aside>;
}
