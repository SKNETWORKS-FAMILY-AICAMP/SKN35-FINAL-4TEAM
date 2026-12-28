"use client";

import Link from "next/link";
import { ArrowLeft, ArrowLeftRight, ArrowRight, Download } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  DiagnosticQuestionRow, failureLabel, formatElapsed,
} from "@/features/slotagent/components/external-api-diagnostic-result";
import { type DiagnosticReport, runBasicDiagnostic } from "@/features/slotagent/external-diagnostics";
import { useGoBack } from "@/features/slotagent/use-go-back";
import { ScrollTopButton } from "@/features/slotagent/components/scroll-top";

function downloadReport(report: DiagnosticReport) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "slotagent-api-diagnostic.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function headline({ requested, succeeded }: DiagnosticReport["summary"]) {
  if (succeeded === requested) return `${requested}건 모두 정상으로 답했습니다`;
  if (succeeded === 0) return "정상으로 답한 질문이 없습니다";
  return `${requested}건 중 ${succeeded}건 정상으로 답했습니다`;
}

function subline(report: DiagnosticReport) {
  const { summary, results } = report;
  const parts: string[] = [];
  if (summary.mean_success_elapsed_ms !== null) parts.push(`정상 응답 평균 ${formatElapsed(summary.mean_success_elapsed_ms)}`);
  const failures = new Map<string, number>();
  for (const row of results) if (row.status !== "ok") failures.set(failureLabel(row), (failures.get(failureLabel(row)) ?? 0) + 1);
  for (const [label, count] of failures) parts.push(`${label} ${count}건`);
  if (summary.skipped) parts.push(`보내지 않은 질문 ${summary.skipped}건`);
  return parts.join(" · ");
}

const versionText: Record<DiagnosticReport["version_consistency"], string> = {
  consistent: "매번 같음",
  changed: "중간에 바뀜",
  insufficient: "확인 못 함",
};

export default function ApiDiagnosticsPage() {
  const goBack = useGoBack();
  const [questions, setQuestions] = useState("");
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState<DiagnosticReport | null>(null);
  const [sent, setSent] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [levelHelp, setLevelHelp] = useState(false);
  const inputs = questions.split(/\r?\n/).map((question) => question.trim()).filter(Boolean);
  const valid = inputs.length >= 1 && inputs.length <= 5 && inputs.every((question) => question.length <= 2000);

  async function diagnose(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!valid || loading) return;
    setLoading(true);
    setError("");
    setReport(null);
    setSent(inputs);
    try {
      setReport(await runBasicDiagnostic(inputs));
    } catch (err) {
      setError(err instanceof Error ? err.message : "진단 서버에 연결할 수 없습니다.");
    } finally {
      setLoading(false);
    }
  }

  const s = report?.summary;
  const okShare = s ? (s.succeeded / s.requested) * 100 : 0;
  const failShare = s ? (s.failed / s.requested) * 100 : 0;

  return (
    <main className="diag mx-auto max-w-5xl px-5 py-8">
      <Button type="button" variant="ghost" size="sm" className="back-link" onClick={goBack}>
        <ArrowLeft size={16} aria-hidden="true" /> 이전 페이지
      </Button>
      <header className="screen-title diag-title">
        <div>
          <h1>외부 API 응답 진단</h1>
          <p className="muted">질문을 보내 보고 답이 오는지, 얼마나 걸리는지만 확인합니다. 정답 채점은 하지 않습니다.</p>
        </div>
        <Button asChild variant="outline" size="sm"><Link href="/api-diagnostics/compare">API A/B 비교 <ArrowRight size={14} aria-hidden="true" /></Link></Button>
      </header>

      <form className="card diag-form" onSubmit={diagnose} aria-busy={loading}>
        <div className="diag-target">
          <span className="diag-target-ic" aria-hidden="true"><ArrowLeftRight size={16} /></span>
          <div>
            <b>보낼 곳: 운영자가 서버에 지정한 에이전트</b>
            <small>주소와 키는 서버에만 있고 화면에서는 바꿀 수 없습니다</small>
          </div>
        </div>
        <div className="diag-run">
          <div className="field">
            <label htmlFor="diagnostic-questions">테스트 질문 <span className="muted small diag-label-note">· 한 줄에 하나, 최대 5개</span></label>
            <textarea id="diagnostic-questions" rows={5} maxLength={10004}
              aria-describedby="diagnostic-question-help" value={questions} disabled={loading}
              placeholder={"최근 배포 상태를 알려줘\n장애 알림을 확인해 줘"}
              onChange={(event) => setQuestions(event.target.value)} />
            <small id="diagnostic-question-help">{inputs.length} / 5 · 질문당 2,000자 이내</small>
          </div>
          <Button type="submit" disabled={!valid || loading}>{loading ? "진단 중…" : "진단 실행"}</Button>
        </div>
        {loading && <p role="status" className="small muted mt-3">응답을 기다리고 있습니다.</p>}
        {error && <p role="alert" className="banner mt-3 mb-0">{error}</p>}
      </form>

      {report && s && (
        <section aria-labelledby="diagnostic-summary" className="diag-result">
          <div className="diag-verdict">
            <div className="diag-ring" aria-hidden="true"
              style={{ background: `conic-gradient(var(--diag-ok) 0 ${okShare}%, var(--diag-bad) ${okShare}% ${okShare + failShare}%, var(--diag-rest) ${okShare + failShare}% 100%)` }}>
              <span>{s.succeeded}/{s.requested}</span>
            </div>
            <div>
              <h2 id="diagnostic-summary">{headline(s)}</h2>
              {subline(report) && <p>{subline(report)}</p>}
            </div>
          </div>

          {s.stopped_reason === "authentication_failed" && (
            <p className="banner">인증 실패로 남은 호출을 중단했습니다. 인증 실패는 오류율에서 제외합니다.</p>
          )}
          {s.stopped_reason && s.stopped_reason !== "authentication_failed" && (
            <p className="banner">연결 또는 보안 검사에 실패해 남은 질문의 호출을 중단했습니다.</p>
          )}

          <dl className="diag-stats">
            <div><dt>정상 응답</dt><dd><b>{s.succeeded}</b><em>/ {s.requested}건</em></dd></div>
            <div><dt>평균 응답 시간</dt><dd><b>{s.mean_success_elapsed_ms === null ? "측정 불가" : formatElapsed(s.mean_success_elapsed_ms)}</b></dd></div>
            <div><dt>오류율 (인증 실패 제외)</dt><dd><b>{s.diagnostic_error_rate === null ? "측정 불가" : `${(s.diagnostic_error_rate * 100).toFixed(1)}%`}</b></dd></div>
            <div>
              <dt>버전 일관성</dt>
              <dd><b className="diag-stat-word">{versionText[report.version_consistency]}</b><em>· 통제 수준 {report.control_level}</em></dd>
              <button type="button" className="diag-help" aria-expanded={levelHelp} aria-controls="diagnostic-level-help" onClick={() => setLevelHelp(!levelHelp)}>무슨 뜻?</button>
            </div>
          </dl>
          <p id="diagnostic-level-help" className="diag-help-text" hidden={!levelHelp}>
            2건 이상 보내 모두 정상으로 답했고, 에이전트가 알려 준 버전이 매번 같으면 C1입니다. 하나라도 어긋나면 C0입니다.
            버전은 에이전트가 스스로 알려 준 값이라 검증된 값은 아닙니다.
          </p>

          <div className="card diag-table">
            <div className="diag-table-head" aria-hidden="true">
              <span /><span>질문</span><span>결과</span><span>응답 시간</span><span />
            </div>
            <ol aria-label="질문별 결과">
              {sent.map((input, index) => (
                <DiagnosticQuestionRow key={`${index}-${input}`} index={index} input={input} result={report.results[index] ?? null} />
              ))}
            </ol>
          </div>

          <details className="diag-details">
            <summary>자세한 숫자 보기</summary>
            <dl className="friendly-facts">
              <dt>연결 환경</dt><dd>{report.scope === "external_https" ? "외부 HTTPS" : "로컬 테스트"}</dd>
              <dt>요청한 질문</dt><dd>{s.requested}건</dd>
              <dt>실제 호출</dt><dd>{s.attempted}건</dd>
              <dt>정상 응답</dt><dd>{s.succeeded}건</dd>
              <dt>인증 실패</dt><dd>{s.authentication_failed}건</dd>
              <dt>기타 오류</dt><dd>{s.failed - s.authentication_failed}건</dd>
              <dt>미실행</dt><dd>{s.skipped}건</dd>
            </dl>
          </details>

          <div className="diag-foot">
            <p className="small muted">이 진단이 보지 않는 것: 정답 여부 · 실패 원인 · 토큰 비용 · 도구 사용 · 자리 교체 판정</p>
            <Button type="button" variant="outline" size="sm" onClick={() => downloadReport(report)}>
              <Download size={16} aria-hidden="true" /> JSON 다운로드
            </Button>
          </div>
        </section>
      )}
      <ScrollTopButton guest />
    </main>
  );
}
