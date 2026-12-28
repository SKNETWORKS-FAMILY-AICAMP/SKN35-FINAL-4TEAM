"use client";

import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import type { DiagnosticResult } from "@/features/slotagent/external-diagnostics";

// 서버 기본 제한 시간(5초). 응답 시간 막대의 끝을 이 값으로 둔다.
const TIME_LIMIT_MS = 5000;

export const failureLabels: Record<string, string> = {
  authentication_failed: "인증 실패",
  timeout: "시간 초과",
  invalid_response: "응답 형식 오류",
  blocked_address: "허용되지 않는 네트워크 주소",
  dns_failed: "DNS 연결 실패",
  tls_failed: "TLS 인증 실패",
  redirect_blocked: "리디렉션 차단",
  response_too_large: "응답 크기 제한 초과",
};

export function failureLabel(result: DiagnosticResult) {
  return failureLabels[result.error_code ?? ""] ?? "호출 실패";
}

export function formatElapsed(ms: number) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}초` : `${Math.round(ms).toLocaleString("ko-KR")} ms`;
}

type Props = { index: number; input: string; result: DiagnosticResult | null };

/** 질문 한 줄. 누르면 답변과 세부 정보가 펼쳐진다. result가 없으면 보내지 않은 질문이다. */
export function DiagnosticQuestionRow({ index, input, result }: Props) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const ok = result?.status === "ok";
  const status = result === null ? "미실행" : ok ? "정상" : failureLabel(result);
  const tone = result === null ? "" : ok ? "g" : "r";
  const format = result?.response_format_valid == null ? "확인하지 못함" : result.response_format_valid ? "정상" : "형식 오류";

  return (
    <li className="diag-row">
      <button type="button" className="diag-row-head" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}>
        <span className="diag-row-n">{index + 1}</span>
        <span className="diag-row-q">{input}</span>
        <span className={`pill ${tone} diag-row-status`}><span className="diag-dot" aria-hidden="true" />{status}</span>
        <span className="diag-row-time">
          {result ? <>
            <span className={ok ? "diag-bar" : "diag-bar bad"} aria-hidden="true">
              <i style={{ width: `${Math.min(100, (result.elapsed_ms / TIME_LIMIT_MS) * 100)}%` }} />
            </span>
            <span className="diag-ms">{result.elapsed_ms.toLocaleString("ko-KR")} ms</span>
          </> : <span className="diag-ms">—</span>}
        </span>
        <span className="diag-row-more">{open ? "닫기" : "답변"}<ChevronDown size={14} aria-hidden="true" /></span>
      </button>
      <div id={panelId} className="diag-row-body" hidden={!open}>
        {result === null ? (
          <p className="diag-answer">앞선 호출에서 연결이 멈춰 이 질문은 보내지 않았습니다.</p>
        ) : (
          <>
            <p className="diag-answer">
              {ok
                ? typeof result.output === "string" ? result.output : JSON.stringify(result.output, null, 2)
                : `${failureLabel(result)}로 답을 받지 못했습니다.`}
            </p>
            <dl className="diag-meta">
              <div><dt>HTTP</dt><dd>{result.http_status ?? "응답 없음"}</dd></div>
              <div><dt>응답 형식</dt><dd>{format}</dd></div>
              {result.agent_version !== null && <div><dt>에이전트 버전 (에이전트가 알려 준 값)</dt><dd>{result.agent_version}</dd></div>}
              {result.unavailable_metrics.includes("token_cost") && <div><dt>비용</dt><dd>측정 불가</dd></div>}
              {result.unavailable_metrics.includes("tool_diagnostics") && <div><dt>도구별 진단</dt><dd>측정 불가</dd></div>}
            </dl>
          </>
        )}
      </div>
    </li>
  );
}
