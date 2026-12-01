"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { answerChat, startChat, type ChatContext, type ChatTurn } from "../api";

export function PilotChat({ context }: { context: ChatContext }) {
  const [text, setText] = useState("");
  const [turn, setTurn] = useState<ChatTurn | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = turn?.pending;

  async function act(work: () => Promise<ChatTurn>) {
    setBusy(true);
    setError("");
    try { setTurn(await work()); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const answer = (action: "approve" | "reject") => {
    if (!turn || (pending?.kind !== "goal" && pending?.kind !== "plan")) return;
    void act(() => answerChat(turn.thread_id, pending.kind, action, pending.kind === "plan" ? pending.hash : undefined));
  };

  return <section className="card mt-4">
    <h2>SlotBot으로 실험 준비</h2>
    {error && <p role="alert" className="err">{error}</p>}
    {!pending && <form onSubmit={(event) => { event.preventDefault(); void act(() => startChat(context, text.trim())); }}>
      <div className="field"><label htmlFor="pilot-chat-goal">무엇을 비교하고 싶나요?</label>
        <input id="pilot-chat-goal" value={text} maxLength={500} onChange={(event) => setText(event.target.value)} /></div>
      <Button type="submit" disabled={busy || !text.trim()}>목표 보내기</Button>
    </form>}
    <div aria-live="polite">
      {pending?.kind === "goal" && <p>비교 목표 {pending.goal.text || text}</p>}
      {pending?.kind === "plan" && <>
        <p>후보 {pending.summary.candidates.map((id) => `#${id}`).join(", ")} · 문항 {pending.summary.n_tasks}개 · 반복 {pending.summary.reps}회 · 총 {pending.summary.trials}회</p>
        {pending.summary.reason && <p>{pending.summary.reason}</p>}
      </>}
      {pending?.kind === "draft" && <p>실험 #{pending.experiment_id} 초안을 저장했어요.</p>}
      {pending?.kind === "blocked" && <p>대화가 중단됐어요. ({pending.error.code})</p>}
    </div>
    {(pending?.kind === "goal" || pending?.kind === "plan") && <div className="page-actions">
      <Button disabled={busy} onClick={() => answer("approve")}>{pending.kind === "goal" ? "목표 확인" : "계획 승인 및 초안 저장"}</Button>
      <Button variant="outline" disabled={busy} onClick={() => answer("reject")}>취소</Button>
    </div>}
    {pending?.kind === "draft" && <Button asChild><a href={`/?experiment=${pending.experiment_id}`}>실험 실행 화면 열기</a></Button>}
    {pending?.kind === "blocked" && <Button variant="outline" onClick={() => setTurn(null)}>새 대화</Button>}
  </section>;
}
