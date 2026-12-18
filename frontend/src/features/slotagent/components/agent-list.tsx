"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type Agent, listAgents, setAgentArchived } from "../api";

/** 내 계정의 에이전트 목록. 보관하면 등록 개수에서 빠지고, 돌던 실험과 기록은 그대로입니다. */
export function AgentList() {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    listAgents().then((value) => { if (active) setAgents(value); })
      .catch(() => { if (active) setError("에이전트 목록을 불러오지 못했어요."); });
    return () => { active = false; };
  }, []);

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

  return (
    <section className="card" aria-label="내 에이전트">
      <h2>내 에이전트</h2>
      <p className="small muted">보관하면 새 실험에 쓸 수 없어요. 지난 실험과 결과는 그대로 남고, 자리가 있으면 되돌릴 수 있어요.</p>
      {error && <p role="alert" className="banner my-2">{error}</p>}
      {!agents && !error && <p role="status" className="muted">불러오고 있어요.</p>}
      {agents?.length === 0 && <p>등록한 에이전트가 없어요.</p>}
      <ul>
        {agents?.map((agent) => (
          <li key={agent.agent_id} className="row my-2">
            <span>{agent.name} <span className="small muted">#{agent.agent_id}{agent.archived && " · 보관됨"}</span></span>
            <Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => change(agent)}
              aria-label={`${agent.name} #${agent.agent_id} ${agent.archived ? "되돌리기" : "보관하기"}`}>
              {agent.archived ? "되돌리기" : "보관하기"}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
