"use client";

import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { askSlotBot, type SlotBotAnswer } from "../api";
import { PilotChat } from "./pilot-chat";

export function ChatPanel({ experimentId, children, storageOwner, floating = false, authorize }: { experimentId?: number; children?: ReactNode; storageOwner?: string; floating?: boolean; authorize?: () => Promise<boolean> }) {
  const id = useId();
  const storageKey = `slotbot.thread.${storageOwner ?? "legacy"}.${experimentId ?? "general"}`;
  const [threadId, setThreadId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<{ question: string; answer: SlotBotAnswer }[]>([]);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const log = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const retry = useRef<{ scope: string; id: string } | null>(null);

  useEffect(() => {
    try { setThreadId(sessionStorage.getItem(storageKey)); } catch { /* Storage may be disabled. */ }
    setReady(true);
  }, [storageKey]);
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [turns, busy, error]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy || !ready) return;
    const scope = JSON.stringify([threadId, experimentId, question]);
    if (retry.current?.scope !== scope) retry.current = { scope, id: crypto.randomUUID().replaceAll("-", "") };
    const requestId = retry.current.id;
    setBusy(true);
    setError("");
    try {
      if (authorize && !await authorize()) throw new Error("로그인 상태가 변경됐어요. 다시 로그인해 주세요.");
      const answer = await askSlotBot(question, threadId, experimentId, requestId);
      retry.current = null;
      setThreadId(answer.thread_id);
      try { sessionStorage.setItem(storageKey, answer.thread_id); } catch { /* Continue in memory. */ }
      setTurns((previous) => [...previous, { question, answer }]);
      setText("");
    } catch (error) {
      setError(`${(error as Error).message} 동일한 질문으로 다시 시도해 주세요. 완료 여부를 확인할 수 없다면 담당자에게 문의해 주세요.`);
    } finally {
      setBusy(false);
    }
  }

  return <section className={floating ? "global-slotbot-panel" : "card mt-4"} aria-labelledby={`${id}-title`}>
    <h2 className={floating ? "sr-only" : undefined} id={`${id}-title`}>SlotBot</h2>
    <div ref={log} className={floating ? "log" : undefined} role="log" aria-label="SlotBot 대화" aria-live="polite">
      {floating && !turns.length && <p className="m b">안녕하세요! SlotBot이에요. 이용 방법이나 실험 결과에 대해 물어보세요.</p>}
      {turns.map(({ question, answer }, index) => <article key={index} className="mt-4">
        <p className={floating ? "m u" : undefined}><strong>{question}</strong></p>
        <div className={floating ? "m b global-slotbot-answer" : undefined}>
        {answer.message && <p>{answer.message}</p>}
        {answer.sections.map((section) => {
          if (section.kind === "experiments" && section.data) {
            const { experiments, limit, locked_count = 0 } = section.data;
            const labels: Record<string, string> = { draft: "초안", locked: "확정", running: "실행 중", stopped: "중단", done: "완료", failed: "실패" };
            return <div key="experiments">
              <p>내 최근 실험 (최대 {limit}개)</p>
              {experiments.length ? <ul>{experiments.map((item) => <li key={item.experiment_id}>
                <a href={`/?experiment=${item.experiment_id}`}>실험 #{item.experiment_id}</a> · {labels[item.status] ?? item.status} · {new Date(item.created_at).toLocaleString("ko-KR")}
              </li>)}</ul> : <p>{locked_count ? "조회 가능한 실험이 없어요." : "등록된 실험이 없어요."}</p>}
                {locked_count > 0 && <p>조회 기간이 지난 실험 {locked_count}건은 Plus 구독 후 확인할 수 있어요.</p>}
            </div>;
          }
          if (section.kind === "status" && section.data) {
            const status = section.data;
            const processed = status.trials.finished + status.trials.error + status.trials.cancelled;
            return <p key="status">실험 상태 {status.status} · 처리 {processed} / {status.trials_total}회
              {status.stop_reason && ` · 중단 사유 ${status.stop_reason}`}</p>;
          }
          if (section.kind === "prep") return section.handoff
            ? <PilotChat key={section.handoff.id} handoff={section.handoff} sourceThreadId={answer.thread_id} />
            : <p key="prep">실험 준비에서 비교 목표와 계획을 정할 수 있어요.</p>;
          if (section.kind === "guide") {
            const guide = section.data;
            if (!guide?.found) return <p key="guide">{guide?.lines?.[0] ?? "현재 사용법에 인용할 문서를 찾을 수 없어요."}</p>;
            return <div key="guide">
              <p className="muted">SlotAgent 사용자 매뉴얼 참고 답변 (검토용)</p>
              {guide.answer && <p style={{ whiteSpace: "pre-wrap" }}>{guide.answer}</p>}
              {guide.generation_status === "generated" && guide.answer_citations?.map((source, i) =>
                <details key={i} className="mt-2">
                  <summary>출처 · {source.heading} · 매뉴얼 v{source.document_version}</summary>
                  <p style={{ whiteSpace: "pre-wrap" }}>{source.quote}</p>
                </details>
              )}
              {guide.generation_status === "extractive" && <p className="muted">자연어 답변을 생성하지 못해 매뉴얼 원문을 보여 드려요.</p>}
              {!guide.answer && guide.lines.map((line, i) => <div key={i} className="mt-2">
                <p style={{ whiteSpace: "pre-wrap" }}>{line}</p>
                {guide.citations[i] && <p className="muted">출처 · {guide.citations[i].heading} · 매뉴얼 v{guide.citations[i].document_version}</p>}
              </div>)}
            </div>;
          }
          if (section.kind !== "result" || !section.data) return null;
          const result = section.data;
          if ("message" in result) return <p key="result">{result.message}</p>;
          return <div key="result">
            <p><strong>판정</strong> {result.verdict ?? "리포트에 종합 판정이 없어요."}</p>
            <h3>근거 수치</h3>
            {result.metrics.length ? <ul>{result.metrics.map((line, i) => <li key={i}>{line}</li>)}</ul>
              : <p>해당 질문의 비교 수치가 저장되어 있지 않아요.</p>}
            {result.notes.map((note) => <p key={note}>{note}</p>)}
            <h3>실행 기록</h3>
            {result.trials.length === 0 && <p>확인할 수 있는 채점 기록이 없어요.</p>}
            {result.trials.map((trial) => <details key={trial.trial_id}>
              <summary>{trial.cited ? "리포트 근거" : "실행 사례"} · 과제 #{trial.task_id} · 시행 #{trial.trial_id} · 후보 {trial.label} · {trial.success ? "성공" : "실패"}</summary>
              {trial.first_fail_type && <p>첫 실패 유형 {trial.first_fail_type}</p>}
              {trial.cost_krw != null && <p>기록된 시행 비용 {trial.cost_krw}원</p>}
              {trial.tool_sec != null && <p>기록된 도구 사용 시간 {trial.tool_sec}초</p>}
              {trial.steps.length ? <ol>{trial.steps.map((step) => <li key={step.seq}>
                단계 {step.seq} · {step.kind} · {step.name ?? "이름 없음"} · {step.seconds}초{step.failed && <> · 오류 {step.error_code ?? "기록 있음"}</>}
              </li>)}</ol> : <p>저장된 실행 단계가 없어요.</p>}
            </details>)}
            <p className="muted">출처 · 실험 #{result.experiment_id} · 분석 #{result.analysis_id} · 리포트 {result.report_ids.map((id) => `#${id}`).join(", ")}</p>
          </div>;
        })}
        {answer.next_action && <Button variant="outline" asChild><a href={answer.next_action.href}>{answer.next_action.label}</a></Button>}
        </div>
      </article>)}
    </div>
    {busy && <p role="status" className="small muted global-slotbot-status">답변을 조회하고 있어요…</p>}
    {error && <p role="alert" className="global-slotbot-status">{error}</p>}
    <form className={floating ? "cin" : undefined} onSubmit={submit}>
      <label className={floating ? "sr-only" : undefined} htmlFor={`${id}-question`}>SlotBot에게 질문</label>
      <input id={`${id}-question`} value={text} maxLength={500} disabled={busy || !ready} placeholder="궁금한 점을 물어보세요" onChange={(event) => setText(event.target.value)} />
      <Button type="submit" aria-label={busy ? "조회 중" : "질문 보내기"} disabled={busy || !ready || !text.trim()}>{floating ? <Send size={17} /> : busy ? "조회 중…" : "질문 보내기"}</Button>
    </form>
    {children}
  </section>;
}
