"use client";

import Link from "next/link";
import { ArrowLeft, Download } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type ComparisonReport, type ComparisonSide, runReferenceComparison } from "@/features/slotagent/external-diagnostics";

function CandidateResult({ label, side }: { label: "A" | "B"; side: ComparisonSide }) {
  const status = side.status === "ok" ? "정상 응답" : side.status === "not_run" ? "미실행" : "호출 실패";
  return <article className="card min-w-0">
    <div className="row flex-wrap"><h3>후보 {label}</h3><span className="pill ml-auto">{status}</span></div>
    <dl className="friendly-facts mt-3">
      <dt>소요시간</dt><dd>{side.elapsed_ms === null ? "측정 안 됨" : `${side.elapsed_ms.toLocaleString("ko-KR")} ms`}</dd>
      <dt>HTTP 상태</dt><dd>{side.http_status ?? "—"}</dd>
      <dt>오류</dt><dd>{side.error_code ?? "없음"}</dd>
    </dl>
    <h4 className="mt-4">답변</h4>
    <p className="mt-1 whitespace-pre-wrap break-words">{side.status === "ok" ? (typeof side.output === "string" ? side.output : JSON.stringify(side.output, null, 2)) : "응답 없음"}</p>
  </article>;
}

function downloadReport(report: ComparisonReport) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "slotagent-api-reference-comparison.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function CompareApiPage() {
  const [ready, setReady] = useState(false);
  const [questions, setQuestions] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [report, setReport] = useState<ComparisonReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const inputs = questions.split(/\r?\n/).map(q => q.trim()).filter(Boolean);
  const valid = inputs.length >= 1 && inputs.length <= 5 && inputs.every(q => q.length <= 2000);
  useEffect(() => setReady(true), []);

  async function compare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || !confirmed || loading) return;
    setReport(null);
    setError("");
    setLoading(true);
    try { setReport(await runReferenceComparison(inputs)); }
    catch (err) { setError(err instanceof Error ? err.message : "비교 서버에 연결할 수 없어요."); }
    finally { setLoading(false); }
  }

  return <main className="mx-auto max-w-5xl px-5 py-8">
    <Button asChild variant="ghost" className="mb-5"><Link href="/api-diagnostics"><ArrowLeft size={16} aria-hidden="true" /> 기본 진단</Link></Button>
    <header className="screen-title">
      <h1>외부 API A/B 비교</h1>
      <p className="muted">서버에 등록된 두 API에 동일한 질문을 보내 답변, 소요시간, 오류를 비교해요.</p>
    </header>
    <section className="grid g2 mb-5" aria-label="비교 대상">
      <div className="card"><h2>후보 A</h2><p className="muted">서버 지정 API A</p></div>
      <div className="card"><h2>후보 B</h2><p className="muted">서버 지정 API B</p></div>
    </section>
    <p className="banner mb-5">참고용 비교, 정식 평가 아님. 서로 다른 모델·실행 환경일 수 있으며 정답률, 내부 Trace, 비용, 승자와 교체 판정은 제공하지 않아요.</p>
    <form className="card mb-5" onSubmit={compare} aria-busy={loading}>
      <div className="field">
        <label htmlFor="compare-questions">테스트 질문</label>
        <textarea id="compare-questions" rows={4} maxLength={10004} value={questions} disabled={!ready || loading}
          placeholder={"최근 배포 상태를 알려줘\n열려 있는 이슈를 조회해 줘"} onChange={e => setQuestions(e.target.value)} />
        <small>한 줄에 한 질문, 최대 5개 · 질문당 2,000자 이내 ({inputs.length}/5)</small>
      </div>
      <label className="flex items-start gap-2 mb-4">
        <input type="checkbox" checked={confirmed} disabled={!ready || loading} onChange={e => setConfirmed(e.target.checked)} />
        <span>조회 질문 또는 테스트용 API만 사용하겠습니다. 외부 에이전트의 실제 쓰기·수정 행동은 SlotAgent가 강제로 막을 수 없음을 확인합니다.</span>
      </label>
      <Button type="submit" disabled={!ready || !valid || !confirmed || loading}>{loading ? "비교 중…" : "A/B 비교 실행"}</Button>
      {loading && <p role="status" className="small muted mt-3">두 API의 응답을 기다리고 있어요.</p>}
      {error && <p role="alert" className="banner mt-3">{error}</p>}
    </form>
    {report && <section aria-labelledby="comparison-title">
      <div className="row flex-wrap mb-4"><h2 id="comparison-title">참고용 비교 리포트</h2>
        <Button type="button" variant="outline" className="ml-auto" onClick={() => downloadReport(report)}><Download size={16} aria-hidden="true" /> JSON 다운로드</Button>
      </div>
      <p className="muted mb-4">연결 환경: A {report.scope.A === "external_https" ? "외부 HTTPS" : "로컬 테스트"} · B {report.scope.B === "external_https" ? "외부 HTTPS" : "로컬 테스트"}</p>
      {report.results.map(row => <section key={row.trial_id} className="mb-5">
        <h3 className="mb-2 whitespace-pre-wrap break-words">{row.input}</h3>
        <div className="grid g2"><CandidateResult label="A" side={row.A} /><CandidateResult label="B" side={row.B} /></div>
      </section>)}
    </section>}
  </main>;
}
