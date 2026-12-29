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
export const KEYS: Record<string, { company: string; name: string; url: string }> = {
  openai: { company: "OpenAI", name: "OPENAI_API_KEY", url: "https://platform.openai.com/api-keys" },
  anthropic: { company: "Anthropic", name: "ANTHROPIC_API_KEY", url: "https://console.anthropic.com/settings/keys" },
  google: { company: "Google", name: "GEMINI_API_KEY", url: "https://aistudio.google.com/apikey" },
  deepseek: { company: "DeepSeek", name: "DEEPSEEK_API_KEY", url: "https://platform.deepseek.com/api_keys" },
};

// 러너가 찾아보는 자리 (scripts/eng_find_mcp.py app_files)
const MCP_FILES = [
  { app: "Claude Desktop", open: "설정 → 개발자 → 구성 편집을 누르면 파일이 있는 폴더가 열립니다.", path: "$env:APPDATA\\Claude\\claude_desktop_config.json" },
  { app: "Cursor", open: "설정의 MCP 메뉴에서도 열 수 있습니다.", path: "$HOME\\.cursor\\mcp.json" },
  { app: "Windsurf", open: "", path: "$HOME\\.codeium\\windsurf\\mcp_config.json" },
  { app: "Claude Code", open: "claude mcp add에 --scope user를 붙여 넣은 서버만 찾습니다. 프로젝트 폴더의 .mcp.json을 쓰면 그 폴더에서 러너를 켜십시오.", path: "$HOME\\.claude.json" },
];

/** 가장 많이 막히는 곳: 도구 서버(MCP) 설정 파일이 무엇이고 어디 있는지, 없으면 어떻게 만드는지 */
function McpGuide({ servers }: { servers: string[] }) {
  const names = servers.map((name, i) => <span key={name}>{i > 0 && ", "}<code>{name}</code></span>);
  const sample = JSON.stringify({ mcpServers: Object.fromEntries(servers.map((name) => [name, { command: "실행할 프로그램", args: ["뒤에 붙는 값"] }])) }, null, 2);
  return <>
    <p>내 에이전트가 쓰는 <b>도구 서버를 켜는 방법</b>을 적은 JSON 파일입니다. 이 에이전트에 필요한 도구 서버는 {names}입니다. 에이전트를 등록할 때 적은 이름입니다.</p>
    <p>Claude Desktop·Cursor·Windsurf·Claude Code에 같은 이름의 도구 서버를 연결해 두었다면 <b>할 일이 없습니다.</b> 러너가 그 파일을 찾습니다. <code>MCP 설정 파일을 찾지 못했습니다</code>가 나올 때만 아래를 보십시오.</p>
    <details className="my-2">
      <summary>설정 파일이 어디 있는지 모르겠습니다</summary>
      <p>쓰는 앱의 명령을 PowerShell에 붙여 넣으면 메모장으로 열립니다. 파일이 없다고 나오면 그 앱에는 도구 서버를 연결한 적이 없는 것입니다.</p>
      <ul>{MCP_FILES.map((f) => <li key={f.app} className="my-2"><b>{f.app}</b>{f.open && <span className="muted"> {f.open}</span>}
        <CopyLine label={`${f.app} 설정 파일 여는 명령`} text={`notepad "${f.path}"`} /></li>)}</ul>
      <p>열린 파일의 <code>mcpServers</code> 안에 {names}이(가) 있어야 합니다. 같은 도구인데 이름만 다르면 아래처럼 새 파일을 만들고 이름을 맞추십시오. 앱의 원래 파일은 고치지 않아도 됩니다.</p>
    </details>
    <details className="my-2">
      <summary>설정 파일이 없습니다. 새로 만들겠습니다</summary>
      <ol className="list-decimal pl-5">
        <li>메모장을 열고 아래 내용을 붙여 넣으십시오.<CopyLine label="설정 파일 예시" text={sample} /></li>
        <li><code>command</code>와 <code>args</code>를 내 도구 서버의 값으로 바꾸십시오. 그 도구 서버의 설명서(README)에서 <code>mcpServers</code>라고 적힌 예시를 찾으면 그대로 옮길 수 있습니다. 서버 이름은 바꾸지 마십시오.</li>
        <li>다른 이름으로 저장을 누르고, 파일 형식을 <b>모든 파일</b>로 바꾼 뒤 바탕 화면에 <code>servers.json</code>으로 저장하십시오.</li>
        <li>러너가 파일을 물어보면 <code>servers.json</code>을 PowerShell 창에 끌어다 놓고 Enter를 누르십시오. 다음부터는 기억합니다.</li>
      </ol>
      <p>회사에서 만든 에이전트라면 만든 사람에게 &quot;MCP 설정 파일&quot;을 달라고 하면 됩니다.</p>
    </details>
    <details className="my-2">
      <summary>설정 파일에 비밀 키가 적혀 있습니다</summary>
      <p>러너는 키가 그대로 적힌 파일을 받지 않습니다(<code>MCP_IMPORT_ENV_REFERENCE</code>). 새 파일을 만들어 키 자리에 이름만 적으십시오. 예: <code>{'"GITHUB_TOKEN": "${env:GITHUB_TOKEN}"'}</code></p>
      <p>그다음 러너를 켜기 전에 같은 PowerShell 창에서 키를 넣으십시오. 이름은 내 파일에 맞게 바꾸십시오.</p>
      <CopyLine label="도구 키 넣는 명령" text={'$env:GITHUB_TOKEN = Read-Host "GITHUB_TOKEN"'} />
    </details>
  </>;
}

/** 러너 PC 에서 할 일: 설치 → 켜기. 연결 코드·모델 키·설정 파일은 start 명령이 필요할 때 물어봄(scripts/eng_runner_start.py). 키는 서버로 안 보냄.
 *  code = 연결 코드를 보여 주는 칸. providers = 이 비교에서 쓰는 모델 회사들, servers = 도구 서버 이름들(러너가 이 이름으로 설정 파일을 찾음) */
export function RunnerSteps({ agentId, providers, servers, code }: { agentId: number; providers: string[]; servers: string[]; code: ReactNode }) {
  const keys = providers.filter((p) => KEYS[p]), names = keys.map((p) => KEYS[p].company).join("·");
  const command = [`slotagent-runner start --base-url ${window.location.origin} --profile agent-${agentId}`,   // 에이전트마다 프로필을 나눠 여러 에이전트를 한 PC 에서 써도 안 겹침
    ...keys.map((p) => `--provider ${p}`),
    ...servers.map((name) => `--mcp-server ${/^[A-Za-z0-9._-]+$/.test(name) ? name : `'${name.replaceAll("'", "''")}'`}`)].join(" ");
  return <>
    <ol>
      <li className="mt-3"><b>1. 러너 설치하기 (처음 한 번)</b><RunnerInstall /></li>
      <li className="mt-4">
        <b>2. 러너 켜기</b>
        <p className="small muted">새로 연 PowerShell 창에 아래 명령을 붙여 넣고 Enter를 누르십시오. 러너가 필요한 것을 차례로 물어봅니다. 이미 아는 것은 묻지 않습니다.</p>
        <CopyLine label="러너 켜는 명령" text={command} />
        <ol className="my-3 list-[upper-alpha] pl-5">
          <li className="my-3"><b>연결 코드</b> <span className="small muted">처음 한 번</span>
            <p>이 PC를 내 에이전트와 이어 주는 일회용 코드입니다. 아래에서 받아 붙여 넣고 Enter를 누르십시오. 붙여 넣은 글자는 보이지 않는 것이 정상입니다.</p>
            {code}</li>
          <li className="my-3"><b>모델 키</b> <span className="small muted">러너를 켤 때마다</span>
            <p>에이전트가 모델을 부를 때 쓰는 내 API 키입니다. {Object.values(KEYS).map((k) => k.company).join("·")} 모두 됩니다. {names ? `이 에이전트는 ${names} 모델을 쓰므로 ${names} 키를 물어봅니다.` : "내 에이전트가 쓰는 회사를 고르고 그 회사의 키를 넣으십시오."}</p>
            <p>키가 없으면 여기서 만드십시오: {(keys.length ? keys : Object.keys(KEYS)).map((p) => <a key={p} className="underline mr-2" href={KEYS[p].url} target="_blank" rel="noreferrer">{KEYS[p].company} 키 만들기</a>)}</p>
            <p className="small muted">비용은 이 키의 계정으로 청구됩니다. 키는 이 PC에서만 쓰고 저장하지 않습니다.</p></li>
          {servers.length > 0 && <li className="my-3"><b>도구 서버 설정 파일 (MCP)</b> <span className="small muted">못 찾았을 때만</span><McpGuide servers={servers} /></li>}
        </ol>
        <p><b>준비됐습니다</b>가 나오면 끝입니다. 창을 닫지 말고 켜 두십시오. 비교를 시작할 때마다 저절로 풉니다. 끄려면 Ctrl+C를 누르십시오.</p>
      </li>
    </ol>
    <details className="mt-4">
      <summary>잘 안 될 때</summary>
      <p><b><code>slotagent-runner</code>를 찾을 수 없다고 나옵니다.</b> 설치한 뒤 PowerShell 창을 새로 열지 않은 것입니다. 창을 닫고 다시 여십시오.</p>
      <p><b>사용법만 나오고 끝납니다.</b> 옛 버전입니다. 1번의 설치 명령을 새로 받아 다시 설치하십시오.</p>
      <p><b>연결 코드가 틀렸다고 나옵니다.</b> 코드는 10분 동안 한 번만 쓸 수 있습니다. 새로 받아 같은 명령을 다시 실행하십시오.</p>
      <p><b>준비가 덜 됐다고 나옵니다.</b> 같이 나온 줄의 <code>MCP</code>는 도구 서버 설정, <code>SERVER</code>는 인터넷 연결 문제입니다.</p>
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
    {state.linked && <p className="small muted">전에 러너를 연결한 에이전트입니다. 그 PC에서는 설치와 연결 코드 없이 같은 명령만 다시 치면 됩니다.</p>}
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
