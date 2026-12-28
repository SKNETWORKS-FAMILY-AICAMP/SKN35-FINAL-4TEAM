export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

export type DiagnosticResult = {
  trial_id: number;
  input: string;
  status: "ok" | "failed";
  error_code: string | null;
  http_status: number | null;
  response_format_valid: boolean | null;
  output: JsonValue;
  agent_version: string | null;
  elapsed_ms: number;
  unavailable_metrics: string[];
};

export type DiagnosticReport = {
  schema_version: 1;
  kind: "external_api_basic_diagnostic";
  generated_at: string;
  scope: "local_demo" | "external_https";
  control_level: "C0" | "C1";
  version_source: "agent_reported_unverified";
  version_consistency: "consistent" | "changed" | "insufficient";
  agent_versions: string[];
  unavailable_metrics: string[];
  notice: string;
  summary: {
    requested: number;
    attempted: number;
    succeeded: number;
    failed: number;
    authentication_failed: number;
    skipped: number;
    stopped_reason: string | null;
    diagnostic_error_rate: number | null;
    diagnostic_error_rate_denominator: number;
    mean_success_elapsed_ms: number | null;
  };
  results: DiagnosticResult[];
};

export async function runBasicDiagnostic(questions: string[]): Promise<DiagnosticReport> {
  const response = await fetch("/api/diagnostics/external/basic", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ questions }),
  });
  const result = await response.json().catch(() => null);
  if (response.status === 503) {
    throw new Error("진단 대상이 설정되지 않았거나 연결 설정이 올바르지 않습니다. 서버 설정을 확인해 주십시오.");
  }
  if (response.status === 429) throw new Error("진단 호출 한도에 도달했습니다. 잠시 후 다시 시도해 주십시오.");
  if (!response.ok) throw new Error(`진단 요청 실패 (HTTP ${response.status})`);
  if (result?.kind !== "external_api_basic_diagnostic" || !result.summary || !Array.isArray(result.results)) {
    throw new Error("진단 리포트 형식이 올바르지 않습니다.");
  }
  return result as DiagnosticReport;
}

export type ComparisonSide = {
  status: "ok" | "failed" | "not_run";
  error_code: string | null;
  http_status: number | null;
  elapsed_ms: number | null;
  output: JsonValue;
};

export type ComparisonReport = {
  schema_version: 1;
  kind: "external_api_reference_comparison";
  generated_at: string;
  notice: string;
  unavailable_metrics: string[];
  scope: Record<"A" | "B", DiagnosticReport["scope"]>;
  results: { trial_id: number; input: string; A: ComparisonSide; B: ComparisonSide }[];
};

export async function runReferenceComparison(questions: string[]): Promise<ComparisonReport> {
  const response = await fetch("/api/diagnostics/external/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ questions, read_only_confirmed: true }),
  });
  const result = await response.json().catch(() => null);
  if (response.status === 503) throw new Error("서버에 서로 다른 A/B API 연결을 설정해 주십시오.");
  if (response.status === 429) throw new Error("진단 호출 한도에 도달했습니다. 잠시 후 다시 시도해 주십시오.");
  if (!response.ok) throw new Error(`비교 요청 실패 (HTTP ${response.status})`);
  if (result?.kind !== "external_api_reference_comparison" || !Array.isArray(result.results) || !result.scope) {
    throw new Error("비교 리포트 형식이 올바르지 않습니다.");
  }
  return result as ComparisonReport;
}
