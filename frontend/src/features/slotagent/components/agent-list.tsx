"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type Agent, getRunnerLinkCode, listAgents, setAgentArchived } from "../api";
import { AgentServerDelete } from "./agent-delete";
import { CopyLine, RunnerSteps } from "./runner-connect";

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
      .catch(() => { if (active) { setFailed(true); setError("에이전트 목록을 불러오지 못했습니다."); } });
    return () => { active = false; };
  }, [round]);

  async function change(agent: Agent) {
    setBusy(true);
    setError("");
    try {
      await setAgentArchived(agent.agent_id, !agent.archived);
      setAgents(await listAgents());
    } catch (err) {
      setError(err instanceof Error ? err.message : "요청을 처리하지 못했습니다.");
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
      setError(err instanceof Error ? err.message : "연결 코드를 받지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" aria-label="내 에이전트">
      <h2>내 에이전트</h2>
      <p className="small muted">삭제하면 되돌릴 수 없습니다. 지난 비교 결과는 조회 기한까지 남습니다. 예전에 보관한 에이전트는 등록 개수에 여유가 있으면 되돌릴 수 있습니다(Free 요금제는 3개까지).</p>
      {error && <div role="alert" className="banner my-2">{error}{failed && <Button variant="outline" size="sm" onClick={() => { setError(""); setRound((n) => n + 1); }}>다시 불러오기</Button>}</div>}
      {!agents && !error && <p role="status" className="muted">불러오고 있습니다.</p>}
      {agents?.length === 0 && <p>등록한 에이전트가 없습니다.</p>}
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
          <RunnerSteps agentId={link.agentId} providers={[agents?.find((a) => a.agent_id === link.agentId)?.model_provider ?? ""]} servers={agents?.find((a) => a.agent_id === link.agentId)?.mcp_servers ?? []} code={<>
            <p><b>연결 코드</b> <span className="small muted">#{link.agentId} · 한 번만 · {new Date(link.expiresAt).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}까지</span></p>
            <CopyLine label="연결 코드" text={link.code} />
          </>} />
        </div>
      )}
    </section>
  );
}
