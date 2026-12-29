import { useState } from "react";
import { Button } from "@/components/ui/button";
import { candidates, percent, type CandidateId, type DemoComparison } from "../mocks/demo";
import { detailMetrics, taskTypes } from "../mocks/result-detail";
import { exampleLimits, explainVerdict, rangeText, REGRESSION_LIMIT, signed } from "../mocks/example-verdict";

/** 예시 결과의 한계를 한곳에서 말한다. 판정 바로 아래에 두고, 나머지 화면에서는 되풀이하지 않는다. */
export function ExampleLimits({ comparison }: { comparison: DemoComparison }) {
  const changed = comparison.design && (comparison.design.tasks !== 46 || comparison.design.repeats !== 2);
  return <section className="result-limits" aria-label="결과 해석 시 유의사항"><h2>결과 해석 시 유의사항</h2>
    <p><span className="pill a">예시 데이터</span> <b>46문제를 2번씩 푼 이전 기록입니다.</b> 고른 에이전트로 새로 시험한 결과가 아닙니다. 모델은 GPT-4.1 mini 한 가지이고, 채점이 맞는지 다시 확인하기 전입니다. 월 비용은 하루 {comparison.dailyCalls.toLocaleString("ko-KR")}번 쓴다고 가정했습니다.</p>
    {changed && <p>저장한 비교 계획은 {comparison.design!.tasks}문제 × {comparison.design!.repeats}번입니다. 실제 숫자는 시험 기능을 연결한 뒤 볼 수 있습니다.</p>}
    <ul>{exampleLimits.map(([title, text]) => <li key={title}><strong>{title}</strong> {text}</li>)}<li><strong>실제로 연결하거나 돈이 나가지 않습니다.</strong> 내 에이전트 설정도 바꾸지 않습니다.</li></ul>
  </section>;
}

export function ResultDetails({ comparison }: { comparison: DemoComparison }) {
  const [traceOpen, setTraceOpen] = useState(false);
  const ids: CandidateId[] = ["B", ...comparison.candidates];
  return <div className="result-details">
    <section className="card"><h2>숫자를 조금 더 자세히 보시겠습니까?</h2><p className="small muted">예시 기록의 숫자입니다. 기록이 없는 항목은 짐작하지 않고 ‘측정 전’으로 적었습니다.</p><div className="tw"><table className="metrics-table"><caption className="sr-only">후보별 상세 비교</caption><thead><tr><th scope="col">무엇을 보시겠습니까?</th>{ids.map((id) => <th scope="col" key={id}>{candidates[id].name}</th>)}</tr></thead><tbody>
      <tr><th scope="row">정답률</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{percent(id)} ({candidates[id].correct}/92회)</td>)}</tr>
      <tr><th scope="row">맞힌 답 1개당 비용</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{(candidates[id].perRun * 92 / candidates[id].correct).toFixed(2)}원</td>)}</tr>
      <tr><th scope="row">오래 걸린 답변 시간 <small>p90</small></th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{detailMetrics[id].p90}초</td>)}</tr>
      <tr><th scope="row">2번 모두 맞힌 문제</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{detailMetrics[id].passAll}/46문제</td>)}</tr>
      <tr><th scope="row">전에 맞히던 문제를 새로 틀림</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{id === "B" ? "비교 기준" : `${detailMetrics[id].regressions}/37문제 (${(detailMetrics[id].regressions / 37 * 100).toFixed(1)}% · 한도 ${REGRESSION_LIMIT}% ${detailMetrics[id].regressions / 37 * 100 <= REGRESSION_LIMIT ? "안" : "넘음"})`}</td>)}</tr>
      <tr><th scope="row">필요한 도구가 없어 못 푸는 비율</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{(detailMetrics[id].outOfScope / 92 * 100).toFixed(1)}%</td>)}</tr>
      <tr><th scope="row">멈추지 않고 끝까지 답한 비율</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>측정 전</td>)}</tr>
    </tbody></table></div><p className="note">p90은 10번 중 9번이 이 시간 안에 답했다는 뜻입니다. ‘새로 틀림’은 지금 도구가 2번 모두 맞힌 37문제 가운데, 새 도구가 한 번이라도 틀린 문제입니다.</p><p className="note">필요한 도구가 없어 못 푼 문제도 정답률에서는 틀린 것으로 셌습니다. 두 도구 모두 풀 수 있는 문제만 따로 본 정답률은 문제별 기록을 받은 뒤에 계산할 수 있습니다.</p></section>

    <section className="card"><h2>어떤 종류의 문제에서 차이가 났습니까?</h2><p className="small muted">문제 종류마다 맞힌 횟수입니다. 괄호는 지금 쓰는 도구보다 몇 번 더(+) 또는 덜(−) 맞혔는지입니다.</p><div className="tw"><table className="metrics-table"><caption className="sr-only">문제 종류별 맞힌 횟수</caption><thead><tr><th scope="col">문제 종류</th>{ids.map((id) => <th scope="col" key={id}>{candidates[id].name}</th>)}</tr></thead><tbody>{taskTypes.map((task) => <tr key={task.name}><th scope="row">{task.name}</th>{ids.map((id) => <td key={id} data-label={candidates[id].name}>{task[id]}/{task.total}회 {id !== "B" && <small className={task[id] > task.B ? "metric-positive" : task[id] < task.B ? "metric-negative" : "muted"}>({task[id] === task.B ? "같음" : `${task[id] > task.B ? "+" : "−"}${Math.abs(task[id] - task.B)}`})</small>}</td>)}</tr>)}</tbody></table></div><p className="note">문제 하나하나의 기록은 아직 없습니다. 그래서 이 표만으로 어떤 문제에서 결과가 뒤집혔는지는 말할 수 없습니다.</p></section>

    <section className="card"><h2>처음 어디에서 막혔습니까?</h2><p className="small muted">틀린 답마다 처음 잘못된 곳을 하나씩 셌습니다.</p><div className="grid g3 mt-4">{ids.map((id) => <article className="breakdown-card" key={id}><h3>{candidates[id].name}</h3>{detailMetrics[id].failures.map(([name, count]) => <div className="breakdown-row" key={name}><span>{name}</span><b>{count}회</b></div>)}</article>)}</div></section>

    <p className="note">도구별 시간·비용(모델이 답을 만든 시간, GitHub 도구를 부른 시간, 기다린 시간)은 예시 기록에 없습니다. 실제 비교에서 나눠 보여 드립니다.</p>

    <section className="card"><h2>무슨 일이 있었는지 순서대로 보기</h2><p className="small muted">이해를 돕기 위해 만든 실패 예시입니다. 위 숫자를 만든 실제 기록은 아닙니다.</p><Button variant="outline" className="mt-4" aria-expanded={traceOpen} onClick={() => setTraceOpen(!traceOpen)}>{traceOpen ? "기록 닫기" : "실패 설명 예시 열기"}</Button>{traceOpen && <div className="trace-preview"><h3>이슈 #142를 고친 PR이 처음 포함된 배포 버전은?</h3><ol><li><b>1. 배포 목록을 확인합니다</b><p>list_releases → v1.8.3에 PR #214가 들어간 것을 확인했습니다.</p></li><li><b>2. 이슈와 PR의 관계를 확인하지 않았습니다</b><p>PR #214가 이슈 #142를 고친 것인지는 도구 결과에서 확인하지 못했습니다.</p></li><li><b>3. 관계를 확인하지 않고 답했습니다</b><p>답한 버전이 맞더라도, 이슈와 PR이 이어진다는 근거를 확인하지 않았으면 맞힌 것으로 치지 않습니다.</p></li></ol></div>}</section>
  </div>;
}

export function SummaryEvidence({ comparison }: { comparison: DemoComparison }) {
  const { gap, range, checks } = explainVerdict(comparison);
  return <><h3>판정 근거와 비교 조건</h3><dl className="friendly-facts"><dt>예시 정답률 차이</dt><dd>{signed(gap / 92 * 100, 1)}%p</dd><dt>차이가 흔들리는 범위</dt><dd>{rangeText(range)}</dd>{checks.map((check) => <div className="contents" key={check.question}><dt>{check.question}</dt><dd>{"unknown" in check && check.unknown ? "확인 못 함" : check.pass ? "네" : "아니요"} · {check.value}</dd></div>)}<dt>시험 문제</dt><dd>IT 운영 예시 · 11가지 종류, 46문제, 2번씩</dd><dt>시험한 모델</dt><dd>GPT-4.1 mini · 문제 묶음의 버전은 기록에 없습니다</dd></dl><p className="note">이 에이전트로 새로 시험한 결과가 아닙니다. 범위는 예시 기록에 있던 값을 그대로 옮겼습니다.</p>{comparison.design && <p className="note">저장한 계획: {comparison.design.tasks}문제 × {comparison.design.repeats}번 · 최대 {comparison.design.budget.toLocaleString("ko-KR")}원</p>}</>;
}
