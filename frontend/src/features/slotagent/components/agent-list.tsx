"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { type Agent, listAgents, setAgentArchived } from "../api";

/** 내 계정의 에이전트 목록. 보관하면 등록 개수에서 빠지고, 돌던 비교와 기록은 그대로입니다. */
export function AgentList() {
  const [agents, setAgents] = useState<Agent[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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
