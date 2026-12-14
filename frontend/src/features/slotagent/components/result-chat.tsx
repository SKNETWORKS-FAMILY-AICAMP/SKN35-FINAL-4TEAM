"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { askResult, type ResultAnswer } from "../api";

export function ResultChat({ experimentId }: { experimentId: number }) {
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<{ question: string; answer: ResultAnswer }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = text.trim();
    if (!question || busy) return;
    setBusy(true);
    setError("");
    try {
      const answer = await askResult(experimentId, question);
      setTurns((previous) => [...previous, { question, answer }]);
      setText("");
    } catch (error) {
      setError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="card mt-4" aria-labelledby="result-chat-title">
    <h2 id="result-chat-title">SlotBot에게 실험 결과 묻기</h2>
    <div role="log" aria-label="실험 결과 대화">
      {turns.map(({ question, answer }, index) => <article key={index} className="mt-4">
        <p><strong>{question}</strong></p>
        {"message" in answer ? <p>{answer.message}</p> : <>
          <p><strong>판정</strong> {answer.verdict ?? "리포트에 종합 판정이 없어요."}</p>
          <h3>근거 수치</h3>
          {answer.metrics.length ? <ul>{answer.metrics.map((line, i) => <li key={i}>{line}</li>)}</ul>
            : <p>해당 질문의 비교 수치가 저장되어 있지 않아요.</p>}
          {answer.notes.map((note) => <p key={note}>{note}</p>)}
          <h3>실행 기록</h3>
          {answer.trials.length === 0 && <p>확인할 수 있는 채점 기록이 없어요.</p>}
          {answer.trials.map((trial) => <details key={trial.trial_id}>
            <summary>{trial.cited ? "리포트 근거" : "실행 사례"} · 과제 #{trial.task_id} · 시행 #{trial.trial_id} · 후보 {trial.label} · {trial.success ? "성공" : "실패"}</summary>
            {trial.first_fail_type && <p>첫 실패 유형 {trial.first_fail_type}</p>}
            {trial.cost_krw != null && <p>기록된 시행 비용 {trial.cost_krw}원</p>}
            {trial.tool_sec != null && <p>기록된 도구 사용 시간 {trial.tool_sec}초</p>}
            {trial.steps.length ? <ol>{trial.steps.map((step) => <li key={step.seq}>
              단계 {step.seq} · {step.kind} · {step.name ?? "이름 없음"} · {step.seconds}초{step.failed && <> · 오류 {step.error_code ?? "기록 있음"}</>}
            </li>)}</ol> : <p>저장된 실행 단계가 없어요.</p>}
          </details>)}
          <p className="muted">출처 · 실험 #{answer.experiment_id} · 분석 #{answer.analysis_id} · 리포트 {answer.report_ids.map((id) => `#${id}`).join(", ")}</p>
        </>}
      </article>)}
    </div>
    {error && <p role="alert">{error}</p>}
    <form onSubmit={submit}>
      <div className="field">
        <label htmlFor="result-question">판정, 비용, 실패 사례 등 궁금한 점</label>
        <input id="result-question" value={text} maxLength={500} disabled={busy} onChange={(event) => setText(event.target.value)} />
      </div>
      <Button type="submit" disabled={busy || !text.trim()}>{busy ? "조회 중…" : "질문 보내기"}</Button>
    </form>
  </section>;
}
