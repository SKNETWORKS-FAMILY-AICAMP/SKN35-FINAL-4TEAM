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

export function formatElapsed(ms: number) {
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}초` : `${Math.round(ms).toLocaleString("ko-KR")} ms`;
}
