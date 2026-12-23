import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, FlaskConical } from "lucide-react";
import { Button } from "@/components/ui/button";
import { candidates, won, type CandidateId, type TrialDesign } from "../mocks/demo";

const PREFERENCES = [["cost", "비용", "정답률이 비슷하면 돈이 덜 드는 쪽"], ["speed", "속도", "정답률이 비슷하면 더 빨리 답하는 쪽"], ["none", "성능", "더 많이 맞히는 쪽"]] as const;

export function TrialSettings({ agentName, ids, preference, targets, design, locked = false, onPreference, onTargets, onDesign, onBack, onStart, onResult, onStartOver }: {
  agentName: string; ids: CandidateId[]; preference: string; targets: string[]; design: TrialDesign;
  /** 이 설정으로 이미 결과가 나왔으면 잠근다. 결과를 본 뒤 기준만 바꿔 다른 판정을 고르지 못하게 한다. */
  locked?: boolean;
  onPreference: (value: string) => void; onTargets: (value: string[]) => void; onDesign: (value: TrialDesign) => void; onBack: () => void; onStart: () => void;
  onResult?: () => void; onStartOver?: () => void;
}) {
  const [review, setReview] = useState(false);
  /** 하나만 고르는 기준이라 라디오처럼 화살표로 옮긴다. */
  function movePreference(event: React.KeyboardEvent<HTMLDivElement>) {
    const step = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : event.key === "ArrowLeft" || event.key === "ArrowUp" ? -1 : 0;
    if (!step) return;
    event.preventDefault();
    const index = (PREFERENCES.findIndex(([id]) => id === preference) + step + PREFERENCES.length) % PREFERENCES.length;
    onPreference(PREFERENCES[index][0]);
    event.currentTarget.querySelectorAll<HTMLButtonElement>("[role=radio]")[index]?.focus();
  }
  const [fitted, setFitted] = useState(""); // 예산에 맞춰 바꾼 뒤 알리는 말
  const heading = useRef<HTMLHeadingElement>(null);
  const tasksField = useRef<HTMLInputElement>(null);
  const first = useRef(true);
  // 확인 화면은 방문 기록을 하나 더 가진다. 브라우저 뒤로 가기는 설정으로 돌아온다.
  useEffect(() => {
    const back = () => setReview(false);
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    heading.current?.focus();
  }, [review]);
  function openReview() {
    window.history.pushState(null, "", `${window.location.pathname}${window.location.search}&review=1`);
    setReview(true);
  }
  function closeReview() { if (new URLSearchParams(window.location.search).has("review")) window.history.back(); else setReview(false); }

  const unitCost = ids.reduce((sum, id) => sum + candidates[id].perRun, 0);
  const estimate = unitCost * design.tasks * design.repeats;
  const tasksOk = Number.isInteger(design.tasks) && design.tasks >= 1 && design.tasks <= 200;
  const repeatsOk = Number.isInteger(design.repeats) && design.repeats >= 1 && design.repeats <= 5;
  const budgetOk = Number.isInteger(design.budget) && design.budget >= 1 && design.budget <= 1000000;
  const valid = tasksOk && repeatsOk && budgetOk;
  const overBudget = valid && estimate > design.budget;
  const affordable = Math.floor(design.budget / (unitCost * design.repeats));
  const needed = Math.ceil(estimate);
  const preferenceName = preference === "cost" ? "비용 · 정답률은 비슷하게, 돈은 덜 들게" : preference === "speed" ? "속도 · 정답률은 비슷하게, 답은 더 빨리" : "성능 · 더 많이 맞히기";
  const blocked = !valid ? "입력한 값을 먼저 고쳐 주세요." : overBudget ? `예상 비용(약 ${won(estimate)})이 예산보다 많아 시작할 수 없어요.` : "";

  if (review) return <section className="card review-card"><span className="pill b">시작 전 마지막 확인</span><h1 ref={heading} tabIndex={-1} className="mt-4">이 계획으로 예시 비교를 볼까요?</h1><p className="muted">GitHub 조회 도구만 바꾸고, 모델·지시문·다른 도구는 그대로 둬요.</p><dl className="friendly-facts"><dt>에이전트</dt><dd>{agentName}</dd><dt>함께 시험할 도구</dt><dd>{ids.map((id) => `${candidates[id].name} ${candidates[id].size}개`).join(" / ")}</dd><dt>가장 중요한 기준</dt><dd>{preferenceName}</dd><dt>비교 계획</dt><dd>{design.tasks}문제 × {design.repeats}번 × 도구 {ids.length}개 = {design.tasks * design.repeats * ids.length}회</dd><dt>예상 비용</dt><dd>약 {won(estimate)} · 예산 {won(design.budget)} 안</dd></dl><div className="howto"><b>지금은 이미 있는 예시 기록을 다시 보여 줘요. 돈은 나가지 않아요.</b><p>이 계획은 비교 기록에 남아요. 결과 화면의 숫자는 46문제를 2번씩 푼 이전 기록이라, 지금 고른 계획으로 새로 잰 숫자가 아니에요.</p></div><p className="note">시작하면 후보, 문제 수, 판정 기준이 잠겨요. 바꾸려면 새 비교로 시작해요. 이번 기록은 그대로 남아요.</p><div className="page-actions"><Button variant="outline" onClick={closeReview}><ArrowLeft size={16} /> 설정 다시 보기</Button><Button onClick={onStart}><FlaskConical size={16} /> 이 설정으로 예시 비교 시작</Button></div></section>;

  return <><h1 ref={heading} tabIndex={-1}>비교 조건을 정해 주세요</h1><p className="lead">무엇을 가장 중요하게 볼지, 문제를 몇 개 몇 번 풀지, 예산은 얼마인지 정해요.</p>{locked && <div className="banner settings-locked" role="status"><b>이 설정으로 이미 비교를 시작해서 잠가 뒀어요.</b><p>비교를 시작하면 후보, 문제 수, 판정 기준을 바꿀 수 없어요. 결과를 본 뒤에 기준을 바꾸면 같은 숫자로 원하는 판정을 고를 수 있게 되기 때문이에요. 다른 기준이나 후보로 보려면 새 비교로 시작해 주세요. 지금 기록은 그대로 남아요.</p><div className="row mt-2"><Button variant="outline" size="sm" onClick={onStartOver}>이 설정에서 새 비교 시작하기</Button></div></div>}<div className="form-layout"><section className="card"><fieldset className="settings-fields" disabled={locked}>
    <fieldset className="target-group" aria-describedby="targets-note"><legend>특히 잘해야 하는 일 <span className="muted">(골라도 되고 안 골라도 돼요)</span></legend>
    <div className="choices">{([["run", "실행·배포 기록 찾기"], ["people", "담당자·작성자 찾기"]] as const).map(([id, label]) => <label key={id} className={`tchip ${targets.includes(id) ? "on" : ""}`}><input type="checkbox" checked={targets.includes(id)} onChange={() => onTargets(targets.includes(id) ? targets.filter((t) => t !== id) : [...targets, id])} />{label}</label>)}</div>
    <p id="targets-note" className="small muted mt-2 mb-5">{targets.length ? "고른 일은 비교 기록에 함께 남아요." : "아무것도 고르지 않으면 모든 일을 같은 비중으로 봐요."} 예시 결과의 숫자는 바뀌지 않아요.</p></fieldset>
    <h2 id="preference-title">가장 중요한 기준</h2>
    <div className="preference" role="radiogroup" aria-labelledby="preference-title" aria-describedby="preference-rule" onKeyDown={movePreference}>{PREFERENCES.map(([id, title, copy]) => <button key={id} role="radio" aria-checked={preference === id} tabIndex={preference === id ? 0 : -1} className={`preset ${preference === id ? "on" : ""}`} onClick={() => onPreference(id)}><b>{title}</b><small>{copy}</small></button>)}</div>
    <p id="preference-rule" className="preference-rule">{preference === "cost" ? <><b>비용을 고르면</b> 정답률이 지금보다 최대 5%p까지 떨어져도, 1번 답할 때 드는 비용이 줄면 ‘조건부 채택’이에요.</> : preference === "speed" ? <><b>속도를 고르면</b> 정답률이 지금보다 최대 5%p까지 떨어져도, 답변 시간 차이가 흔들리는 범위(95% 신뢰구간) 전체가 빨라지는 쪽일 때만 ‘조건부 채택’이에요.</> : <><b>성능을 고르면</b> 다시 풀어 봐도 정답률이 확실히 오를 때만 ‘채택’이에요. 아니면 ‘판단 보류’예요.</>}</p>
    <div className="form-divider" /><h2>비교 규모와 예산</h2>
    <div className="grid g2 mt-5">
      <div className="field"><label htmlFor="trial-tasks">풀어 볼 문제 수</label><input ref={tasksField} id="trial-tasks" type="number" min={1} max={200} aria-invalid={!tasksOk || undefined} aria-describedby={`tasks-hint${tasksOk ? "" : " tasks-error"}`} value={Number.isFinite(design.tasks) ? design.tasks : ""} onChange={(e) => { setFitted(""); onDesign({ ...design, tasks: e.target.value === "" ? NaN : Number(e.target.value) }); }} /><small id="tasks-hint">1~200문제까지 정할 수 있어요.</small>{!tasksOk && <p id="tasks-error" className="err">문제 수는 1~200 사이의 정수로 입력해 주세요.</p>}</div>
      <div className="field"><label htmlFor="trial-repeats">문제마다 몇 번 풀까요?</label><select id="trial-repeats" aria-describedby="repeats-hint" value={design.repeats} onChange={(e) => { setFitted(""); onDesign({ ...design, repeats: Number(e.target.value) }); }}>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}번{n === 2 ? " · 예시 기록과 같아요" : ""}</option>)}</select><small id="repeats-hint">같은 문제를 여러 번 풀어, 매번 같은 답을 내는지 봐요. 예시 기록이 2번씩 풀어서 기본값을 2번으로 뒀어요. 많이 풀수록 더 믿을 만하지만 비용도 늘어요.</small></div>
    </div>
    <div className="field"><label htmlFor="trial-budget">이번 비교에 쓸 최대 금액 (원)</label><input id="trial-budget" type="number" inputMode="numeric" step={1} min={1} max={1000000} aria-invalid={!budgetOk || overBudget || undefined} aria-describedby={`budget-hint${budgetOk ? "" : " budget-error"}${overBudget ? " budget-over" : ""}`} value={Number.isFinite(design.budget) ? design.budget : ""} onChange={(e) => { setFitted(""); onDesign({ ...design, budget: e.target.value === "" ? NaN : Number(e.target.value) }); }} /><small id="budget-hint">함께 시험할 도구 모두를 합친 예산이에요. 지금은 예시 기록의 1회 비용으로 계산만 해 보고, 실제로 돈을 쓰지는 않아요.</small>{!budgetOk && <p id="budget-error" className="err">예산은 1~1,000,000원 사이의 정수로 입력해 주세요.</p>}</div>
    {overBudget && <div className="banner" id="budget-over" role="alert"><b>예상 비용이 예산보다 많아요.</b><p>이 계획에는 최소 {won(needed)}이 필요해요. 지금 예산은 {won(design.budget)}이에요. 예산을 늘리거나 문제 수를 줄여 주세요.</p><div className="row mt-2">{needed <= 1000000 && <Button variant="outline" size="sm" onClick={() => { onDesign({ ...design, budget: needed }); setFitted(`예산을 ${won(needed)}으로 늘렸어요.`); }}>예산을 {won(needed)}으로 늘리기</Button>}{affordable >= 1 && <Button variant="outline" size="sm" onClick={() => { const tasks = Math.min(200, affordable); onDesign({ ...design, tasks }); setFitted(`문제 수를 ${tasks}문제로 줄였어요.`); tasksField.current?.focus(); }}>예산에 맞춰 {Math.min(200, affordable)}문제로 줄이기</Button>}</div></div>}
    <p role="status" className="small muted">{fitted}</p>
    <details className="friendly-details"><summary>시험 문제와 판단 기준 알아보기</summary><p>예시 기록은 배포·이슈·PR 조회 등 11가지 종류의 문제 46개예요.</p><p>실제 서비스에서는 문제 종류를 50가지로 늘릴 예정이에요. 실제 문제 수와 비용은 그때 확인해요.</p><p>이 규모로 얼마나 작은 차이까지 가려낼 수 있는지, 시험에 얼마나 걸릴지는 아직 계산할 기록이 없어 알려 드리지 못해요.</p></details>
  </fieldset></section><aside className="card receipt"><h2>비교 계획 한눈에 보기</h2><p className="small muted">{agentName}</p><dl><dt>함께 시험할 도구</dt><dd>지금 도구 포함 {ids.length}개</dd><dt>에이전트가 답하는 횟수</dt><dd>{valid ? `${design.tasks * design.repeats * ids.length}회` : "입력을 확인해 주세요"}</dd><dt>예상 비용</dt><dd>{valid ? `약 ${won(estimate)}` : "입력하면 계산해요"}</dd><dt>실제로 나가는 돈</dt><dd>0원</dd></dl><div className="howto"><b>계획과 예시 결과는 따로예요.</b><p>예상 비용은 예시 기록에서 도구마다 1번 답할 때 든 평균 비용 × 문제 수 × 반복 횟수로 셌어요. 실제 견적은 아니에요. 문제 수나 예산을 바꿔도 예시 결과의 숫자는 그대로예요. 가장 중요한 기준에 따라 같은 숫자로도 판정이 달라질 수 있어서, 비교를 시작하면 이 설정은 잠겨요.</p></div></aside></div>
    {/* 주 버튼과 예상 비용을 화면 아래에 붙여, 긴 설정을 내려가거나 예산을 입력하는 동안에도 보이게 한다 */}
    <div className={`page-actions ${locked ? "" : "sticky-actions"}`}><Button variant="outline" onClick={onBack}>이전</Button>{!locked && <p className="estimate-line" aria-hidden="true">{valid ? <>예상 <b>약 {won(estimate)}</b><span> · 예산 {won(design.budget)}{overBudget ? " 초과" : ""}</span></> : "입력을 확인해 주세요"}</p>}{locked ? <Button onClick={onResult}>결과로 돌아가기 <ArrowRight size={16} /></Button> : <>{blocked && <span id="start-why" className="small muted">{blocked}</span>}<Button disabled={!!blocked} aria-describedby={blocked ? "start-why" : undefined} onClick={openReview}>비교 계획 확인하기 <ArrowRight size={16} /></Button></>}</div></>;
}
