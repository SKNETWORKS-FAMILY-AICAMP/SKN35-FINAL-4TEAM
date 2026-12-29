"use client";

import { useId, useRef, type ReactNode } from "react";
import { X } from "lucide-react";

// 바닥글의 정책 문서 3개(개인정보처리방침·이용약관·데이터 처리 안내). 누르면 팝업(dialog)으로 연다.
// 지금 글은 서비스 모양을 보이려고 쓴 초안이다. 법률 검토를 거치지 않았으니 공개 전에 반드시 다시 쓴다.
// 사실관계는 다른 화면과 맞췄다: 가입 동의 항목(login-panel.tsx), 결과 보관 기간(pricing-page.tsx), 결제(payment.ts, 토스페이먼츠).
const UPDATED = "2026년 12월 24일";

type Policy = { id: string; title: string; body: ReactNode };

const policies: Policy[] = [
  { id: "privacy", title: "개인정보처리방침", body: <>
    <p>SlotAgent(이하 ‘서비스’)는 이용자의 개인정보를 소중히 다루며, 서비스에 꼭 필요한 정보만 받아 아래와 같이 처리합니다.</p>
    <h3>1. 수집하는 항목</h3>
    <ul>
      <li><b>회원가입·로그인:</b> 로그인 서비스 이름(Google, NAVER, GitHub), 그 서비스의 사용자 번호, 이름, 이메일(로그인 서비스가 알려 주는 경우)</li>
      <li><b>서비스 이용:</b> 등록한 에이전트 설정 파일, 비교 설정과 비교 결과, 이용 기록</li>
      <li><b>결제(Plus):</b> 주문 번호, 결제 금액, 결제 일시. 카드 번호 등 결제 수단 정보는 결제대행사(토스페이먼츠) 결제창에서만 입력되며 서비스는 받지 않습니다.</li>
    </ul>
    <h3>2. 이용 목적</h3>
    <ul><li>회원 식별과 로그인 유지</li><li>이용자별 에이전트·비교 기록 관리</li><li>요금제 이용 기간 관리와 결제 확인</li><li>문의 응답과 오류 개선</li></ul>
    <h3>3. 보유·이용 기간</h3>
    <ul>
      <li>회원 정보는 회원 탈퇴 시까지 보관하고, 탈퇴하면 지체 없이 파기합니다.</li>
      <li>실제 비교 결과와 리포트는 Free 요금제에서 최초 최종 분석 완료일부터 7일, Plus 구독이 활성화된 동안 기간 제한 없이 조회할 수 있습니다.</li>
      <li>법령이 보관을 요구하는 결제 기록은 그 기간 동안 따로 보관합니다.</li>
    </ul>
    <h3>4. 처리 위탁과 제3자 제공</h3>
    <p>결제 처리를 토스페이먼츠에, 비교 시험 중 AI 모델 호출을 외부 AI 모델 제공자에 맡깁니다. 그 밖에 이용자의 동의 없이 개인정보를 제3자에게 제공하지 않습니다.</p>
    <h3>5. 이용자의 권리</h3>
    <p>이용자는 언제든 자기 정보를 열람·정정·삭제하거나 처리 정지를 요청할 수 있고, 회원 탈퇴로 동의를 철회할 수 있습니다. 설정 화면 또는 문의·오류 제보로 요청해 주십시오.</p>
    <h3>6. 개인정보 보호 책임</h3>
    <p>SK네트웍스 Family AI 캠프 35기 4팀이 개인정보 보호 업무를 맡습니다. 문의는 바닥글의 ‘문의 · 오류 제보’로 받습니다.</p>
  </> },
  { id: "terms", title: "이용약관", body: <>
    <h3>제1조 (목적)</h3>
    <p>이 약관은 SlotAgent(이하 ‘서비스’)가 제공하는 에이전트 도구 비교 서비스의 이용 조건과 절차, 이용자와 서비스의 권리·의무를 정합니다.</p>
    <h3>제2조 (서비스 내용)</h3>
    <p>서비스는 이용자가 등록한 에이전트의 도구 구성을 바꿔 같은 문제로 시험하고, 결과와 판정을 보여 줍니다. 시험은 연습용 데이터에서 진행하며 이용자의 실제 계정이나 업무 시스템에 접속하지 않습니다.</p>
    <h3>제3조 (회원가입)</h3>
    <p>이용자는 Google, NAVER, GitHub 계정으로 로그인하고 개인정보 수집·이용에 동의하면 회원이 됩니다. 동의하지 않으면 회원가입과 비교 기능을 이용할 수 없습니다.</p>
    <h3>제4조 (요금제)</h3>
    <ul>
      <li>Free 요금제는 정해진 횟수와 개수 안에서 무료로 이용할 수 있습니다.</li>
      <li>Plus 요금제는 결제한 날부터 30일 동안 이용할 수 있으며 자동으로 다시 결제되지 않습니다. 기간이 끝나면 Free 요금제로 돌아갑니다.</li>
      <li>환불은 관련 법령과 서비스가 따로 안내하는 기준에 따릅니다.</li>
    </ul>
    <h3>제5조 (이용자의 의무)</h3>
    <ul>
      <li>다른 사람의 정보나 권한 없는 자료를 설정 파일에 넣지 않습니다.</li>
      <li>API 키, 비밀번호 같은 비밀 정보를 설정 파일이나 문의 글에 적지 않습니다.</li>
      <li>서비스를 방해하거나 정해진 방법 밖으로 이용하지 않습니다.</li>
    </ul>
    <h3>제6조 (결과의 성격)</h3>
    <p>비교 결과와 판정은 연습용 데이터에서 얻은 참고 자료입니다. 실제 서비스에서 같은 성능을 보장하지 않으며, 도구를 바꿀지는 이용자가 직접 판단합니다.</p>
    <h3>제7조 (서비스 변경과 중단)</h3>
    <p>서비스는 운영상 필요한 경우 내용을 바꾸거나 잠시 중단할 수 있으며, 중요한 변경은 미리 알립니다.</p>
  </> },
  { id: "data", title: "데이터 처리 안내", body: <>
    <p>등록한 에이전트와 비교 결과가 어디에서 어떻게 쓰이는지 알려 드립니다.</p>
    <h3>설정 파일</h3>
    <p>올린 설정 파일에서 이름, 모델, 지시, 도구 목록만 읽어 비교에 씁니다. 실제 에이전트의 설정은 바꾸지 않습니다.</p>
    <h3>시험 환경</h3>
    <ul>
      <li>시험은 따로 마련한 환경에서, 시험용으로 만든 연습 데이터로만 진행합니다.</li>
      <li>실제 GitHub·Slack 같은 업무 계정에는 접속하지 않습니다.</li>
      <li>메시지 보내기·수정 같은 쓰기 동작은 실제로 실행하지 않고, 무엇을 하려 했는지만 기록해 채점합니다.</li>
    </ul>
    <h3>AI 모델 호출</h3>
    <p>시험 중 에이전트의 답을 만들고 채점하는 데 외부 AI 모델을 호출합니다. 이때 시험 문제, 에이전트의 지시, 도구 설명이 모델 제공자에게 전달됩니다. 개인정보나 회사 기밀은 설정 파일에 넣지 말아 주십시오.</p>
    <h3>보관과 삭제</h3>
    <ul>
      <li>구독 만료 시 Free 조회 기준이 적용됩니다. 이 조회 제한은 데이터 삭제를 의미하지 않습니다.</li>
      <li>삭제한 에이전트는 목록에서 사라지고 새 비교에 쓰이지 않습니다. 지난 비교 결과는 조회 기한까지 남습니다.</li>
      <li>회원 탈퇴 시 계정과 연결된 데이터를 지웁니다.</li>
    </ul>
  </> },
];

export const policyTitles = policies.map((p) => p.title);

/** 바닥글 정책 링크. 누르면 해당 문서를 팝업으로 연다. 닫으면 누른 버튼으로 초점이 돌아온다(dialog 기본 동작). */
export function PolicyLinks() {
  return <>{policies.map((p) => <li key={p.id}><PolicyDialog policy={p} /></li>)}</>;
}

/** 문서 하나만 여는 링크. 결제 페이지의 이용약관처럼 바닥글 밖에서 쓴다. */
export function PolicyLink({ id }: { id: "privacy" | "terms" | "data" }) {
  const policy = policies.find((p) => p.id === id);
  return policy ? <PolicyDialog policy={policy} /> : null;
}

function PolicyDialog({ policy }: { policy: Policy }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  return <>
    <button type="button" className="hm-policy-link" onClick={() => dialog.current?.showModal()}>{policy.title}</button>
    <dialog ref={dialog} className="hm-policy" aria-labelledby={id} onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
      <header>
        <div><h2 id={id}>{policy.title}</h2><p>초안 · {UPDATED} 작성 · 법률 검토 전</p></div>
        <button type="button" className="hm-policy-close" aria-label="닫기" autoFocus onClick={() => dialog.current?.close()}><X size={20} aria-hidden="true" /></button>
      </header>
      <div className="hm-policy-body">{policy.body}</div>
      <footer><button type="button" className="hm-btn" onClick={() => dialog.current?.close()}>확인</button></footer>
    </dialog>
  </>;
}
