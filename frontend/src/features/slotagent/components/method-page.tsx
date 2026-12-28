"use client";

import Link from "next/link";
import { useRef } from "react";
import { ArrowUp } from "lucide-react";
import { usePageFade } from "../page-fade";
import { scrollToTop, useReveal, useScrolledFar } from "../scroll-motion";
import { MARGIN } from "../mocks/example-verdict";
import { useAccount } from "./account-link";
import { PublicHeader } from "./public-header";

// 평가 방법 안내. 처음 보는 사람이 핵심만 읽게 짧게 둔다. 판정 기준 숫자는 결과 화면과 같은 값(example-verdict.ts)을 쓴다.
// 판정 문장은 서버 판정(backend stats/analyze.py decide_with_codes)의 뜻을 줄인 것이다. 세부 조건이 바뀌면 같이 고친다.
const steps = [
  { title: "하나만 바꿉니다", body: "모델과 지시는 그대로 두고, 도구 한 자리만 바꿔 끼웁니다." },
  { title: "같은 문제를 풉니다", body: "지금 도구와 후보 도구가 같은 문제를 같은 연습용 데이터에서 풉니다." },
  { title: "여러 번 반복합니다", body: "같은 문제도 여러 번 풀게 해서 점수가 얼마나 흔들리는지 봅니다." },
  { title: "채점하고 판정합니다", body: "규칙으로 먼저 채점하고, 규칙으로 가릴 수 없는 부분만 AI가 채점합니다." },
];
const verdicts = [
  { name: "채택", tone: "adopt", rule: "지금 도구보다 더 잘한다는 게 확인되었습니다." },
  { name: "조건부 채택", tone: "cond", rule: `가장 나쁜 경우에도 정답률이 ${MARGIN}%p 넘게 떨어지지 않고, 고른 기준(비용이나 답변 시간)이 좋아졌습니다.` },
  { name: "판단 보류", tone: "hold", rule: "채택할 근거가 부족하거나 추가 확인이 필요한 조건이 있습니다." },
  { name: "기각", tone: "reject", rule: "허용 범위보다 나빠졌거나 금지 행동 등의 기각 기준을 충족했습니다." },
];
const promises = [
  ["실제 계정에 접속하지 않습니다", "시험용으로 만든 연습 데이터에서만 풉니다."],
  ["실제로 보내지 않습니다", "메시지 보내기 같은 동작은 무엇을 하려 했는지만 기록합니다."],
  ["결정은 직접 해 주십시오", "연습 데이터에서 본 결과라 실제 성능을 보장하지는 않습니다."],
];

export function MethodPage() {
  usePageFade();
  const account = useAccount();
  const main = useRef<HTMLElement>(null);
  useReveal(main, [".hm-method-sec > h2", ".hm-method-steps > li", ".hm-method-verdicts > li", ".hm-method-note", ".hm-method-promises > li", ".hm-method-end > *"]);
  const far = useScrolledFar();
  return <>
    <PublicHeader account={account} here="method" />
    <main ref={main} className="hm-method">
      <div className="hm-method-title">
        <h1 id="m-title" tabIndex={-1}>점수 하나로 정하지 않습니다</h1>
        <p>도구 하나만 바꿔 같은 문제를 여러 번 풀게 하고, 점수가 흔들리는 범위까지 따져서 판정합니다.</p>
      </div>

      <section className="hm-method-sec" aria-labelledby="m-how">
        <h2 id="m-how">이렇게 시험합니다</h2>
        <ol className="hm-method-steps">{steps.map((s) => <li key={s.title}><h3>{s.title}</h3><p>{s.body}</p></li>)}</ol>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-verdict">
        <h2 id="m-verdict">네 가지 판정</h2>
        <ul className="hm-method-verdicts">{verdicts.map((v) => <li key={v.name}><b><i className={`hm-dot ${v.tone}`} aria-hidden="true" />{v.name}</b><p>{v.rule}</p></li>)}</ul>
        <p className="hm-method-note">금지 행동은 채택을 막으며 실험별 기각 기준 이상이면 기각입니다. 최신 기본 기준은 3건입니다. 이전 실험에는 저장된 판정 기준을 적용합니다.</p>
      </section>

      <section className="hm-method-sec" aria-labelledby="m-safe">
        <h2 id="m-safe">안심하고 시험합니다</h2>
        <ul className="hm-method-promises">{promises.map(([title, body]) => <li key={title}><b>{title}</b><p>{body}</p></li>)}</ul>
      </section>

      <section className="hm-method-end">
        <h2>직접 확인해 보십시오</h2>
        <div className="hm-actions">{account.status === "out" ? <><Link className="hm-btn" href="/login">로그인하고 시작하기</Link><a className="hm-btn quiet" href="/?view=result&example=1">예시 결과 바로 보기</a></> : <><Link className="hm-btn" href="/?view=test">예시로 비교해 보기</Link><Link className="hm-btn quiet" href="/pricing">요금제 보기</Link></>}</div>
      </section>
    </main>
    <button type="button" className={`hm-top guest ${far ? "on" : ""}`} aria-label="맨 위로" aria-hidden={!far || undefined} tabIndex={far ? undefined : -1} onClick={() => scrollToTop("m-title")}><ArrowUp size={20} aria-hidden="true" /></button>
  </>;
}
