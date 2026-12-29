"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";
import { ArrowRight, Check, Copy, ExternalLink, Eye, Github } from "lucide-react";
import { usePageFade } from "../page-fade";
import { useAccount } from "./account-link";
import { PublicHeader } from "./public-header";
import { ScrollTopButton } from "./scroll-top";

// 문의·오류 제보. 받는 서버가 따로 없어서, 적은 내용을 팀 GitHub 저장소(공개)의 새 이슈 화면에 채워 열어 준다.
// 이 화면은 아무것도 저장하거나 보내지 않는다. 보내기는 GitHub 화면에서 사용자가 직접 한다(GitHub 계정 필요).
const REPO = "https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN35-FINAL-4TEAM";
const places = ["홈", "로그인·회원가입", "에이전트 등록", "새 비교", "비교 결과", "내 에이전트", "비교 기록", "설정", "요금제", "기타"];
type Kind = "question" | "bug";

export function ContactPage() {
  usePageFade();
  const account = useAccount();
  const id = useId();
  const [kind, setKind] = useState<Kind>("bug");
  const [title, setTitle] = useState("");
  const [place, setPlace] = useState(places[0]);
  const [detail, setDetail] = useState("");
  const [steps, setSteps] = useState("");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  const label = kind === "bug" ? "오류 제보" : "문의";
  const body = [
    `## ${label}`, "", `- 화면: ${place}`, "", "### 내용", detail.trim() || "(비어 있음)",
    ...(kind === "bug" ? ["", "### 어떻게 하다가 생겼습니까", steps.trim() || "(비어 있음)"] : []),
    "", "---", "SlotAgent 문의·오류 제보 화면에서 작성했습니다.",
  ].join("\n");
  const issueTitle = `[${label}] ${title.trim()}`;

  function check() {
    if (!title.trim()) { setError("제목을 적어 주십시오."); document.getElementById(`${id}-title`)?.focus(); return false; }
    if (!detail.trim()) { setError("내용을 적어 주십시오."); document.getElementById(`${id}-detail`)?.focus(); return false; }
    setError(""); return true;
  }
  function send(e: FormEvent) {
    e.preventDefault();
    if (!check()) return;
    window.open(`${REPO}/issues/new?${new URLSearchParams({ title: issueTitle, body })}`, "_blank", "noopener,noreferrer");
  }
  async function copy() {
    if (!check()) return;
    try { await navigator.clipboard.writeText(`${issueTitle}\n\n${body}`); setCopied(true); setTimeout(() => setCopied(false), 2400); }
    catch { setError("복사하지 못했습니다. 내용을 직접 선택해 복사해 주십시오."); }
  }

  return <>
    <PublicHeader account={account} here="contact" />
    <main className="hm-method hm-contact-page">
      <div className="hm-method-title">
        <h1>문의 · 오류 제보</h1>
        <p>궁금한 점이나 이상하게 동작하는 부분을 알려 주십시오.</p>
      </div>

      <div className="hm-contact-layout">
        <aside className="hm-contact-side" aria-label="보내기 전에">
          <section aria-labelledby="c-know">
            <h2 id="c-know">보내기 전에 알아 두십시오</h2>
            <ul className="hm-contact-facts">
              <li><span className="hm-contact-ic" aria-hidden="true"><Github size={16} /></span><span><b>GitHub 계정이 필요합니다</b>적은 내용으로 팀 GitHub 저장소의 새 이슈 화면을 열어 드립니다. 보내기는 GitHub에서 직접 누릅니다.</span></li>
              <li><span className="hm-contact-ic" aria-hidden="true"><Eye size={16} /></span><span><b>누구나 볼 수 있습니다</b>이메일 · 비밀번호 · API 키 · 회사 내부 정보는 적지 말아 주십시오.</span></li>
            </ul>
          </section>
          <section aria-labelledby="c-first">
            <h2 id="c-first">답이 이미 있을 수도 있습니다</h2>
            <ul className="hm-contact-links">
              <li><Link href="/faq">자주 묻는 질문 <ArrowRight size={16} aria-hidden="true" /></Link></li>
              <li><Link href="/method">평가 방법 <ArrowRight size={16} aria-hidden="true" /></Link></li>
            </ul>
          </section>
        </aside>

        <form className="hm-contact" onSubmit={send} noValidate aria-label="문의 · 오류 제보 쓰기">
          <fieldset className="hm-contact-kind">
            <legend className="sr-only">무엇을 알려 주십니까?</legend>
            <label><input type="radio" name="kind" checked={kind === "bug"} onChange={() => setKind("bug")} />오류 제보</label>
            <label><input type="radio" name="kind" checked={kind === "question"} onChange={() => setKind("question")} />문의</label>
          </fieldset>
          <div className="hm-contact-row">
            <div className="hm-contact-field"><label htmlFor={`${id}-title`}>제목</label>
              <input id={`${id}-title`} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80} placeholder={kind === "bug" ? "예: 결과 화면에서 표가 비어 있습니다" : "예: 설정 파일에 도구를 몇 개까지 넣을 수 있습니까?"} aria-invalid={error === "제목을 적어 주십시오." || undefined} /></div>
            <div className="hm-contact-field"><label htmlFor={`${id}-place`}>어느 화면입니까?</label>
              <select id={`${id}-place`} value={place} onChange={(e) => setPlace(e.target.value)}>{places.map((p) => <option key={p}>{p}</option>)}</select></div>
          </div>
          <div className="hm-contact-field"><label htmlFor={`${id}-detail`}>내용</label>
            <textarea id={`${id}-detail`} rows={5} value={detail} onChange={(e) => setDetail(e.target.value)} placeholder={kind === "bug" ? "무엇을 기대했고, 실제로는 어떻게 됐는지 적어 주십시오." : "궁금한 점을 적어 주십시오."} aria-invalid={error === "내용을 적어 주십시오." || undefined} /></div>
          {kind === "bug" && <details className="hm-contact-more" open={Boolean(steps) || undefined}>
            <summary>어떻게 하다가 생겼는지 적기 (선택)</summary>
            <label htmlFor={`${id}-steps`} className="sr-only">어떻게 하다가 생겼습니까?</label>
            <textarea id={`${id}-steps`} rows={4} value={steps} onChange={(e) => setSteps(e.target.value)} placeholder={"1. 새 비교에서 예시 에이전트를 골랐습니다\n2. 시험을 시작했습니다\n3. …"} />
          </details>}
          {error && <p className="hm-contact-err" role="alert">{error}</p>}
          <div className="hm-actions">
            <button type="submit" className="hm-btn">GitHub에서 이어서 보내기 <ExternalLink size={16} aria-hidden="true" /><span className="sr-only"> (새 창)</span></button>
            <button type="button" className="hm-contact-copy" onClick={copy}>{copied ? <><Check size={16} aria-hidden="true" /> 복사했습니다</> : <><Copy size={16} aria-hidden="true" /> 내용만 복사</>}</button>
          </div>
          <p className="sr-only" role="status">{copied ? "내용을 복사했습니다." : ""}</p>
        </form>
      </div>
    </main>
    <ScrollTopButton guest />
  </>;
}
