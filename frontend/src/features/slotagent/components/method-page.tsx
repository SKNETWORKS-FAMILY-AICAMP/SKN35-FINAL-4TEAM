"use client";

import Link from "next/link";
import { usePageFade } from "../page-fade";
import { MARGIN, REGRESSION_LIMIT } from "../mocks/example-verdict";
import { useAccount } from "./account-link";
import { PublicHeader } from "./public-header";

// 평가 방법 안내 (초안). 판정 기준 숫자는 결과 화면과 같은 값(example-verdict.ts)을 쓴다.
// 평가팩 문항 수·채점 모델 이름처럼 버전마다 바뀌는 값은 일부러 적지 않았다. 공개 범위가 정해지면 채운다.
const steps = [
  { title: "하나만 바꿔요", body: "모델, 기본 지시, 다른 도구는 그대로 두고 비교할 도구 한 자리만 바꿔 끼워요. 쓰고 있는 에이전트 설정은 건드리지 않아요." },
  { title: "같은 문제를 풀게 해요", body: "지금 쓰는 도구와 후보 도구가 평가팩의 같은 문제를, 같은 연습용 데이터에서 풀어요." },
  { title: "여러 번 반복해요", body: "같은 문제도 다시 풀면 답이 달라질 수 있어요. 문제마다 여러 번 풀게 해서 점수가 얼마나 흔들리는지 봐요." },
  { title: "채점하고 판정해요", body: "답과 실행 기록을 채점한 뒤, 흔들림까지 따져 네 가지 판정 중 하나로 알려 드려요." },
];
const verdicts = [
  { name: "채택", tone: "adopt", rule: "점수가 흔들리는 범위 전체가 지금 도구보다 나아요." },
  { name: "조건부 채택", tone: "cond", rule: `가장 나쁜 경우에도 정답률이 ${MARGIN}%p 안쪽으로만 떨어지고, 고른 기준(비용·속도)이 좋아졌어요.` },
  { name: "판단 보류", tone: "hold", rule: "좋아졌는지 나빠졌는지 아직 가릴 수 없어요. 문제를 더 풀어 봐야 해요." },
  { name: "기각", tone: "reject", rule: "확실히 나빠졌거나, 하면 안 된다고 정한 행동을 했어요." },
];
const metrics = [
  ["정답률", "문제를 맞힌 비율과, 지금 도구보다 몇 번 더(덜) 맞혔는지"],
  ["새로 틀린 문제", `지금 도구는 맞히던 문제를 후보가 틀린 비율. ${REGRESSION_LIMIT}%를 넘으면 바꾸라고 하지 않아요`],
  ["비용", "1번 답할 때 드는 비용과, 하루 사용 횟수로 계산한 한 달 비용"],
  ["답하는 시간", "보통 걸리는 시간과 오래 걸린 답변(p90)"],
  ["틀린 이유", "도구가 없어 못 찾음, 틀린 답을 맞는 것처럼 말함 같은 실패 유형별 횟수"],
];

export function MethodPage() {
  usePageFade();
  const account = useAccount();
  return <>
    <PublicHeader account={account} here="method" />
    <main className="hm-method">
      <div className="hm-method-title">
        <h1>점수 하나로 정하지 않아요</h1>
        <p>SlotAgent는 도구 하나만 바꿔 같은 문제를 여러 번 풀게 하고, 점수가 흔들리는 범위까지 보고 판정해요. 어떻게 시험하고 무엇을 근거로 말하는지 그대로 공개해요.</p>
      </div>

      <section className="hm-method-sec" aria-labelledby="m-how">
        <h2 id="m-how">이렇게 시험해요</h2>
        <ol className="hm-method-steps">{steps.map((s) => <li key={s.title}><h3>{s.title}</h3><p>{s.body}</p></li>)}</ol>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-pack">
        <h2 id="m-pack">평가팩: 무엇으로 시험하나요</h2>
        <p className="hm-method-lead">평가팩은 업무 유형별 문제와 채점 기준을 묶은 시험지예요. 예를 들어 IT 운영 평가팩에는 “가장 최근 성공한 배포 찾기”, “작성자로 PR 찾기” 같은 문제가 들어 있어요.</p>
        <dl className="hm-method-facts">
          <dt>문제</dt><dd>실제 업무 요청처럼 쓴 질문과, 답을 어떤 형식으로 내야 하는지에 대한 규격</dd>
          <dt>정답 기준</dt><dd>맞는 답, 아깝게 틀린 답, 해서는 안 되는 행동을 문제마다 미리 정해 둬요</dd>
          <dt>연습용 데이터</dt><dd>실제 GitHub·Slack이 아니라 시험용으로 만든 데이터에서 풀어요. 실제 업무 계정에는 접속하지 않아요</dd>
          <dt>쓰기 동작</dt><dd>메시지 보내기·수정 같은 쓰기는 실제로 하지 않고 “하려고 했는지”만 기록해서 채점해요</dd>
        </dl>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-grade">
        <h2 id="m-grade">채점은 규칙이 먼저예요</h2>
        <div className="hm-method-grade">
          <div><h3>1. 규칙으로 확인</h3><p>답의 값과 형식, 금지한 행동을 했는지처럼 규칙으로 가릴 수 있는 건 규칙으로 먼저 채점해요. 같은 답에는 늘 같은 점수가 나와요. 규칙으로 모두 확인되는 문항은, 규칙을 통과하면 AI 채점 없이 성공으로 처리해요.</p></div>
          <div><h3>2. 남은 것만 AI 채점</h3><p>설명이 맞는지처럼 규칙만으로 가릴 수 없는 부분은 채점 모델이 정해진 기준표로 확인해요. 규칙에서 실패한 답도 어떤 실패인지 나누려고 채점 모델을 부르지만, 실패가 성공으로 바뀌지는 않아요.</p></div>
          <div><h3>3. 근거를 남겨요</h3><p>문제마다 어떤 기준으로 맞고 틀렸는지 기록해 두고, 결과 화면에서 틀린 이유로 보여 드려요.</p></div>
        </div>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-verdict">
        <h2 id="m-verdict">네 가지 판정</h2>
        <p className="hm-method-lead">평균 점수만 보면 운 좋게 잘 나온 결과에 속을 수 있어요. 그래서 점수가 흔들리는 범위를 계산하고, 그 범위가 어디에 놓이는지로 판정해요.</p>
        <ul className="hm-method-verdicts">{verdicts.map((v) => <li key={v.name}><b><i className={`hm-dot ${v.tone}`} aria-hidden="true" />{v.name}</b><p>{v.rule}</p></li>)}</ul>
        <p className="hm-method-note">추가로, 지금 도구가 맞히던 문제를 새로 틀린 비율이 {REGRESSION_LIMIT}%를 넘으면 점수가 올라도 바꾸라고 하지 않아요.</p>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-metrics">
        <h2 id="m-metrics">결과에서 함께 보여 드리는 것</h2>
        <dl className="hm-method-facts">{metrics.map(([k, v]) => <div key={k} className="contents"><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-limits">
        <h2 id="m-limits">알아 두세요</h2>
        <ul className="hm-method-limits">
          <li>연습용 데이터에서 본 결과예요. 실제 서비스에서 같은 성능을 보장하지 않아요.</li>
          <li>모델이나 기본 지시를 바꾸면 결과가 달라질 수 있어요. 비교한 조건에서만 의미가 있어요.</li>
          <li>판정은 결정을 돕는 근거예요. 바꿀지는 결과와 조심할 점을 보고 직접 정해 주세요.</li>
        </ul>
      </section>

      <section className="hm-method-end">
        <h2>직접 확인해 보세요</h2>
        <div className="hm-actions">{account.status === "out" ? <><Link className="hm-btn" href="/login">로그인하고 시작하기</Link><a className="hm-btn quiet" href="/?view=result&example=1">예시 결과 바로 보기</a></> : <><Link className="hm-btn" href="/?view=test">예시로 비교해 보기</Link><Link className="hm-btn quiet" href="/pricing">요금제 보기</Link></>}</div>
      </section>
    </main>
  </>;
}
