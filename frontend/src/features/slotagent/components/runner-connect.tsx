"use client";

import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { getRunnerLinkCode, type RunnerState } from "../api";
import { RunnerInstall } from "./runner-install";

export function CopyLine({ label, text }: { label: string; text: string }) {
  const [state, setState] = useState("복사");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("복사됨");
    } catch {
      setState("복사 실패");
    }
    setTimeout(() => setState("복사"), 2000);
  }
  return (
    <div className="flex items-center gap-2">
      <pre className="small min-w-0 flex-1 overflow-x-auto" tabIndex={0} aria-label={label}>{text}</pre>
      <Button size="sm" variant="outline" className="shrink-0" onClick={copy} aria-label={`${label} ${state}`}>{state}</Button>
    </div>
  );
}

/** 러너 PC 에서 칠 명령. 키는 서버로 안 보내고 그 PC 환경 변수로만 읽음. */
export function RunnerSteps({ agentId }: { agentId: number }) {
  const target = `--base-url ${window.location.origin} --profile agent-${agentId}`;   // 에이전트마다 프로필을 나눠 여러 에이전트를 한 PC 에서 써도 안 겹침
  const steps = [
    { title: "모델 키 넣기", command: '$env:OPENAI_API_KEY = "내 키"' },
    { title: "로그인 (연결 코드 붙여넣기)", command: `slotagent-runner login ${target}` },
    { title: "연결 점검", command: `slotagent-runner doctor ${target} --mcp-config <MCP 설정 파일>` },
    { title: "실행 (비교를 시작한 뒤에)", command: `slotagent-runner run ${target} --mcp-config <MCP 설정 파일>` },
  ];
  return <>
    <p>PowerShell 한 창에서 차례로 실행하세요. <code>내 키</code>와 <code>&lt;MCP 설정 파일&gt;</code>은 내 것으로 바꾸세요. 이미 로그인한 PC라면 2번은 건너뛰어도 돼요.</p>
    <ol>
      {steps.map((step, i) => (
        <li key={step.title} className="mt-3">
          <b className="small">{i + 1}. {step.title}</b>
          <CopyLine label={step.title} text={step.command} />
        </li>
      ))}
    </ol>
    <details className="mt-4">
      <summary>키 이름과 주의할 점</summary>
      <p>OpenAI <code>OPENAI_API_KEY</code><br />Anthropic <code>ANTHROPIC_API_KEY</code><br />
        Google <code>GEMINI_API_KEY</code><br />DeepSeek <code>DEEPSEEK_API_KEY</code></p>
      <p>모델 비용은 이 키의 계정으로 청구돼요. 키는 웹이나 메신저에 붙이지 말고, 창을 새로 열면 다시 넣으세요.</p>
      <p>다시 연결하면 지금 러너가 받아 둔 작업은 다른 러너나 다음 실행에서 다시 받게 돼요.</p>
    </details>
  </>;
}

/** 진행 화면에서 바로 러너를 설치하고 연결한다. 시작 전(draft)에는 미리 준비하라고, 시작한 뒤에는 기다리는 동안 보여 준다. */
export function RunnerConnect({ state, started }: { state: Extract<RunnerState, { connection: string }>; started: boolean }) {
  const [link, setLink] = useState<{ code: string; until: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function get() {
    setBusy(true); setError("");
    try {
      const made = await getRunnerLinkCode(state.agent_id);
      setLink({ code: made.connection_code, until: new Date(made.expires_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) });
    } catch (e) { setError(e instanceof Error ? e.message : "연결 코드를 받지 못했어요."); }
    finally { setBusy(false); }
  }
  return <section className="card mb-4" aria-label="러너 연결">
    <h2>{started ? "내 PC의 러너를 기다리고 있어요" : "이 비교는 내 PC의 러너가 풀어요"}</h2>
    <p role="status">{started ? "아직 문제를 풀고 있지 않아요. 러너를 켜면 이 화면이 저절로 바뀌고 풀이가 시작돼요. 기다리는 동안에는 비용이 들지 않아요."
      : "여기서 러너를 미리 연결해 두고, 아래에서 비교를 시작하세요. 시작한 다음 연결해도 돼요."}</p>
    {state.linked && <p className="small muted">전에 러너를 연결한 에이전트예요. 그 PC에서는 설치와 연결 코드 없이 {state.connection === "cli" ? "같은 명령만" : "모델 키를 넣고 실행 명령만"} 다시 치면 돼요.</p>}
    {state.connection === "cli"
      ? <Button className="mt-3" asChild><Link href={`/?view=register&method=local&id=${state.agent_id}`} target="_blank">설치하고 연결하기 (새 창)</Link></Button>
      : <details className="friendly-details" open={!state.linked}>
        <summary>러너 설치하고 연결하기</summary>
        <RunnerInstall />
        <div className="my-2">
          {link && <><p><b>연결 코드</b> <span className="small muted">한 번만 · {link.until}까지</span></p><CopyLine label="연결 코드" text={link.code} /></>}
          {error && <p role="alert" className="err">{error}</p>}
          <Button size="sm" variant="outline" disabled={busy} onClick={get}>{busy ? "받고 있어요" : link ? "연결 코드 다시 받기" : "연결 코드 받기"}</Button>
        </div>
        <RunnerSteps agentId={state.agent_id} />
      </details>}
  </section>;
}
