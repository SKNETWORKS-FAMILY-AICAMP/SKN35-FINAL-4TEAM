"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type Agent, getRunnerLinkCode, listAgents, setAgentArchived } from "../api";

/** 러너 PC 에서 칠 명령. 키는 서버로 안 보내고 그 PC 환경 변수로만 읽음. */
export function runnerCommands(origin: string, agentId: number) {
  const profile = `agent-${agentId}`;   // 에이전트마다 프로필을 나눠 여러 에이전트를 한 PC 에서 써도 안 겹침
  return [
    '$env:OPENAI_API_KEY = "내 키"   # 모델 회사에 맞는 이름으로',
    `uv run python -m slotagent.runner login --base-url ${origin} --profile ${profile}`,
    `uv run python -m slotagent.runner doctor --base-url ${origin} --profile ${profile} --mcp-config <MCP 설정 파일>`,
    `uv run python -m slotagent.runner run --base-url ${origin} --profile ${profile} --mcp-config <MCP 설정 파일>`,
  ].join("\n");
}

/** 내 계정의 에이전트 목록. 보관하면 등록 개수에서 빠지고, 돌던 비교와 기록은 그대로입니다. */
export function AgentList() {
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
      <p className="small muted">보관하면 새 비교에 쓸 수 없어요. 지난 비교와 결과는 그대로 남아요. 되돌리려면 등록 개수에 여유가 있어야 해요(Free 요금제는 3개까지).</p>
      {error && <div role="alert" className="banner my-2">{error}{failed && <Button variant="outline" size="sm" onClick={() => { setError(""); setRound((n) => n + 1); }}>다시 불러오기</Button>}</div>}
      {!agents && !error && <p role="status" className="muted">불러오고 있어요.</p>}
      {agents?.length === 0 && <p>등록한 에이전트가 없어요.</p>}
      <ul>
        {agents?.map((agent) => (
          <li key={agent.agent_id} className="row my-2">
            <span>{agent.name} <span className="small muted">#{agent.agent_id}{agent.archived && " · 보관됨"}</span></span>
            {agent.runner && !agent.archived && (
              <Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => linkCode(agent)}
                aria-label={`${agent.name} #${agent.agent_id} 러너 연결 코드 받기`}>
                연결 코드 받기
              </Button>
            )}
            <Button size="sm" variant="outline" className={agent.runner && !agent.archived ? "" : "ml-auto"} disabled={busy}
              onClick={() => change(agent)}
              aria-label={`${agent.name} #${agent.agent_id} ${agent.archived ? "되돌리기" : "보관하기"}`}>
              {agent.archived ? "되돌리기" : "보관하기"}
            </Button>
          </li>
        ))}
      </ul>
      {link && (
        <div role="status" className="banner my-2">
          <p>러너 PC 에서 <code>login</code> 을 실행하고 이 코드를 붙여넣으세요. 한 번만 쓸 수 있고{" "}
            {new Date(link.expiresAt).toLocaleTimeString()} 까지예요 (#{link.agentId}).</p>
          <p><code>{link.code}</code></p>
          <p className="small">러너 PC 의 PowerShell 한 창에서 차례로 실행하세요. 모델 키는 내 키를 이 창에만 넣고, 웹이나 메신저에는 붙이지 마세요.</p>
          <pre className="small">{runnerCommands(window.location.origin, link.agentId)}</pre>
          <p className="small muted">키 이름은 에이전트의 모델 회사에 맞춰요: openai <code>OPENAI_API_KEY</code> · anthropic{" "}
            <code>ANTHROPIC_API_KEY</code> · google <code>GEMINI_API_KEY</code> · deepseek <code>DEEPSEEK_API_KEY</code>.
            모델 호출은 러너 PC 에서 일어나 비용은 그 키의 계정으로 청구돼요. 창을 새로 열면 키를 다시 넣어야 해요.</p>
          <p className="small muted">다시 연결하면 지금 러너가 받아 둔 작업은 다른 러너나 다음 실행에서 다시 받게 돼요.</p>
        </div>
      )}
    </section>
  );
}
