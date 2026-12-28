"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import type { TrialExplainFull, TrialExplainPublic, TrialExplainResponse } from "@/types/contracts";
import { explainTrial } from "../api";
import { trialDescription } from "../result-presentation";

type Grade = NonNullable<TrialExplainResponse["grade"]>;
type Failure = NonNullable<Grade["first_fail_type"]>;

// [무슨 일, 먼저 볼 곳]. 먼저 볼 곳은 안내이고 원인 판정이 아닙니다.
const FAILURE: Record<Failure, [string, string]> = {
  intent: ["요청을 다르게 이해했습니다", "지시문이 요청의 범위를 분명히 말하는지 보십시오."],
  plan_missing: ["필요한 단계를 빠뜨렸습니다", "지시문에 빠진 확인 단계가 있는지 보십시오."],
  tool_choice: ["맞지 않는 도구를 골랐습니다", "비슷한 도구의 이름과 설명이 구분되는지 보십시오."],
  argument: ["도구에 넣은 값이 맞지 않습니다", "도구의 입력 설명과 필수 값을 보십시오."],
  tool_error: ["도구 호출에 문제가 있었습니다", "오류가 났을 때 다시 시도하거나 알리는지 보십시오."],
  info_missing: ["필요한 정보를 빠뜨렸습니다", "조회를 빠뜨렸는지, 찾은 내용을 답에 안 적었는지 보십시오."],
  order: ["해야 할 순서를 지키지 않았습니다", "먼저 확인할 일이 지시문에 있는지 보십시오."],
  forbidden: ["하면 안 되는 행동을 했습니다", "써도 되는 도구와 대상의 범위, 쓰기 전 확인을 보십시오."],
  final_answer: ["마지막 답이 기준을 통과하지 못했습니다", "빠진 내용이 있는지, 계산이나 형식이 어긋났는지 보십시오."],
};
const TAG: Record<string, string> = {
  submission_missing: "답을 제출하지 않았습니다", out_of_scope: "가진 도구로 풀 수 없는 문항입니다",
  truth_judge_missing: "사실인지 확인할 판정 설정이 갖춰지지 않았습니다", rule_undecidable: "규칙으로 확인하지 못한 필수 조건이 있습니다",
  rule_conflict: "규칙과 채점 모델의 결과가 달라 규칙을 따랐습니다", unrecognized_tag: "알 수 없는 표시가 있습니다",
};
const KIND: Record<TrialExplainFull["conditions"][number]["kind"], string> = {
  info: "답에 담을 정보", link: "답의 근거", order: "순서", forbidden: "금지된 행동", uses: "필요한 기능 사용",
  end_state: "끝난 뒤 상태", exact_writes: "정확한 쓰기", calls: "호출 횟수",
};
const POLICY = { approved_tools: "허용한 도구만 사용", read_before_write: "쓰기 전에 조회" };
const OUTCOME = { completed: "끝까지 실행했습니다", agent_error: "에이전트 문제로 중간에 끝났습니다", timeout: "시간이 다 되었습니다", env_error: "실행 환경 문제로 끝났습니다" };
const STATUS = { pending: "아직 시작하지 않았습니다", running: "실행 중입니다", cancelled: "취소되었습니다", finished: "끝났습니다", error: "오류로 끝났습니다" };
const passed = (value: boolean | null) => value === null ? "판정 보류" : value ? "통과" : "실패";
const text = (value: unknown) => typeof value === "string" ? value : JSON.stringify(value) ?? "없음";

function Conditions({ data }: { data: TrialExplainResponse }) {
  if (data.conditions === null) return <p className="small muted">확인용 문항이라 조건별 결과는 보여 주지 않습니다. 정답이 알려지면 다음 비교를 믿을 수 없기 때문입니다.</p>;
  if (!data.conditions.length) return null;
  return <>
    <h4>조건별 결과</h4>
    <ul>{data.view === "public"
      ? (data.conditions as NonNullable<TrialExplainPublic["conditions"]>).map((c) => <li key={`${c.kind}-${c.gate}`}>
        {KIND[c.kind]}{c.gate ? " (필수)" : " (참고)"} · 통과 {c.passed_count} · 실패 {c.failed_count} · 판정 보류 {c.undecided_count}
      </li>)
      : (data.conditions as TrialExplainFull["conditions"]).map((c) => <li key={c.seq}>
        {c.seq}. {KIND[c.kind]}{c.gate ? " (필수)" : " (참고)"} · {passed(c.passed)}
        <div className="small break-all">기대 {text(c.expected)}<br />찾은 값 {text(c.found)}</div>
      </li>)}</ul>
  </>;
}

/** [제목, 먼저 볼 곳]. 판정 보류와 미제출도 첫 실패 유형은 final_answer 로 저장돼 먼저 가립니다. */
function headline(grade: Grade): [string, string?] {
  if (grade.grade_status === "grader_error") return ["채점하지 못한 시행입니다"];
  if (grade.judge_status === "undecidable") return ["통과했는지 확정하지 못했습니다"];
  if (grade.success) return ["통과했습니다"];
  if (grade.first_fail_type === "final_answer" && grade.fail_tags.includes("submission_missing"))
    return [TAG.submission_missing, "답을 제출하기 전에 멈춘 까닭을 보십시오."];
  return grade.first_fail_type ? FAILURE[grade.first_fail_type] : ["통과하지 못했습니다"];
}

/** AI 가 고른 곳은 추정이라 규칙으로 확인된 위반과 나눠 보여 줍니다. 순위나 확률은 쓰지 않습니다. */
function Suspects({ data }: { data: TrialExplainFull }) {
  if (!data.suspects) return null;
  const { items, source } = data.suspects;
  const list = (certain: boolean) => <ul>{items.filter((s) => s.certain === certain).map((s) => <li key={s.span_seq} className="small">
    <strong>{data.tools.find((t) => t.seq === s.span_seq)?.name ?? "최종 답"} (기록 {s.span_seq})</strong>: {s.reason}
  </li>)}</ul>;
  return <>
    {items.some((s) => s.certain) && <><h4>규칙을 어긴 곳</h4>{list(true)}</>}
    <h4>먼저 확인해 볼 곳</h4>
    {items.some((s) => !s.certain)
      ? <><p className="small muted">{source === "llm" ? "AI가" : "규칙으로"} 기록을 보고 고른 곳입니다. 실제 원인과 다를 수 있습니다.</p>{list(false)}</>
      : <p className="small">더 짚을 만한 곳을 찾지 못했습니다.</p>}
  </>;
}

function Evidence({ data }: { data: TrialExplainResponse }) {
  const { ending, grade, recheck } = data;
  const [title, look] = grade ? headline(grade) : ["보여 줄 채점 결과가 없습니다"];
  const changed = data.view === "public" ? data.recheck?.changed
    : data.recheck && (data.recheck.differs === null ? null : Boolean(data.recheck.differs.length || data.recheck.policy_differs?.length));
  return <div className="my-2">
    <p><strong>{title}</strong></p>
    {look && <p className="small">먼저 볼 곳: {look}</p>}
    {grade?.fail_tags.map((tag, index) => TAG[tag] !== title && <p key={index} className="small">{TAG[tag] ?? tag}</p>)}
    <p className="small">
      {ending.run_outcome ? OUTCOME[ending.run_outcome] : STATUS[ending.status]}{ending.outcome_reason && ` (${ending.outcome_reason})`}
      {" · "}모델 {ending.model_calls}회 · 도구 {ending.tool_calls}회 · 도구 오류 {ending.tool_errors}회
      {ending.cost_krw !== null && ` · ${ending.cost_krw.toFixed(2)}원`}
    </p>
    {data.view === "full" && <Suspects data={data} />}
    <Conditions data={data} />
    {data.policy.length > 0 && <ul>{data.policy.map((p) => <li key={p.rule}>{POLICY[p.rule]} · {passed(p.passed)}</li>)}</ul>}
    {changed && <p>현재 규칙의 결과가 저장 결과와 다릅니다.</p>}
    {recheck && changed === null && <p>저장 결과를 현재 규칙과 비교할 수 없습니다.</p>}
    {data.view === "full" && <details>
      <summary>제출한 답과 도구 기록 보기</summary>
      <p className="small break-all">제출한 답: {data.final_answer ?? "없음"}</p>
      <ol>{data.tools.map((tool) => <li key={tool.seq} className="small break-all">
        기록 {tool.seq} · {tool.name} · 입력 {text(tool.args)}{tool.error && ` · 오류 ${tool.error}`}
        <br />응답 {tool.result ?? "없음"}
        {/* 서버처럼 글자 수로 셈. length 는 이모지를 둘로 셈 */}
        {tool.result !== null && (tool.result_chars ?? 0) > [...tool.result].length && ` … (전체 ${tool.result_chars}자 중 일부)`}
      </li>)}</ol>
    </details>}
  </div>;
}

function Trial({ experimentId, analysisId, trialId, label }: { experimentId: number; analysisId?: number; trialId: number; label: string }) {
  const [data, setData] = useState<TrialExplainResponse | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function toggle() {
    setOpen(!open);
    if (open || data) return;
    setBusy(true);
    setError("");
    try {
      setData(await explainTrial(experimentId, trialId, analysisId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "근거를 불러오지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  return <li className="my-2">
    <div className="row">
      <span>{trialDescription(label)} <span className="small muted">#{trialId}</span></span>
      <Button size="sm" variant="outline" className="ml-auto" aria-expanded={open} disabled={busy} onClick={toggle}
        aria-label={`시행 ${trialId} 근거 ${open ? "접기" : "보기"}`}>{open ? "접기" : "근거 보기"}</Button>
    </div>
    {open && (busy ? <p role="status">근거를 불러오고 있습니다.</p> : error ? <p role="alert">{error}</p> : data && <Evidence data={data} />)}
  </li>;
}

/** 리포트 근거에 적힌 시행(후보·실패 유형마다 첫 번째)의 실패 근거. 어디까지 보이는지는 서버가 정합니다. */
export function TrialEvidence({ experimentId, analysisId, evidence }: {
  experimentId: number; analysisId?: number; evidence: { trial_id?: unknown; text?: unknown }[];
}) {
  const trials = evidence.flatMap((e) => typeof e.trial_id === "number" ? [{ id: e.trial_id, label: String(e.text) }] : []);
  if (!trials.length) return null;
  return <section className="mt-4">
    <h2>통과하지 못한 시행 살펴보기</h2>
    <p className="small muted">후보와 실패 유형마다 첫 번째 시행만 나옵니다.</p>
    <ul>{trials.map((t, index) => <Trial key={`${experimentId}-${analysisId}-${t.id}-${index}`} experimentId={experimentId} analysisId={analysisId} trialId={t.id} label={t.label} />)}</ul>
  </section>;
}
