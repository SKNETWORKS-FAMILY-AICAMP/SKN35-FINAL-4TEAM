import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import examples from "../../../../contracts/examples/external_api_basic_diagnostic.json";
import { Button } from "@/components/ui/button";
import { ExternalApiDiagnosticResult } from "@/features/slotagent/components/external-api-diagnostic-result";

export default function ApiDiagnosticsPage() {
  const results = examples.cases.map(({ output }) => output);
  const successes = results.filter((result) => result.status === "ok").length;
  const authenticationFailures = results.filter((result) => result.error_code === "authentication_failed").length;
  const otherFailures = results.length - successes - authenticationFailures;

  return (
    <main className="mx-auto max-w-5xl px-5 py-8">
      <Button asChild variant="ghost" className="mb-5">
        <Link href="/"><ArrowLeft size={16} aria-hidden="true" /> SlotAgent 홈</Link>
      </Button>
      <header className="screen-title">
        <h1>외부 API 기본 진단 결과</h1>
        <p className="muted">예시 데이터로 응답 상태와 측정 가능한 항목을 확인해요.</p>
      </header>
      <section aria-labelledby="diagnostic-summary" className="card mb-5">
        <h2 id="diagnostic-summary">기본 진단 report 예시</h2>
        <p className="muted">응답만 본 진단이라 정답 여부와 내부 실패 원인은 판단하지 않아요.</p>
        <dl className="friendly-facts mt-4">
          <dt>전체 호출</dt><dd>{results.length}건</dd>
          <dt>정상 응답</dt><dd>{successes}건</dd>
          <dt>연결·인증 실패</dt><dd>{authenticationFailures}건</dd>
          <dt>시간 초과·응답 형식 오류</dt><dd>{otherFailures}건</dd>
        </dl>
        <p className="small muted mt-4">인증 실패는 연결 문제로 집계해요.</p>
      </section>
      <div className="grid g2">
        {results.map((result) => (
          <ExternalApiDiagnosticResult key={result.trial_id} result={result} />
        ))}
      </div>
    </main>
  );
}
