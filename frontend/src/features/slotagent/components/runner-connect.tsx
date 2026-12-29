"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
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

// 러너가 읽는 이름 (backend common/llm.py KEY_NAMES)
export const KEYS: Record<string, { company: string; name: string }> = {
  openai: { company: "OpenAI", name: "OPENAI_API_KEY" }, anthropic: { company: "Anthropic", name: "ANTHROPIC_API_KEY" },
  google: { company: "Google", name: "GEMINI_API_KEY" }, deepseek: { company: "DeepSeek", name: "DEEPSEEK_API_KEY" },
};

/** 러너 PC 에서 차례로 할 일: 설치 → 이 PC 연결 → 키 → 점검 → 실행. 키는 서버로 안 보내고 그 PC 환경 변수로만 읽음.
 *  code = 연결 코드를 보여 주는 칸. providers = 이 비교에서 쓰는 모델 회사들, servers = 도구 서버 이름들(러너가 이 이름으로 설정 파일을 찾음) */
export function RunnerSteps({ agentId, providers, servers, code }: { agentId: number; providers: string[]; servers: string[]; code: ReactNode }) {
  const keys = providers.filter((p) => KEYS[p]), names = keys.map((p) => KEYS[p].company).join("·");
  const target = `--base-url ${window.location.origin} --profile agent-${agentId}`;   // 에이전트마다 프로필을 나눠 여러 에이전트를 한 PC 에서 써도 안 겹침
  const mcp = servers.map((name) => ` --mcp-server ${/^[A-Za-z0-9._-]+$/.test(name) ? name : `'${name.replaceAll("'", "''")}'`}`).join("");
  const steps: { title: string; note: ReactNode; before?: ReactNode; command: string }[] = [
    { title: "이 PC 연결하기 (처음 한 번)", before: code, command: `slotagent-runner login ${target}`,
      note: <>웹 로그인과 다릅니다. 이 PC의 러너를 내 에이전트에 연결하는 단계입니다. 명령을 실행하면 <code>Connection code (hidden):</code>이 나옵니다. 거기에 연결 코드를 붙여 넣고 Enter를 누르십시오. 붙여 넣은 글자는 보이지 않는 것이 정상입니다. <code>PROFILE_EXISTS</code>가 나오면 이미 연결된 PC이니 넘어가십시오.</> },
    { title: names ? `모델 키 넣기 (${names})` : "모델 키 넣기", command: keys.length ? keys.map((p) => `$env:${KEYS[p].name} = Read-Host "${KEYS[p].company} key"`).join("; ") : '$env:OPENAI_API_KEY = Read-Host "key"',
      note: <>명령을 그대로 실행하면 키를 물어봅니다. 붙여 넣고 Enter를 누르십시오. 창을 새로 열 때마다 다시 넣어야 합니다.</> },
    { title: "연결 점검", command: `slotagent-runner doctor ${target}${keys.length === 1 ? ` --provider ${keys[0]}` : ""}${mcp}`,
      note: <>도구 서버를 적은 MCP 설정 파일은 러너가 찾습니다. Claude Desktop·Claude Code·Cursor·Windsurf의 설정과 지금 폴더를 봅니다. 못 찾으면 물어보니, 파일을 PowerShell 창에 끌어다 놓고 Enter를 누르십시오. <code>FAIL</code>이 없으면 다음으로 가십시오.</> },
    { title: "실행 (비교를 시작한 뒤에)", command: `slotagent-runner run ${target}${mcp}`,
      note: <>문제를 다 풀면 저절로 끝납니다. 다음 비교부터는 키를 넣고 이 명령만 다시 실행하면 됩니다.</> },
  ];
  return <>
    <ol>
      <li className="mt-3"><b>1. 러너 설치하기 (처음 한 번)</b><RunnerInstall /></li>
      {steps.map((step, i) => (
        <li key={step.title} className="mt-4">
          <b>{i + 2}. {step.title}</b>
          <p className="small muted">{step.note}</p>
          {step.before}
          <CopyLine label={step.title} text={step.command} />
        </li>
      ))}
    </ol>
    <details className="mt-4">
      <summary>키 이름과 주의할 점</summary>
      <p>{Object.values(KEYS).map((k) => <span key={k.name} className="block">{k.company} <code>{k.name}</code></span>)}</p>
      <p>모델 비용은 이 키의 계정으로 청구됩니다. 키는 웹이나 메신저에 붙이지 마십시오.</p>
      <p>다시 연결하면 지금 러너가 받아 둔 작업은 다른 러너나 다음 실행에서 다시 받게 됩니다.</p>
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
    } catch (e) { setError(e instanceof Error ? e.message : "연결 코드를 받지 못했습니다."); }
    finally { setBusy(false); }
  }
  return <section className="card mb-4" aria-label="러너 연결">
    <h2>{started ? "내 PC의 러너를 기다리고 있습니다" : "이 비교는 내 PC의 러너가 풉니다"}</h2>
    <p role="status">{started ? "아직 문제를 풀고 있지 않습니다. 러너를 켜면 이 화면이 저절로 바뀌고 풀이가 시작됩니다. 기다리는 동안에는 비용이 들지 않습니다."
      : "여기서 러너를 미리 연결해 두고, 아래에서 비교를 시작하십시오. 시작한 다음 연결해도 됩니다."}</p>
    {state.linked && <p className="small muted">전에 러너를 연결한 에이전트입니다. 그 PC에서는 설치와 연결 코드 없이 {state.connection === "cli" ? "같은 명령만" : "모델 키를 넣고 실행 명령만"} 다시 치면 됩니다.</p>}
    {state.connection === "cli"
      ? <Button className="mt-3" asChild><Link href={`/?view=register&method=local&id=${state.agent_id}`} target="_blank">설치하고 연결하기 (새 창)</Link></Button>
      : <details className="friendly-details" open={!state.linked}>
        <summary>러너 설치하고 연결하기</summary>
        <RunnerSteps agentId={state.agent_id} providers={state.providers} servers={state.servers} code={<div className="my-2">
          {link && <><p><b>연결 코드</b> <span className="small muted">한 번만 · {link.until}까지</span></p><CopyLine label="연결 코드" text={link.code} /></>}
          {error && <p role="alert" className="err">{error}</p>}
          <Button size="sm" variant="outline" disabled={busy} onClick={get}>{busy ? "받고 있습니다" : link ? "연결 코드 다시 받기" : "연결 코드 받기"}</Button>
        </div>} />
      </details>}
  </section>;
}
