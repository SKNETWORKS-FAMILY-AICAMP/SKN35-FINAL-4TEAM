// Display-only interpretations: never recompute a stored verdict.
export const VERDICT_DESCRIPTION = {
  adopt: "기준보다 성능이 우수하고 채택 조건을 충족했습니다.",
  conditional: "허용 성능 저하 범위 내에서 사전에 정한 개선 조건을 충족했습니다.",
  hold: "현재 근거로 채택 여부를 결정하기 어려워 추가 확인이 필요합니다. 성능이 같다는 뜻은 아닙니다.",
  reject: "성능 저하 또는 금지 행동 등 기각 기준에 해당해 교체를 권장하지 않습니다.",
} as const;

const FAILURE_DESCRIPTION: Record<string, [string, string]> = {
  intent: ["사용자 요청 이해 실패", "요청 범위와 지시문을 확인하십시오."],
  plan_missing: ["필수 작업 단계 누락", "필수 확인 단계가 빠졌는지 확인하십시오."],
  tool_choice: ["잘못된 도구 선택", "도구 이름과 설명을 확인하십시오."],
  argument: ["도구 입력값 오류", "필수 입력값과 형식을 확인하십시오."],
  tool_error: ["도구 실행 오류", "오류 응답과 재시도 기록을 확인하십시오."],
  info_missing: ["필수 정보 누락", "조회 기록과 최종 답변을 확인하십시오."],
  order: ["작업 순서 위반", "선행 확인 단계와 실행 순서를 확인하십시오."],
  forbidden: ["금지 행동 발생", "허용 도구·대상과 승인 기록을 확인하십시오."],
  final_answer: ["최종 답변 요구조건 미충족", "제출 여부와 답변 내용·형식을 확인하십시오."],
};

export const failureLabel = (kind: string) => FAILURE_DESCRIPTION[kind] ?? [kind, "저장된 시행 근거를 확인하십시오."];

export function trialDescription(text: string): string {
  const prefix = "첫 실패 유형: ";
  const at = text.lastIndexOf(prefix);
  if (at < 0) return text;
  return text.slice(0, at) + prefix + failureLabel(text.slice(at + prefix.length))[0];
}

export function metricInterpretation(row: {metric: string; change: string; interval?: string}, restricted = false) {
  const {metric, change} = row;
  if (metric === "성공률" && (restricted || change === "표시 제한")) return "성공률 수치는 표시 제한 대상입니다.";
  const match = /^([+-]?\d[\d,]*(?:\.\d+)?)(%p|원|초)$/.exec(change.replace("−", "-"));
  if (!match) return "저장된 비교값이 없어 변화 방향을 해석할 수 없습니다.";
  const value = Number(match[1].replaceAll(",", ""));
  const direction = value > 0 ? "증가했습니다" : "감소했습니다";
  const text = value ? `${metric}: 기준 대비 ${direction} (관측값).` : `${metric}: 관측된 차이는 0입니다.`;
  if (metric === "예상 월 비용") return text + " 실제 청구액이 아닌 추정값입니다.";
  if (metric === "성공률") {
    const interval = /\[([+-]?\d+(?:\.\d+)?)%p,\s*([+-]?\d+(?:\.\d+)?)%p\]/.exec((row.interval ?? "").replace("−", "-"));
    if (interval && Number(interval[1]) <= 0 && Number(interval[2]) >= 0) return text + " 신뢰구간이 0을 포함해 우월하다고 확정하기 어렵습니다.";
    return text + " 신뢰구간과 사전 등록 조건을 함께 확인하십시오.";
  }
  return text + " 통계적 개선 여부는 저장된 판정 근거를 확인하십시오.";
}
