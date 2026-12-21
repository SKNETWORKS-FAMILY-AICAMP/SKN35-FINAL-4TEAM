"use client";

import { useState } from "react";
import { Moon, Sun } from "lucide-react";
import { AccountButton, showsMenu, type AccountState } from "./account-link";
import { candidates, won, type CandidateId } from "@/features/slotagent/mocks/demo";
import { detailMetrics, taskTypes } from "@/features/slotagent/mocks/result-detail";
import { exampleLimits, exampleRange, signed } from "@/features/slotagent/mocks/example-verdict";
import { HeroLever } from "./hero-lever";
import { RangeFigure } from "./range-figure";

type Destination = "test" | "agents" | "history" | "account";
type Props = {
  account: AccountState;
  theme: "light" | "dark";
  dailyCalls: number;
  onTheme: () => void;
  onNavigate: (view: Destination) => void;
  onStart: () => void;
  onRegister: () => void;
  onPreview: () => void;
};

const order: CandidateId[] = ["B", "C", "A"];
const links: [Destination, string][] = [["test", "새 비교"], ["agents", "내 에이전트"], ["history", "비교 기록"], ["account", "설정"]];
const sourceNote = "채점 검증 전 예시 · 연습용 GitHub 데이터 · 46문제를 2번씩";

const screens = [
  { id: "pick", tab: "후보 고르기", text: "에이전트에서 바꿔 볼 자리를 정하고, 지금 도구와 겨룰 후보를 골라요.", alt: "GitHub 조회 자리에 넣을 도구 후보를 고르는 화면" },
  { id: "plan", tab: "시험 정하기", text: "문제 수와 반복 횟수, 쓸 금액을 정해요. 예산을 넘으면 시작되지 않아요.", alt: "문제 수와 반복 횟수, 예산을 정하는 화면" },
  { id: "result", tab: "결과 보기", text: "정답률, 비용, 시간과 조심할 점을 보고 바꿀지 정해요.", alt: "판정과 정답률, 비용, 시간을 보여 주는 결과 화면" },
];

// 판정 구간은 규칙을 설명하려고 그린 값이며 측정 결과가 아닙니다. 축은 -15 ~ +15%p.
const verdicts = [
  { name: "채택", from: 2, to: 11, rule: "흔들리는 범위가 전부 0보다 위예요." },
  { name: "조건부 채택", from: -3, to: 8, rule: "나빠져도 5%p 안쪽이고, 미리 정한 비용이나 속도가 좋아졌어요. 새로 틀린 문제도 한도 안이에요." },
  { name: "판단 보류", from: -9, to: 9, rule: "아직 어느 쪽이라고 말할 수 없어요. 문제가 얼마나 더 필요한지 알려드려요." },
  { name: "기각", from: -14, to: -6, rule: "확실히 나빠졌어요. 금지한 행동이 한 번이라도 나오면 기각해요." },
];
const evidence = {
  C: { range: exampleRange(["C", "A"]), title: "왜 조건부 채택인가요?", reason: "더 잘한다고 확신하기엔 일러요. 범위가 0을 걸치거든요. 그래도 나빠질 폭이 5%p 안쪽이고, 1회 비용은 0.69원 줄었어요. 새로 틀린 문제도 하나뿐이라 조건부 채택이에요." },
  A: { range: exampleRange(["A"]), title: "왜 판단 보류인가요?", reason: "1회 비용은 1.46원 줄었어요. 하지만 정답률이 5%p 넘게 나빠질 수도 있어요. 바꿔도 된다고 말하기엔 근거가 부족해서 판단을 보류해요." },
};
const heroReason: Record<CandidateId, string> = {
  B: "다른 도구를 이 값과 비교해요.",
  C: "확신하긴 이르지만, 비용이 줄었어요.",
  A: "비용은 줄었지만, 더 많이 틀릴 수 있어요.",
};
const onAxis = (value: number) => `${((value + 15) / 30) * 100}%`;

function Marks({ correct, total }: { correct: number; total: number }) {
  return <span className="hm-marks" aria-hidden="true">{Array.from({ length: total }, (_, i) => <i key={i} className={i < correct ? "" : "miss"} />)}</span>;
}

export function HomePage({ account, theme, dailyCalls, onTheme, onNavigate, onStart, onRegister, onPreview }: Props) {
  const [inserted, setInserted] = useState<CandidateId>("C");
  const [calls, setCalls] = useState(Math.min(dailyCalls, 1000));
  const [screen, setScreen] = useState(0);
  const [spinning, setSpinning] = useState(false);
  const tool = candidates[inserted];
  const [rival, setRival] = useState<"A" | "C">("C"); // 아래 비교표의 후보. 기준 도구를 끼우면 그대로 둔다
  const [showSame, setShowSame] = useState(false);
  const insert = (id: CandidateId) => { setInserted(id); if (id !== "B") setRival(id); };
  const differing = taskTypes.filter((type) => type.B !== type[rival]);
  const matching = taskTypes.filter((type) => type.B === type[rival]);
  const gap = candidates[rival].correct - candidates.B.correct;
  const why = evidence[rival];
  const base = candidates.B;
  const readings = [
    { name: "정답", value: `${tool.correct}`, unit: `/${tool.total}`, change: `${signed(tool.correct - base.correct)}번` },
    { name: "1회 비용", value: tool.perRun.toFixed(2), unit: "원", change: `${signed(tool.perRun - base.perRun, 2)}원` },
    { name: "답변 시간", value: tool.seconds.toFixed(1), unit: "초", change: `${signed(tool.seconds - base.seconds, 1)}초` },
  ];

  return <div className="hm" id="v-home">
    <div className="hm-open">
      <header className="hm-bar">
        <span className="hm-brand"><span className="slot-logo" />SlotAgent</span>
        {showsMenu(account) && <nav aria-label="주 메뉴">{links.filter(([id]) => id !== "account" || account.status === "in").map(([id, label]) => <button key={id} type="button" onClick={() => onNavigate(id)}>{label}</button>)}</nav>}
        <div className="hm-tools"><AccountButton account={account} /><button type="button" className="theme-button" aria-label={theme === "light" ? "어두운 테마로 변경" : "밝은 테마로 변경"} onClick={onTheme}>{theme === "light" ? <Moon size={21} /> : <Sun size={21} />}</button></div>
      </header>

      <section className="hm-hero" aria-labelledby="hm-title">
        <p className="hm-hint" id="hm-hint">레버를 당기거나 도구 묶음을 눌러 바꿔 보세요</p>
        <div className="hm-stage">
          <HeroLever ring={order} inserted={inserted} onInsert={insert} onSpinning={setSpinning} />
          <div className={`hm-screen ${spinning ? "spinning" : ""}`}>
            <dl className="hm-read" aria-live="polite">
              <div className="hm-verdict"><dt>판정 · {tool.name}</dt><dd>{tool.label}<small>{heroReason[inserted]}</small></dd></div>
              {readings.map((r) => <div key={r.name}><dt>{r.name}</dt><dd>{r.value}<span>{r.unit}</span></dd>{inserted !== "B" && <dd className="hm-change"><span className="sr-only">지금 쓰는 도구보다 </span>{r.change}</dd>}</div>)}
            </dl>
          </div>
        </div>
        <p className="hm-source">{sourceNote}</p>
        <div className="hm-lead">
          <h1 id="hm-title" tabIndex={-1}>끼워 보고 결정하세요</h1>
          <div>
            <p>LLM 에이전트의 한 자리만 바꾸고 같은 문제로 시험해요. 바꿔도 될지 알려드려요.</p>
            <div className="hm-actions">{showsMenu(account) && <button type="button" className="hm-btn" onClick={onStart}>첫 비교 시작하기</button>}<button type="button" className="hm-btn quiet" onClick={onPreview}>결과 예시 먼저 보기</button></div>
          </div>
        </div>
      </section>
    </div>

    <section className="hm-sec" aria-labelledby="hm-record">
      <div className="hm-head">
        <h2 id="hm-record">{candidates[rival].name === "필요한 것만" ? "필요한 도구만 남기니" : "직접 만든 도구로 바꾸니"}<br />{Math.abs(gap)}번 {gap > 0 ? "더" : "덜"} 맞혔어요</h2>
        <div className="hm-switch" role="group" aria-label="비교할 도구">{(["C", "A"] as const).map((id) => <button key={id} type="button" aria-pressed={rival === id} onClick={() => setRival(id)}>{candidates[id].name}</button>)}</div>
      </div>
      <div className="hm-why">
        <div><h3>{why.title}</h3><p>{why.reason}</p></div>
        <RangeFigure range={why.range} />
      </div>
      <div className="hm-record" role="table" aria-label="문제 유형별로 맞힌 횟수">
        <div className="hm-row hm-row-head" role="row"><span role="columnheader">문제 유형</span><span role="columnheader">{candidates.B.name} <b>{candidates.B.correct}</b>/92</span><span role="columnheader">{candidates[rival].name} <b>{candidates[rival].correct}</b>/92</span></div>
        {[...differing, ...(showSame ? matching : [])].map((type) => <div className="hm-row" role="row" key={type.name}>
          <span role="rowheader">{type.name}</span>
          {(["B", rival] as const).map((id) => <span key={id} role="cell" className="hm-cellgroup"><small>{candidates[id].name}</small><Marks correct={type[id]} total={type.total} /><em>{type[id]}/{type.total}</em></span>)}
        </div>)}
      </div>
      <button type="button" className="hm-more" aria-expanded={showSame} onClick={() => setShowSame(!showSame)}>{showSame ? "차이 난 유형만 보기" : `똑같이 맞힌 유형 ${matching.length}개도 보기`}</button>
      <p className="hm-foot">한 칸이 문제를 한 번 푼 결과예요. 빈 칸은 틀렸다는 뜻이에요. 첫 화면의 답변 시간은 예시 기록의 중앙값이에요. {sourceNote}</p>
    </section>

    <section className="hm-cost" aria-labelledby="hm-cost">
      <div className="hm-sec">
        <h2 id="hm-cost">많이 쓸수록 차이가 커져요</h2>
        <div className="hm-range"><div><label htmlFor="hm-calls">하루 사용 횟수</label><output htmlFor="hm-calls">{calls.toLocaleString("ko-KR")}회</output></div><input id="hm-calls" type="range" min={50} max={1000} step={50} value={calls} aria-valuetext={`하루 ${calls.toLocaleString("ko-KR")}회`} onChange={(e) => setCalls(Number(e.target.value))} /></div>
        <div className="hm-bars">{order.map((id) => <div key={id}><span>{candidates[id].name}</span><strong>{won(candidates[id].perRun * calls * 30)}</strong><small>{candidates[id].correct}/{candidates[id].total} 맞힘 · {candidates[id].label}{id !== "B" && ` · 지금보다 한 달 ${won((base.perRun - candidates[id].perRun) * calls * 30)} 덜 들어요`}</small><i style={{ width: `${candidates[id].perRun / candidates.B.perRun * 100 * calls / 1000}%` }} /></div>)}</div>
        <p className="hm-foot">한 달 30일 기준이에요. 예시 기록의 1회 비용으로 계산했고, 단가와 환율은 가정값이에요.</p>
      </div>
    </section>

    <section className="hm-sec hm-fail" aria-labelledby="hm-fail">
      <div><h2 id="hm-fail">틀린 이유까지<br />봐야 해요</h2><p>직접 만든 도구는 20번 틀렸어요. 그중 18번은 답을 찾을 도구가 아예 없었어요. 점수만 보면 놓치기 쉬운 차이예요.</p></div>
      <div className="hm-reasons">{order.map((id) => <div key={id}><h3>{candidates[id].name}<span>{candidates[id].total - candidates[id].correct}번 틀림</span></h3><ul>{detailMetrics[id].failures.map(([reason, count]) => <li key={reason}><span>{reason}</span><i style={{ width: `${count / 18 * 100}%` }} /><b>{count}</b></li>)}</ul></div>)}</div>
    </section>

    <section className="hm-rule" aria-labelledby="hm-rule">
      <div className="hm-sec">
        <h2 id="hm-rule">점수가 올랐다고<br />바로 바꾸라고 하지 않아요</h2>
        <p className="hm-intro">다시 시험하면 점수는 조금씩 달라져요. 그 흔들리는 범위까지 계산해 넷 중 하나로 답해요.</p>
        <div className="hm-verdicts">{verdicts.map((v) => <div key={v.name}><h3>{v.name}</h3><div className="hm-axis" aria-hidden="true"><i className="five" /><i className="zero" /><b style={{ left: onAxis(v.from), right: `calc(100% - ${onAxis(v.to)})` }} /></div><p>{v.rule}</p></div>)}</div>
        <p className="hm-foot">실선은 지금 도구와 같은 점수, 점선은 5%p 낮은 점수예요. 막대는 95% 신뢰구간을 설명하려고 그린 예예요.</p>
      </div>
    </section>

    <section className="hm-sec" aria-labelledby="hm-flow">
      <h2 id="hm-flow">고르고, 시험하고, 정해요</h2>
      <div className="hm-flow">
        <div role="group" aria-label="화면 살펴보기">{screens.map((s, i) => <button key={s.id} type="button" aria-pressed={screen === i} onClick={() => setScreen(i)}><strong>{s.tab}</strong><span>{s.text}</span></button>)}</div>
        <picture key={`${screen}-${theme}`}>
          <source media="(max-width: 860px)" srcSet={`/demo/screens/${screens[screen].id}-mobile-${theme}.png`} width={780} height={1320} />
          <img src={`/demo/screens/${screens[screen].id}-${theme}.png`} width={1280} height={860} alt={screens[screen].alt} loading="lazy" />
        </picture>
      </div>
    </section>

    <section className="hm-sec hm-connect" aria-labelledby="hm-connect">
      <h2 id="hm-connect">에이전트는 세 가지 방법으로 연결해요</h2>
      <dl>
        <div><dt>설정 파일</dt><dd>모델, 지시문, 도구 목록을 JSON이나 YAML로 올려요. <a href="/examples/agent-spec.json" download>JSON 예시 받기</a> <a href="/examples/agent-spec.yaml" download>YAML 예시 받기</a></dd></div>
        <div><dt>Runner</dt><dd>우리 팀 환경에서 직접 실행하는 방식이에요. 구성 명세를 등록하고 연결 코드를 받아 Runner를 연결해요.</dd></div>
        <div><dt>API 주소</dt><dd>지금 상태를 진단하는 방식이에요. 안쪽 도구를 바꿀 수 없어서 교체 비교는 할 수 없어요.</dd></div>
      </dl>
    </section>

    <section className="hm-sec hm-limits" aria-labelledby="hm-limits">
      <h2 id="hm-limits">이 예시를 볼 때 알아 두세요</h2>
      <ul>
        {exampleLimits.map(([title, text]) => <li key={title}><strong>{title}</strong> {text}</li>)}
        <li><strong>원래 설정은 그대로예요.</strong> 여기서 비교해도 쓰고 있는 에이전트는 바뀌지 않아요.</li>
      </ul>
    </section>

    <section className="hm-end" aria-labelledby="hm-end">
      <h2 id="hm-end">바꾸기 전에,<br />먼저 시험해 봐요</h2>
      <div className="hm-actions"><button type="button" className="hm-btn" onClick={onRegister}>내 에이전트 등록하기</button><button type="button" className="hm-btn quiet" onClick={() => onNavigate("test")}>예시로 비교해 보기</button></div>
    </section>
    <footer className="hm-footer"><span>SlotAgent</span><span>SK네트웍스 Family AI 캠프 35기 4팀</span></footer>
  </div>;
}
