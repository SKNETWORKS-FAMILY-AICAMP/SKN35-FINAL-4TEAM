export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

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
  scope: Record<"A" | "B", "local_demo" | "external_https">;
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
