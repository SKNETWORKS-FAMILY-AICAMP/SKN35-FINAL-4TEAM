import { candidates, percent, won, type CandidateId, type DemoComparison } from "./demo";
import { explainVerdict, quoted, rangeText, slowAnswers, MARGIN, signed } from "./example-verdict";

const DEFINITIONS = "채택: 더 나은 성능을 확인했습니다.\n조건부 채택: 성능이 크게 나빠지지 않고, 미리 정한 비용·속도 기준이 좋아졌습니다.\n판단 보류: 아직 차이를 확신하기 어렵습니다.\n기각: 금지 행동이나 성능 저하 등 교체하기 어려운 이유가 있습니다.";

function candidateEvidence(result: DemoComparison) {
  const shown = explainVerdict(result);
  const base = candidates.B, after = shown.after;
  const gap = (after.correct / after.total - base.correct / base.total) * 100;
  const costChange = base.perRun > 0 ? (after.perRun - base.perRun) / base.perRun * 100 : null;
  const costDelta = costChange === null ? "증감률 산출 불가(기준 비용 0원)"
    : `${Math.abs(costChange).toFixed(1)}% ${costChange < 0 ? "절감" : costChange > 0 ? "증가" : "변화 없음"}`;
  const [margin, goal, regression] = shown.checks;
  const reason = shown.held
    ? !margin.pass
      ? `정답률 차이 범위의 하한이 허용 저하 −${MARGIN}%p보다 낮아 성능 저하 위험이 있습니다.`
      : result.preference === "speed"
        ? "답변 시간 차이의 95% 신뢰구간이 예시 기록에 없어 속도 개선을 확정할 수 없습니다."
        : "정답률 차이 범위에 0이 포함되어 성능 우월성을 확정할 수 없습니다."
    : `정답률 차이 범위에 0이 포함되어 성능 우월성은 확정되지 않지만, 허용 저하 −${MARGIN}%p를 넘지 않고 비용 개선 기준을 충족했습니다.`;
  return [
    `${after.name}: ${shown.verdict} (선택 기준: ${shown.criterion})`,
    `정답률: ${base.correct}/${base.total} (${percent("B")}) → ${after.correct}/${after.total} (${percent(shown.best)}), ${signed(gap, 1)}%p. 정답률 차이 범위: ${rangeText(shown.range)} (예시 기록, 신뢰수준 미확인).`,
    `평균 호출 비용: 1회 ${base.perRun.toFixed(2)}원 → ${after.perRun.toFixed(2)}원 (${costDelta}), 성공 1건당 ${(base.perRun * base.total / base.correct).toFixed(2)}원 → ${(after.perRun * after.total / after.correct).toFixed(2)}원.${result.preference === "speed" ? ` 속도 기준: ${goal.value}.` : ""}`,
    `금지 행동: 별도 관측값이 제공되지 않았습니다. 틀린 단정은 ${base.assertions}건 → ${after.assertions}건이며 금지 행동 횟수와는 구분됩니다.`,
    `최종 근거: ${reason} 기존 정답 문항의 새 오답은 ${regression.value}로 ${regression.pass ? "한도 이내" : "한도 초과"}입니다.`,
  ].join("\n");
}

/** Explain the selected example, never impersonate an authenticated experiment. */
export function answerDemoQuestion(question: string, comparison: DemoComparison | null): string {
  question = question.trim();
  const explicitExperiment = /실험\s*(?:번호\s*)?#?\s*\d+|#\d+|\d+\s*번\s*실험/.test(question);
  const reason = /왜|이유|근거|사유|어떻게|내렸|나왔|기준으로|최종\s*판정|설명|요약/.test(question);
  const current = /이번|현재|최근|이\s*(?:결과|실험|판정)|해당|특정/.test(question);
  const verdict = /판정|결론|채택|보류|기각/.test(question);
  const general = /4\s*가지|네\s*가지|종류|뜻|정의|의미|차이/.test(question);
  if (explicitExperiment) return "이 챗봇은 현재 예시 결과만 설명합니다. 해당 실제 실험의 결과 화면에서 SlotBot에 질문해 주세요. 실제 실험 데이터는 임의로 추정하지 않습니다.";
  if (verdict && general && !current && (!reason || /4\s*가지|네\s*가지|종류|정의/.test(question))) return DEFINITIONS;
  const metricOnly = /비용|가격|속도|답변 시간|금액|월\s*\d/.test(question) && !reason;
  const resultRequest = (verdict && (reason || current)) || (!metricOnly && /결과.*(?:왜|설명|요약|알려|어때|나왔)|(?:왜|설명|요약).*결과|왜\s*(?:그렇게|이렇게)|왜.*(?:따져|지켜)/.test(question));
  if (resultRequest) {
    if (!comparison?.candidates.some(id => id === "A" || id === "C")) return "현재 표시된 비교 결과가 없습니다. 결과 화면을 열거나 실제 실험 번호가 있는 결과에서 질문해 주세요.";
    const requested = (["A", "B", "C"] as CandidateId[]).filter(id =>
      new RegExp(`(?:^|[^a-zA-Z0-9])${id}(?:$|[^a-zA-Z0-9])`, "i").test(question)
      || question.includes(candidates[id].name));
    const targets = requested.filter(id => id !== "B");
    const missing = targets.filter(id => !comparison.candidates.includes(id));
    if (missing.length) return `현재 예시 비교에는 ${missing.map(id => candidates[id].name).join(", ")} 후보가 포함되지 않았습니다. 표시된 결과에 없는 판정은 추정하지 않습니다.`;
    if (requested.length === 1 && requested[0] === "B") return "‘지금 쓰는 도구’는 비교 기준이므로 교체 후보의 최종판정을 받지 않습니다. 비교할 후보의 판정 근거를 물어봐 주세요.";
    const shown = explainVerdict(comparison);
    const selected = targets.length === 1 ? targets[0] : shown.best;
    const scope = selected === shown.best ? comparison : { ...comparison, candidates: [selected] };
    const headline = targets.length === 1 ? "해당 후보의 판정 근거" : `종합 판정: ${shown.verdict}`;
    const other = targets.length !== 1 && shown.best === "C" && comparison.candidates.includes("A")
      ? (() => { const a = explainVerdict({ ...comparison, candidates: ["A"] }); return `\n다른 후보 ‘${a.after.name}’: ${a.verdict}, 정답률 ${percent("A")}, 차이 범위 ${rangeText(a.range)}, 1회 ${a.after.perRun.toFixed(2)}원, 새 오답 ${a.checks[2].value}.`; })() : "";
    return `[예시 기록 · 실제 평가 결과 아님]\n${headline}\n${candidateEvidence(scope)}${other}\n실제 서비스 성능을 보장하지 않습니다.`;
  }
  const shown = comparison && explainVerdict(comparison);
  const asksSpeed = /속도|빨라|빠르|빠른|느려|느린|답변 시간/.test(question);
  const asksCost = /비용|가격|돈/.test(question) || (/얼마/.test(question) && !asksSpeed);
  let answer = "SlotBot은 예시 답변으로 이용 방법과 비교 결과를 설명합니다. ‘판정’, ‘비용’, ‘안전’, ‘결과 설명’에 대해 물어봐 주십시오.";
  if (/판정|채택|보류|기각|결론/.test(question)) answer = DEFINITIONS;
  if (/안전|진짜|보내|연결/.test(question)) answer = "현재는 모의 데이터로 화면을 체험합니다. 외부 API를 호출하거나 메시지를 보내지 않으며, 에이전트 설정도 바뀌지 않습니다.";
  if (/도구|8개|적은/.test(question)) answer = "필요한 도구만 남기면 고를 도구와 도구 설명이 줄어듭니다. 실제 효과는 에이전트에 맞는 문제로 다시 확인해야 합니다.";
  const monthlyCalls = /월|한\s*달/.test(question) && !/하루|일일/.test(question)
    ? [...new Set([...question.matchAll(/(\d[\d,]*)\s*회/g)].map(match => Number(match[1].replaceAll(",", ""))).filter(n => Number.isSafeInteger(n) && n > 0))] : [];
  const cost = comparison && shown ? monthlyCalls.length
    ? monthlyCalls.map(calls => `월 ${calls.toLocaleString("ko-KR")}회 기준: ${(["B", ...comparison.candidates] as CandidateId[]).map(id => `${candidates[id].name} ${won(candidates[id].perRun * calls)}`).join(", ")}`).join("\n") + "\n예시 응답 1회 단가 기준 추정이며 실제 과금은 없습니다."
    : `하루 ${comparison.dailyCalls.toLocaleString("ko-KR")}회 기준, 지금 구성은 한 달 ${won(candidates.B.perRun * comparison.dailyCalls * 30)}, ${quoted(shown.after.name, "은", "는")} ${won(shown.after.perRun * comparison.dailyCalls * 30)}입니다. 예시 기록에 따른 추정이며 실제 과금은 없습니다.`
    : "모의 비교는 실제 비용이 0원입니다. 결과의 월 예상 비용은 예시 응답 단가와 하루 사용량을 곱해 계산합니다.";
  const speed = shown ? `예시에서 보통 걸리는 답변 시간(중앙값)은 ${candidates.B.seconds} → ${shown.after.seconds}초입니다. ${slowAnswers(shown.best)}.` : "비교를 끝내면 답변 시간의 중앙값과 느린 답변(p90)을 함께 설명해 드리겠습니다.";
  if (asksCost || asksSpeed) answer = [asksSpeed && speed, asksCost && cost].filter(Boolean).join("\n");
  if (/흔들|범위|확실/.test(question)) answer = `${shown ? `‘${shown.after.name}’의 정답률 차이는 ${rangeText(shown.range)} 사이에서 흔들립니다.\n` : ""}흔들리는 범위는 시험 문제에 따라 성능 차이가 어느 정도 달라질 수 있는지 보여줍니다. 범위가 0을 걸치면 확실히 좋아졌다고 단정하기 어렵습니다. 더 다양한 새 문제로 확인할 수 있습니다.`;
  if (/믿|신뢰|어디까지|정확해/.test(question)) answer = "이 결과는 연습용 GitHub 데이터에서 GPT-4.1 mini 하나로 46문제를 2번씩 푼 기존 기록입니다. 채점 검증을 마치기 전이고, 범위는 예시 기록에 있던 값입니다. 방향을 가늠하는 데는 쓸 수 있지만, 실제 서비스 성능을 보장하지는 않습니다.";
  if (/다음|뭘 해|무엇을 해|이제/.test(question)) answer = "우리 팀 에이전트로 확인하려면 ‘내 에이전트 등록하기’를 눌러 등록한 뒤 같은 방식으로 시험해 보십시오. 결과 화면 아래 버튼으로 예시 PDF를 저장할 수도 있습니다.";
  if (/p90|정답률이 뭐|새로 틀린|새로 틀림/.test(question)) answer = "정답률은 전체 풀이 중 맞힌 비율입니다. p90은 10번 중 9번이 이 시간 안에 답했다는 뜻입니다. ‘새로 틀림’은 지금 도구가 2번 모두 맞힌 문제 가운데 새 도구가 한 번이라도 틀린 문제입니다.";
  if (/로그인|가입/.test(question)) answer = "예시 결과는 로그인 없이 바로 볼 수 있습니다. 직접 비교해 보거나 에이전트를 등록하려면 로그인이 필요할 수 있습니다. 로그인하면 등록한 에이전트와 비교를 내 계정에 보관합니다.";
  return answer;
}
