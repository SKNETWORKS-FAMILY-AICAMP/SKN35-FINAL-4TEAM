"use client";

import Link from "next/link";
import { isValidElement, useRef, useState, type ReactNode } from "react";
import { ArrowUp, ChevronDown, Search, X } from "lucide-react";
import { usePageFade } from "../page-fade";
import { scrollToTop, useReveal, useScrolledFar } from "../scroll-motion";
import { useAccount } from "./account-link";
import { PublicHeader } from "./public-header";

// 자주 묻는 질문. 답은 다른 화면에 이미 적힌 사실만 옮겼다(요금제, 평가 방법, 설정의 Plus 안내, 에이전트 보관 안내).
// 숫자(무료 횟수, 보관 기간)는 pricing-page.tsx 와 같게 둔다. 바뀌면 같이 고친다.
const groups: { title: string; items: [string, ReactNode][] }[] = [
  { title: "시작하기", items: [
    ["로그인 없이 써 볼 수 있습니까?", <>예시 결과는 로그인 없이 읽기 전용으로 볼 수 있습니다.<br />내 에이전트를 등록하고 비교하려면 로그인이 필요합니다.<br /><a href="/?view=result&example=1">예시 결과 보기</a></>],
    ["설정 파일은 어떻게 만듭니까?", <>다른 도구에서 쓰던 설정 파일은 형식이 달라 그대로 올릴 수 없습니다. 예시 파일(<a href="/examples/agent-spec.json" download>JSON</a>·<a href="/examples/agent-spec.yaml" download>YAML</a>)을 받아 이름, 모델, 지시, 도구를 내 에이전트에 맞게 채워 올리면 됩니다.</>],
    ["설정 파일로 등록하는 것과 Runner로 연결하는 것은 무엇이 다릅니까?", <>두 방식 모두 설정 파일에 적은 모델·기본 지시·도구로 에이전트를 만들어 시험합니다. 다른 점은 어떤 도구를 부르느냐입니다.<br /><b>설정 파일</b>: SlotAgent 서버가 연습 도구(MCP 연습 서버)와 연습 데이터로 시험합니다. 직접 만든 도구는 실행하지 않아 비교할 수 없습니다.<br /><b>Runner</b>: 내 PC나 CI에서 내 실제 도구 서버와 API 키로 시험합니다. 직접 만든 도구·사내 도구까지 비교할 수 있습니다(Plus). 다만 다른 에이전트와 ‘에이전트 전체’를 겨루는 비교는 할 수 없습니다.<br />두 방식 모두 파일에 적지 않은 내 코드의 로직은 실행하지 않습니다.</>],
    ["JSON과 YAML 중 무엇으로 적어야 합니까?", "둘 다 됩니다. 담는 내용은 같고 적는 모양만 다릅니다. 에이전트 등록 화면의 ‘형식 안내 보기’에서 예시를 두 형식으로 보고, 내 설정을 붙여 넣어 서로 바꾸고 형식이 맞는지 확인할 수 있습니다. 바꾸는 일은 브라우저 안에서만 합니다."],
    ["왜 개인정보 동의가 필요합니까?", "에이전트 비교는 요금제와 상관없이 개인정보 수집·이용에 동의한 계정에서만 쓸 수 있습니다. 가입할 때 한 번만 물어봅니다."],
  ] },
  { title: "시험과 결과", items: [
    ["지금 쓰는 에이전트 설정이 바뀝니까?", "아니요. 실제 설정은 바꾸지 않고, 따로 마련한 곳에서 도구 한 자리만 바꿔 시험합니다."],
    ["실제 GitHub나 Slack 계정에 접속합니까?", "아니요. 시험용으로 만든 연습 데이터에서 풉니다. 메시지 보내기·수정 같은 쓰기 동작도 실제로 보내지 않고, 무엇을 하려고 했는지만 기록해 채점합니다."],
    ["판정은 어떻게 나옵니까?", <>정답률이 흔들리는 범위까지 따져 채택, 조건부 채택, 판단 보류, 기각 중 하나로 알려 드립니다.<br />금지 행동이 있으면 채택할 수 없고, 실험에 등록된 기각 기준 이상이면 기각입니다. 최신 기본 기각 기준은 3건이며 이전 실험에는 저장된 기준을 적용합니다.<br /><Link href="/method">평가 방법 자세히 보기</Link></>],
    ["결과를 그대로 믿어도 됩니까?", "연습용 데이터에서 본 결과라 실제 서비스에서 같은 성능을 보장하지 않습니다. 판정은 결정을 돕는 근거이고, 바꿀지는 결과와 조심할 점을 보고 직접 정해 주십시오."],
  ] },
  { title: "요금제와 계정", items: [
    ["무료로 몇 번 비교할 수 있습니까?", <>Free 요금제는 로그인 서비스마다 1회, 최대 3회 비교할 수 있습니다.<br />에이전트는 3개까지 등록하고, 실제 비교 결과는 7일 보관합니다.<br /><Link href="/pricing">요금제 보기</Link></>],
    ["Plus는 자동으로 다시 결제됩니까?", "아니요. 자동으로 다시 결제되지 않아서 해지할 필요가 없습니다. 이용 기간이 끝나면 Free로 돌아갑니다."],
    ["비교 결과는 언제까지 조회할 수 있습니까?", "Free는 최초 최종 분석 완료일부터 7일, Plus는 구독이 활성화된 동안 기간 제한 없이 결과와 리포트를 조회할 수 있습니다."],
    ["등록한 에이전트를 지울 수 있습니까?", "네. 내 에이전트 화면이나 설정의 ‘내 계정 보기’에서 삭제할 수 있습니다. 삭제하면 되돌릴 수 없고, Free 요금제의 에이전트 개수에서도 빠집니다. 지난 비교 결과는 조회 기한까지 볼 수 있습니다. 진행 중인 비교가 있으면 끝난 뒤에 삭제할 수 있습니다."],
  ] },
];

/** 검색용으로 답 안의 글자만 뽑는다(링크 같은 요소 안의 글자 포함). */
function plain(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(plain).join("");
  if (isValidElement<{ children?: ReactNode }>(node)) return plain(node.props.children);
  return "";
}
const squash = (text: string) => text.toLowerCase().replace(/\s+/g, ""); // 띄어쓰기가 달라도 찾는다

/** 글로만 된 답은 문장마다 줄을 바꾼다(마침표 뒤). 링크가 섞인 답은 위에서 <br /> 로 직접 나눴다. */
function byLine(answer: ReactNode): ReactNode {
  if (typeof answer !== "string") return answer;
  return answer.split(/(?<=\.)\s+/).map((line, i) => <span key={i}>{i > 0 && <br />}{line}</span>);
}

export function FaqPage() {
  usePageFade();
  const account = useAccount();
  const main = useRef<HTMLElement>(null);
  const [tab, setTab] = useState<string | null>(null); // null 이면 전체
  const [open, setOpen] = useState<string | null>(null); // 아코디언: 한 번에 질문 하나만 펼친다
  const [query, setQuery] = useState("");
  const words = query.trim().split(/\s+/).filter(Boolean).map(squash); // 여러 낱말이면 모두 들어간 질문만
  const shown = groups.filter((g) => tab === null || g.title === tab).flatMap((g) => g.items)
    .filter(([q, a]) => { const hay = squash(q + plain(a)); return words.every((w) => hay.includes(w)); });
  useReveal(main, [".hm-faq-tabs", ".hm-faq", ".hm-method-end > *"]); // 목록은 통째로 떠오른다. 태그를 바꿔 새로 그린 질문이 숨은 채 남지 않게
  const far = useScrolledFar();
  return <>
    <PublicHeader account={account} here="faq" />
    <main ref={main} className="hm-method">
      <div className="hm-method-title">
        <h1 id="f-title" tabIndex={-1}>자주 묻는 질문</h1>
        <p>처음 쓸 때 많이 궁금해하는 것들을 모았습니다.<br />질문을 누르면 답이 펼쳐집니다.</p>
      </div>
      {/* 큰 분류 제목 대신 위쪽 태그로 고른다. 고른 분류의 질문만 보인다 */}
      <section className="hm-method-sec hm-faq-sec" aria-label="질문 목록">
        <div className="hm-faq-search" role="search">
          <Search size={18} aria-hidden="true" />
          <input type="search" value={query} onChange={(e) => { setQuery(e.target.value); setOpen(null); }} placeholder="궁금한 내용을 검색해 보십시오 (예: 삭제, 로그인, 결제)" aria-label="질문 검색" />
          {query && <button type="button" aria-label="검색어 지우기" onClick={() => { setQuery(""); setOpen(null); }}><X size={16} aria-hidden="true" /></button>}
        </div>
        <div className="hm-faq-tabs" role="group" aria-label="질문 분류">
          {[null, ...groups.map((g) => g.title)].map((t) => <button key={t ?? "all"} type="button" aria-pressed={tab === t} onClick={() => { setTab(t); setOpen(null); }}>{t ?? "전체"}</button>)}
        </div>
        <p className="sr-only" role="status">{query.trim() ? `질문 ${shown.length}개를 찾았습니다.` : ""}</p>
        {!shown.length && <div className="hm-faq-empty"><p><b>‘{query.trim()}’</b>에 맞는 질문이 없습니다.</p><p>다른 낱말로 찾아보거나, <Link href="/contact">문의 · 오류 제보</Link>로 알려 주십시오.</p></div>}
        <div className="hm-faq">{shown.map(([q, a], i) => {
          const on = open === q, id = `faq-a-${i}`;
          return <div key={q} className={`hm-faq-item ${on ? "on" : ""}`}>
            <h3><button type="button" aria-expanded={on} aria-controls={id} onClick={() => setOpen(on ? null : q)}>{q}<ChevronDown size={20} aria-hidden="true" /></button></h3>
            <div id={id} role="region" aria-label={q} className="hm-faq-panel" inert={!on}><div><div className="hm-faq-answer">{byLine(a)}</div></div></div>
          </div>;
        })}</div>
      </section>
      <section className="hm-method-end">
        <h2>찾는 답이 없습니까?</h2>
        <p className="hm-faq-more">오른쪽 아래 SlotBot에게 물어보거나, 문의·오류 제보로 알려 주십시오.</p>
        <div className="hm-actions"><Link className="hm-btn" href="/contact">문의 · 오류 제보</Link><Link className="hm-btn quiet" href="/method">평가 방법 보기</Link></div>
      </section>
    </main>
    <button type="button" className={`hm-top guest ${far ? "on" : ""}`} aria-label="맨 위로" aria-hidden={!far || undefined} tabIndex={far ? undefined : -1} onClick={() => scrollToTop("f-title")}><ArrowUp size={20} aria-hidden="true" /></button>
  </>;
}
