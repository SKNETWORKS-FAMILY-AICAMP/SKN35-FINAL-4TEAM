"use client";

import Link from "next/link";
import { ArrowLeft, ArrowLeftRight, ArrowRight, ChevronDown, Download } from "lucide-react";
import { type FormEvent, useEffect, useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { failureLabels, formatElapsed } from "@/features/slotagent/components/external-api-diagnostic-result";
import { type ComparisonReport, type ComparisonSide, runReferenceComparison } from "@/features/slotagent/external-diagnostics";
import { useGoBack } from "@/features/slotagent/use-go-back";
import { ScrollTopButton } from "@/features/slotagent/components/scroll-top";

type Label = "A" | "B";
type Row = ComparisonReport["results"][number];
const LABELS: Label[] = ["A", "B"];
// 서버 기본 제한 시간(5초). 응답 시간 막대의 끝을 이 값으로 둔다.
const TIME_LIMIT_MS = 5000;

function sideStatus(side: ComparisonSide) {
  if (side.status === "ok") return { text: "정상", tone: "g" };
  if (side.status === "not_run") return { text: "미실행", tone: "" };
  return { text: failureLabels[side.error_code ?? ""] ?? "호출 실패", tone: "r" };
}

function sideSummary(rows: Row[], label: Label) {
  const sides = rows.map((row) => row[label]);
  const ok = sides.filter((side) => side.status === "ok");
  const times = ok.map((side) => side.elapsed_ms).filter((ms): ms is number => ms !== null);
  return {
    ok: ok.length,
    failed: sides.filter((side) => side.status === "failed").length,
    notRun: sides.filter((side) => side.status === "not_run").length,
    mean: times.length ? times.reduce((sum, ms) => sum + ms, 0) / times.length : null,
  };
}

function ring(ok: number, failed: number, total: number) {
  const okShare = (ok / total) * 100;
  const failShare = (failed / total) * 100;
  return `conic-gradient(var(--diag-ok) 0 ${okShare}%, var(--diag-bad) ${okShare}% ${okShare + failShare}%, var(--diag-rest) ${okShare + failShare}% 100%)`;
}

function downloadReport(report: ComparisonReport) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "slotagent-api-reference-comparison.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function SideCell({ side }: { side: ComparisonSide }) {
  const { text, tone } = sideStatus(side);
  return (
    <span className="diag-cmp-cell">
      <span className={`pill ${tone} diag-row-status`}><span className="diag-dot" aria-hidden="true" />{text}</span>
      {side.elapsed_ms === null ? <span className="diag-ms">—</span> : <>
        <span className={side.status === "ok" ? "diag-bar" : "diag-bar bad"} aria-hidden="true">
          <i style={{ width: `${Math.min(100, (side.elapsed_ms / TIME_LIMIT_MS) * 100)}%` }} />
        </span>
        <span className="diag-ms">{side.elapsed_ms.toLocaleString("ko-KR")} ms</span>
      </>}
    </span>
  );
}

function SideAnswer({ label, side }: { label: Label; side: ComparisonSide }) {
  const { text } = sideStatus(side);
  return (
    <div className="diag-cmp-answer">
      <h4>후보 {label}</h4>
      <p className="diag-answer">
        {side.status === "ok"
          ? typeof side.output === "string" ? side.output : JSON.stringify(side.output, null, 2)
          : side.status === "not_run" ? "이 질문은 보내지 않았습니다." : `${text}로 답을 받지 못했습니다.`}
      </p>
      <dl className="diag-meta">
        <div><dt>HTTP</dt><dd>{side.http_status ?? "응답 없음"}</dd></div>
        {side.error_code && <div><dt>오류</dt><dd>{text}</dd></div>}
      </dl>
    </div>
  );
}

function CompareRow({ index, row }: { index: number; row: Row }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  return (
    <li className="diag-row">
      <button type="button" className="diag-row-head diag-cmp-head" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}>
        <span className="diag-row-n">{index + 1}</span>
        <span className="diag-row-q">{row.input}</span>
        <span className="diag-cmp-a"><span className="diag-cmp-tag">A</span><SideCell side={row.A} /></span>
        <span className="diag-cmp-b"><span className="diag-cmp-tag">B</span><SideCell side={row.B} /></span>
        <span className="diag-row-more">{open ? "닫기" : "답변"}<ChevronDown size={14} aria-hidden="true" /></span>
      </button>
      <div id={panelId} className="diag-row-body diag-cmp-body" hidden={!open}>
        <SideAnswer label="A" side={row.A} />
        <SideAnswer label="B" side={row.B} />
      </div>
    </li>
  );
}

export default function CompareApiPage() {
  const goBack = useGoBack();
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
    catch (err) { setError(err instanceof Error ? err.message : "비교 서버에 연결할 수 없습니다."); }
    finally { setLoading(false); }
  }

  const total = report?.results.length ?? 0;
  const sum = report ? { A: sideSummary(report.results, "A"), B: sideSummary(report.results, "B") } : null;
  const scopeText = (label: Label) => report?.scope[label] === "external_https" ? "외부 HTTPS" : "로컬 테스트";

  return (
    <main className="diag mx-auto max-w-5xl px-5 py-8">
      <Button type="button" variant="ghost" size="sm" className="back-link" onClick={goBack}>
        <ArrowLeft size={16} aria-hidden="true" /> 이전 페이지
      </Button>
      <header className="screen-title diag-title">
        <div>
          <h1>외부 API A/B 비교</h1>
          <p className="muted">두 API에 같은 질문을 보내 답변, 응답 시간, 오류를 나란히 봅니다. 어느 쪽이 낫다고 판정하지는 않습니다.</p>
        </div>
        <Button asChild variant="outline" size="sm"><Link href="/api-diagnostics">기본 진단 <ArrowRight size={14} aria-hidden="true" /></Link></Button>
      </header>

      <form className="card diag-form" onSubmit={compare} aria-busy={loading}>
        <div className="diag-target">
          <span className="diag-target-ic" aria-hidden="true"><ArrowLeftRight size={16} /></span>
          <div>
            <b>보낼 곳: 운영자가 서버에 지정한 API A와 B</b>
            <small>주소와 키는 서버에만 있고 화면에서는 바꿀 수 없습니다</small>
          </div>
        </div>
        <div className="diag-run">
          <div className="field">
            <label htmlFor="compare-questions">테스트 질문 <span className="muted small diag-label-note">· 한 줄에 하나, 최대 5개</span></label>
            <textarea id="compare-questions" rows={5} maxLength={10004} value={questions} disabled={!ready || loading}
              aria-describedby="compare-question-help"
              placeholder={"최근 배포 상태를 알려줘\n열려 있는 이슈를 조회해 줘"} onChange={e => setQuestions(e.target.value)} />
            <small id="compare-question-help">{inputs.length} / 5 · 질문당 2,000자 이내</small>
          </div>
          <Button type="submit" disabled={!ready || !valid || !confirmed || loading}>{loading ? "비교 중…" : "A/B 비교 실행"}</Button>
        </div>
        <label className="diag-consent">
          <input type="checkbox" checked={confirmed} disabled={!ready || loading} onChange={e => setConfirmed(e.target.checked)} />
          <span>조회 질문 또는 테스트용 API만 사용하겠습니다. 외부 에이전트의 실제 쓰기·수정 행동은 SlotAgent가 강제로 막을 수 없음을 확인합니다.</span>
        </label>
        {loading && <p role="status" className="small muted mt-3">두 API의 응답을 기다리고 있습니다.</p>}
        {error && <p role="alert" className="banner mt-3 mb-0">{error}</p>}
      </form>

      {report && sum && (
        <section aria-labelledby="comparison-title" className="diag-result">
          <div className="diag-verdict">
            <div className="diag-cmp-rings" aria-hidden="true">
              {LABELS.map((label) => (
                <div key={label} className="diag-ring" style={{ background: ring(sum[label].ok, sum[label].failed, total) }}>
                  <span><small>{label}</small>{sum[label].ok}/{total}</span>
                </div>
              ))}
            </div>
            <div>
              <h2 id="comparison-title">
                {sum.A.ok === total && sum.B.ok === total
                  ? `${total}건 모두 A와 B 둘 다 정상으로 답했습니다`
                  : `${total}건 중 A는 ${sum.A.ok}건, B는 ${sum.B.ok}건 정상으로 답했습니다`}
              </h2>
              <p>정상 응답 평균 A {sum.A.mean === null ? "측정 불가" : formatElapsed(sum.A.mean)} · B {sum.B.mean === null ? "측정 불가" : formatElapsed(sum.B.mean)} · 참고용 비교이고 정식 평가가 아닙니다</p>
            </div>
          </div>

          <div className="diag-cmp-stats">
            {LABELS.map((label) => (
              <section key={label} aria-labelledby={`compare-side-${label}`}>
                <h3 id={`compare-side-${label}`}>후보 {label} <span className="muted small">· {scopeText(label)}</span></h3>
                <dl>
                  <div><dt>정상 응답</dt><dd><b>{sum[label].ok}</b><em>/ {total}건</em></dd></div>
                  <div><dt>평균 응답 시간</dt><dd><b>{sum[label].mean === null ? "측정 불가" : formatElapsed(sum[label].mean)}</b></dd></div>
                  <div><dt>호출 실패</dt><dd><b>{sum[label].failed}</b><em>건</em>{sum[label].notRun > 0 && <em>· 미실행 {sum[label].notRun}건</em>}</dd></div>
                </dl>
              </section>
            ))}
          </div>

          <div className="card diag-table">
            <div className="diag-table-head diag-cmp-head" aria-hidden="true">
              <span /><span>질문</span><span>후보 A</span><span>후보 B</span><span />
            </div>
            <ol aria-label="질문별 비교">
              {report.results.map((row, index) => <CompareRow key={row.trial_id} index={index} row={row} />)}
            </ol>
          </div>

          <div className="diag-foot">
            <p className="small muted">이 비교가 보지 않는 것: 정답률 · 내부 Trace · 비용 · 어느 쪽이 나은지 · 자리 교체 판정. 두 API는 모델·실행 환경이 다를 수 있습니다.</p>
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
