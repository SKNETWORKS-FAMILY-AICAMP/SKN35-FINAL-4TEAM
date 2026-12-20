"use client";

import Link from "next/link";
import { ArrowLeft, Download } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { ExternalApiDiagnosticResult } from "@/features/slotagent/components/external-api-diagnostic-result";
import { type DiagnosticReport, runBasicDiagnostic } from "@/features/slotagent/external-diagnostics";

function downloadReport(report: DiagnosticReport) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "slotagent-api-diagnostic.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function ApiDiagnosticsPage() {
  const [questions, setQuestions] = useState("");
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<DiagnosticReport | null>(null);
  const [error, setError] = useState("");
  const inputs = questions.split(/\r?\n/).map((question) => question.trim()).filter(Boolean);
  const valid = inputs.length >= 1 && inputs.length <= 5 && inputs.every((question) => question.length <= 2000);

  async function diagnose(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || loading) return;
    setLoading(true);
    setError("");
    setReport(null);
    try {
      setReport(await runBasicDiagnostic(inputs));
    } catch (err) {
      setError(err instanceof Error ? err.message : "진단 서버에 연결할 수 없어요.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-5xl px-5 py-8">
      <Button asChild variant="ghost" className="mb-5">
        <Link href="/"><ArrowLeft size={16} aria-hidden="true" /> SlotAgent 홈</Link>
      </Button>
      <header className="screen-title">
        <h1>외부 API 기본 진단 결과</h1>
        <p className="muted">운영자가 서버에 지정한 에이전트에 질문을 보내고 실제 응답 상태와 시간을 확인해요.</p>
      </header>
      <Button asChild variant="outline" className="mb-5"><Link href="/api-diagnostics/compare">API A/B 비교</Link></Button>

      <form className="card mb-5" onSubmit={diagnose} aria-busy={loading}>
        <div className="field">
          <label htmlFor="diagnostic-questions">테스트 질문</label>
          <textarea id="diagnostic-questions" rows={4} maxLength={10004}
            aria-describedby="diagnostic-question-help" value={questions} disabled={loading}
            placeholder={"최근 배포 상태를 알려줘\n장애 알림을 확인해 줘"}
            onChange={(event) => setQuestions(event.target.value)} />
          <small id="diagnostic-question-help">
            한 줄에 한 질문, 최대 5개 · 질문당 2,000자 이내 ({inputs.length}/5)
          </small>
        </div>
        <Button type="submit" disabled={!valid || loading}>{loading ? "진단 중…" : "진단 실행"}</Button>
        {loading && <p role="status" className="small muted mt-3">응답을 기다리고 있어요.</p>}
        {error && <p role="alert" className="banner mt-3">{error}</p>}
      </form>

      {report && (
        <>
          <section aria-labelledby="diagnostic-summary" className="card mb-5">
            <div className="row flex-wrap">
              <h2 id="diagnostic-summary">기본 진단 리포트</h2>
              <Button type="button" variant="outline" className="ml-auto" onClick={() => downloadReport(report)}>
                <Download size={16} aria-hidden="true" /> JSON 다운로드
              </Button>
            </div>
            <p className="muted">응답만 본 진단이라 정답 여부와 실패 원인은 판단하지 않아요.</p>
            <dl className="friendly-facts mt-4">
              <dt>연결 환경</dt><dd>{report.scope === "external_https" ? "외부 HTTPS" : "로컬 테스트"}</dd>
              <dt>요청한 질문</dt><dd>{report.summary.requested}건</dd>
              <dt>실제 호출</dt><dd>{report.summary.attempted}건</dd>
              <dt>정상 응답</dt><dd>{report.summary.succeeded}건</dd>
              <dt>인증 실패</dt><dd>{report.summary.authentication_failed}건</dd>
              <dt>기타 오류</dt><dd>{report.summary.failed - report.summary.authentication_failed}건</dd>
              <dt>미실행</dt><dd>{report.summary.skipped}건</dd>
              <dt>진단 오류율 (인증 실패 제외)</dt>
              <dd>{report.summary.diagnostic_error_rate === null ? "측정 불가" : `${(report.summary.diagnostic_error_rate * 100).toFixed(1)}%`}</dd>
              <dt>정상 응답 평균 시간</dt>
              <dd>{report.summary.mean_success_elapsed_ms === null ? "측정 불가" : `${report.summary.mean_success_elapsed_ms.toLocaleString("ko-KR")} ms`}</dd>
              <dt>통제 수준 (서버 보고 기준)</dt><dd>{report.control_level}</dd>
            </dl>
            {report.summary.stopped_reason && report.summary.stopped_reason !== "authentication_failed" && (
              <p className="banner mt-4">연결 또는 보안 검사에 실패해 남은 질문의 호출을 중단했어요.</p>
            )}
            {report.summary.stopped_reason === "authentication_failed" && (
              <p className="banner mt-4">인증 실패로 남은 호출을 중단했어요. 인증 실패는 진단 오류율에서 제외해요.</p>
            )}
          </section>
          <div className="grid g2">
            {report.results.map((result) => (
              <ExternalApiDiagnosticResult key={result.trial_id} result={result} />
            ))}
          </div>
        </>
      )}
    </main>
  );
}
