import type { DiagnosticResult } from "@/features/slotagent/external-diagnostics";

const failureLabels: Record<string, string> = {
  authentication_failed: "인증 실패",
  timeout: "시간 초과",
  invalid_response: "응답 형식 오류",
  blocked_address: "허용되지 않는 네트워크 주소",
  dns_failed: "DNS 연결 실패",
  tls_failed: "TLS 인증 실패",
  redirect_blocked: "리디렉션 차단",
  response_too_large: "응답 크기 제한 초과",
};

export function ExternalApiDiagnosticResult({ result }: { result: DiagnosticResult }) {
  const ok = result.status === "ok";
  const title = ok ? "정상 응답" : failureLabels[result.error_code ?? ""] ?? "호출 실패";
  const format = result.response_format_valid === null
    ? "확인하지 못함"
    : result.response_format_valid ? "정상" : "형식 오류";
  const headingId = `diagnostic-${result.trial_id}`;

  return (
    <article aria-labelledby={headingId} className="card h-full min-w-0">
      <div className="row flex-wrap">
        <h2 id={headingId}>{title}</h2>
        <span className={ok ? "pill b ml-auto" : "pill ml-auto"}>
          {result.http_status === null ? "HTTP 응답 없음" : `HTTP ${result.http_status}`}
        </span>
      </div>
      <div className="mt-4">
        <h3>질문</h3>
        <p className="mt-1 whitespace-pre-wrap break-words">{result.input}</p>
      </div>
      {ok && (
        <div className="mt-4 rounded-lg border border-current/15 px-4 py-3">
          <h3>최종 답</h3>
          <p className="mt-1 whitespace-pre-wrap break-words">
            {typeof result.output === "string" ? result.output : JSON.stringify(result.output, null, 2)}
          </p>
        </div>
      )}
      <dl className="friendly-facts mt-4">
        <dt>호출 경과 시간</dt><dd>{result.elapsed_ms.toLocaleString("ko-KR")} ms</dd>
        <dt>응답 형식</dt><dd>{format}</dd>
        {result.agent_version !== null && <><dt>에이전트 버전 (서버 보고)</dt><dd>{result.agent_version}</dd></>}
        {result.unavailable_metrics.includes("token_cost") && <><dt>비용</dt><dd>측정 불가</dd></>}
        {result.unavailable_metrics.includes("tool_diagnostics") && <><dt>도구별 진단</dt><dd>측정 불가</dd></>}
      </dl>
    </article>
  );
}
