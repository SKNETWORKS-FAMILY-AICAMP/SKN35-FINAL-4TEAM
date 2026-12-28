"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type Agent, getRunnerLinkCode, listAgents, setAgentArchived } from "../api";
import { AgentServerDelete } from "./agent-delete";
import { RunnerInstall } from "./runner-install";

/** 러너 PC 에서 칠 명령. 키는 서버로 안 보내고 그 PC 환경 변수로만 읽음. */
function runnerSteps(origin: string, agentId: number) {
  const target = `--base-url ${origin} --profile agent-${agentId}`;   // 에이전트마다 프로필을 나눠 여러 에이전트를 한 PC 에서 써도 안 겹침
  const run = "slotagent-runner";
  return [
    { title: "모델 키 넣기", command: '$env:OPENAI_API_KEY = "내 키"' },
    { title: "로그인 (연결 코드 붙여넣기)", command: `${run} login ${target}` },
    { title: "연결 점검", command: `${run} doctor ${target} --mcp-config <MCP 설정 파일>` },
    { title: "실행", command: `${run} run ${target} --mcp-config <MCP 설정 파일>` },
  ];
}

function CopyLine({ label, text }: { label: string; text: string }) {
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

/** 내 계정의 에이전트 목록. 보관하면 등록 개수에서 빠지고, 돌던 비교와 기록은 그대로입니다. */
export function AgentList({ subscribed }: { subscribed: boolean }) {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [link, setLink] = useState<{ agentId: number; code: string; expiresAt: string } | null>(null);

  const [failed, setFailed] = useState(false);
  const [round, setRound] = useState(0);
  useEffect(() => {
    let active = true;
    listAgents().then((value) => { if (active) { setAgents(value); setFailed(false); setError(""); } })
      .catch(() => { if (active) { setFailed(true); setError("에이전트 목록을 불러오지 못했어요."); } });
    return () => { active = false; };
  }, [round]);

  async function change(agent: Agent) {
    setBusy(true);
    setError("");
    try {
      await setAgentArchived(agent.agent_id, !agent.archived);
      setAgents(await listAgents());
    } catch (err) {
      setError(err instanceof Error ? err.message : "요청을 처리하지 못했어요.");
    } finally {
      setBusy(false);
    }
  }

  async function linkCode(agent: Agent) {
    setBusy(true);
    setError("");
    try {
      const res = await getRunnerLinkCode(agent.agent_id);
      setLink({ agentId: agent.agent_id, code: res.connection_code, expiresAt: res.expires_at });
    } catch (err) {
      setError(err instanceof Error ? err.message : "연결 코드를 받지 못했어요.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-label="내 에이전트">
      <h2>내 에이전트</h2>
      <p className="small muted">삭제하면 되돌릴 수 없어요. 지난 비교 결과는 조회 기한까지 남아요. 예전에 보관한 에이전트는 등록 개수에 여유가 있으면 되돌릴 수 있어요(Free 요금제는 3개까지).</p>
      {error && <div role="alert" className="banner my-2">{error}{failed && <Button variant="outline" size="sm" onClick={() => { setError(""); setRound((n) => n + 1); }}>다시 불러오기</Button>}</div>}
      {!agents && !error && <p role="status" className="muted">불러오고 있어요.</p>}
      {agents?.length === 0 && <p>등록한 에이전트가 없어요.</p>}
      <ul>
        {agents?.map((agent) => (
          <li key={agent.agent_id} className="row my-2">
            <span>{agent.name} <span className="small muted">#{agent.agent_id}{agent.archived && " · 보관됨"}</span></span>
            {subscribed && agent.runner && !agent.cli && !agent.archived && (
              <Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => linkCode(agent)}
                aria-label={`${agent.name} #${agent.agent_id} 러너 연결 코드 받기`}>
                연결 코드 받기
              </Button>
            )}
            {!(subscribed && agent.runner && !agent.cli && !agent.archived) && <span className="ml-auto" />}
            {agent.archived && <Button size="sm" variant="outline" disabled={busy}
              onClick={() => change(agent)}
              aria-label={`${agent.name} #${agent.agent_id} 되돌리기`}>
              되돌리기
            </Button>}
            <AgentServerDelete name={agent.name} serverAgentId={agent.agent_id} onDeleted={() => setAgents((prev) => prev && prev.filter((a) => a.agent_id !== agent.agent_id))} />
          </li>
        ))}
      </ul>
      {link && (
        <div key={link.code} role="status" className="friendly-details">
          <p><b>연결 코드</b> <span className="small muted">#{link.agentId} · 한 번만 · {new Date(link.expiresAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}까지</span></p>
          <CopyLine label="연결 코드" text={link.code} />
          <RunnerInstall />
          <p>러너 PC 의 PowerShell 한 창에서 차례로 실행하세요. <code>내 키</code>와 <code>&lt;MCP 설정 파일&gt;</code>은 내 것으로 바꾸세요.</p>
          <ol>
            {runnerSteps(window.location.origin, link.agentId).map((step, i) => (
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
        </div>
      )}
    </section>
  );
}
