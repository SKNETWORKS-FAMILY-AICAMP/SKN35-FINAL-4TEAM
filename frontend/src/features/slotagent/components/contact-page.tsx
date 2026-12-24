"use client";

import Link from "next/link";
import { useId, useState, type FormEvent } from "react";
import { Check, Copy, ExternalLink } from "lucide-react";
import { usePageFade } from "../page-fade";
import { useAccount } from "./account-link";
import { PublicHeader } from "./public-header";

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
    ...(kind === "bug" ? ["", "### 어떻게 하다가 생겼나요", steps.trim() || "(비어 있음)"] : []),
    "", "---", "SlotAgent 문의·오류 제보 화면에서 작성했어요.",
  ].join("\n");
  const issueTitle = `[${label}] ${title.trim()}`;

  function check() {
    if (!title.trim()) { setError("제목을 적어 주세요."); document.getElementById(`${id}-title`)?.focus(); return false; }
    if (!detail.trim()) { setError("내용을 적어 주세요."); document.getElementById(`${id}-detail`)?.focus(); return false; }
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
    catch { setError("복사하지 못했어요. 내용을 직접 선택해 복사해 주세요."); }
  }

  return <>
    <PublicHeader account={account} here="contact" />
    <main className="hm-method">
      <div className="hm-method-title">
        <h1>문의 · 오류 제보</h1>
        <p>궁금한 점이나 이상하게 동작하는 부분을 알려 주세요. 적은 내용은 팀 GitHub 저장소의 새 이슈로 옮겨 드려요.</p>
      </div>

      <section className="hm-method-sec" aria-labelledby="c-first">
        <h2 id="c-first">먼저 확인해 보세요</h2>
        <p className="hm-method-lead">자주 받는 질문과 이용 순서는 따로 정리해 두었어요. 찾는 답이 있을 수 있어요.</p>
        <div className="hm-chips"><Link href="/faq">자주 묻는 질문</Link><Link href="/method">평가 방법</Link></div>
      </section>

      <section className="hm-method-sec" aria-labelledby="c-form">
        <h2 id="c-form">알려 주세요</h2>
        <form className="hm-contact" onSubmit={send} noValidate>
          <fieldset>
            <legend>무엇을 알려 주시나요?</legend>
            <div className="hm-contact-kind">
              <label><input type="radio" name="kind" checked={kind === "bug"} onChange={() => setKind("bug")} /><span><b>오류 제보</b><small>화면이 멈추거나 결과가 이상해요</small></span></label>
              <label><input type="radio" name="kind" checked={kind === "question"} onChange={() => setKind("question")} /><span><b>문의</b><small>쓰는 방법이나 요금제가 궁금해요</small></span></label>
            </div>
          </fieldset>
          <label htmlFor={`${id}-title`}>제목</label>
          <input id={`${id}-title`} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80} placeholder={kind === "bug" ? "예: 결과 화면에서 표가 비어 있어요" : "예: 설정 파일에 도구를 몇 개까지 넣을 수 있나요?"} aria-invalid={error === "제목을 적어 주세요." || undefined} />
          <label htmlFor={`${id}-place`}>어느 화면인가요?</label>
          <select id={`${id}-place`} value={place} onChange={(e) => setPlace(e.target.value)}>{places.map((p) => <option key={p}>{p}</option>)}</select>
          <label htmlFor={`${id}-detail`}>내용</label>
          <textarea id={`${id}-detail`} rows={5} value={detail} onChange={(e) => setDetail(e.target.value)} placeholder={kind === "bug" ? "무엇을 기대했고, 실제로는 어떻게 됐는지 적어 주세요." : "궁금한 점을 적어 주세요."} aria-invalid={error === "내용을 적어 주세요." || undefined} />
          {kind === "bug" && <>
            <label htmlFor={`${id}-steps`}>어떻게 하다가 생겼나요? <small>(선택)</small></label>
            <textarea id={`${id}-steps`} rows={4} value={steps} onChange={(e) => setSteps(e.target.value)} placeholder={"1. 새 비교에서 예시 에이전트를 골랐어요\n2. 시험을 시작했어요\n3. …"} />
          </>}
          <p className="hm-contact-warn" role="note">GitHub 이슈는 누구나 볼 수 있어요. 이메일, 비밀번호, API 키, 회사 내부 정보는 적지 말아 주세요.</p>
          {error && <p className="hm-contact-err" role="alert">{error}</p>}
          <div className="hm-actions">
            <button type="submit" className="hm-btn">GitHub 이슈로 보내기 <ExternalLink size={16} aria-hidden="true" /><span className="sr-only"> (새 창)</span></button>
            <button type="button" className="hm-btn quiet" onClick={copy}>{copied ? <><Check size={16} aria-hidden="true" /> 복사했어요</> : <><Copy size={16} aria-hidden="true" /> 내용 복사하기</>}</button>
          </div>
          <p className="hm-contact-note">GitHub 새 이슈 화면이 열려요. 내용을 확인하고 GitHub에서 ‘Submit new issue’를 눌러야 보내져요. GitHub 계정이 필요해요.</p>
          <p className="sr-only" role="status">{copied ? "내용을 복사했어요." : ""}</p>
        </form>
      </section>
    </main>
  </>;
}
