"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiError, answerChat, startChat, startChatFromResult, type ChatContext, type ChatTurn, type ResultPrepHandoff } from "../api";

type PilotChatProps = { context: ChatContext; handoff?: never; sourceThreadId?: never } |
  { context?: never; handoff: ResultPrepHandoff; sourceThreadId: string };
const priorityLabel: Record<string, string> = {
  cost_per_success: "비용", success_rate: "성공률", latency_p50: "응답 시간",
  cost: "비용", accuracy: "성공률", latency: "응답 시간",
};

export function PilotChat({ context, handoff, sourceThreadId }: PilotChatProps) {
  const [text, setText] = useState(context?.initial_goal ?? "");
  const [turn, setTurn] = useState<ChatTurn | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const retry = useRef<{ scope: string; id: string } | null>(null);
  const pending = turn?.pending;

  async function act(work: () => Promise<ChatTurn>) {
    setBusy(true);
    setError("");
    try { setTurn(await work()); }
    catch (e) {
      if (e instanceof ApiError && e.code === "secret_detected") {
        retry.current = null;
        setText("");
        setError("API 키나 비밀키로 보이는 값이 있어 목표 입력이 차단되었습니다. 키 없이 다시 입력해 주십시오.");
      } else {
        setError(`${(e as Error).message} 승인 처리 여부를 확인할 수 없다면 같은 요청으로 재시도하고, 계속 실패하면 담당자에게 문의해 주십시오.`);
      }
    }
    finally { setBusy(false); }
  }

  const answer = (action: "approve" | "reject") => {
    if (!turn || (pending?.kind !== "goal" && pending?.kind !== "plan")) return;
    void act(() => answerChat(turn.thread_id, pending.kind, action, pending.kind === "plan" ? pending.hash : undefined));
  };

  function beginGoal() {
    if (!context) return;
    const goal = text.trim();
    const scope = JSON.stringify([context, goal]);
    if (retry.current?.scope !== scope) retry.current = { scope, id: crypto.randomUUID().replaceAll("-", "") };
    const requestId = retry.current.id;
    void act(async () => {
      const result = await startChat(context, goal, requestId);
      retry.current = null;
      return result;
    });
  }

  return <section className="card mt-4">
    <h2>SlotBot으로 실험 준비</h2>
    {error && <p role="alert" className="err">{error}</p>}
    {!pending && handoff && <div>
      <p>실험 #{handoff.experiment_id}의 비교 맥락을 이어받습니다.</p>
      {handoff.goal && <p>이전 목표: {handoff.goal}</p>}
      <p>현재 요청: {handoff.request}</p>
      {handoff.priority && <p>우선 기준: {priorityLabel[handoff.priority] ?? handoff.priority}</p>}
      {handoff.candidates.length > 0 && <p>참고 후보: {handoff.candidates.join(", ")}</p>}
      <div className="slotbot-answer-actions"><Button type="button" disabled={busy} onClick={() => void act(() => startChatFromResult(sourceThreadId, handoff.id))}>
        이 기준으로 목표 확인
      </Button></div>
    </div>}
    {!pending && context && <form onSubmit={(event) => { event.preventDefault(); beginGoal(); }}>
      <div className="field"><label htmlFor="pilot-chat-goal">무엇을 비교하고 싶습니까?</label>
        <input id="pilot-chat-goal" value={text} maxLength={500} onChange={(event) => setText(event.target.value)} /></div>
      <div className="slotbot-answer-actions"><Button type="submit" disabled={busy || !text.trim()}>목표 보내기</Button></div>
    </form>}
    <div aria-live="polite">
      {pending?.kind === "goal" && <>
        <p>비교 목표 {pending.goal.text || text}</p>
        {pending.goal.priority && <p>우선 기준: {priorityLabel[pending.goal.priority] ?? pending.goal.priority}</p>}
        {!!pending.goal.focus?.length && <p>비교 기준: {pending.goal.focus.map((axis) => priorityLabel[axis] ?? axis).join(", ")}</p>}
      </>}
      {pending?.kind === "plan" && <>
        {pending.summary.split && <p>평가 문항: {pending.summary.split === "dev" ? "연습 문항" : "최종 평가 문항"}</p>}
        <p>후보 {pending.summary.candidates.map((id) => `#${id}`).join(", ")} · 문항 {pending.summary.n_tasks}개 · 반복 {pending.summary.reps}회 · 총 {pending.summary.trials}회</p>
        {pending.summary.reason && <p>{pending.summary.reason}</p>}
      </>}
      {pending?.kind === "draft" && <p>실험 #{pending.experiment_id} 초안을 저장했습니다.</p>}
      {pending?.kind === "blocked" && <p>대화가 중단되었습니다. ({pending.error.code})</p>}
    </div>
    {(pending?.kind === "goal" || pending?.kind === "plan") && <div className="slotbot-answer-actions gap-2 flex-wrap">
      <Button disabled={busy} onClick={() => answer("approve")}>{pending.kind === "goal" ? "목표 확인" : "계획 승인 및 초안 저장"}</Button>
      <Button variant="outline" disabled={busy} onClick={() => answer("reject")}>취소</Button>
    </div>}
    {pending?.kind === "draft" && <div className="slotbot-answer-actions"><Button asChild><a href={`/?experiment=${pending.experiment_id}`}>실험 실행 화면 열기</a></Button></div>}
    {pending?.kind === "blocked" && <div className="slotbot-answer-actions"><Button variant="outline" onClick={() => setTurn(null)}>새 대화</Button></div>}
  </section>;
}
