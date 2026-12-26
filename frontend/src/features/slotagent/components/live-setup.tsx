"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { ListCandidatesResponse, PlanProposalRequest, PlanProposalResponse, RegisterAgentResponse } from "@/types/contracts";
import { ApiError, autoCandidates, createExperiment, listCandidates, listOpponents, proposePlan, registerAgent, registerCandidate, type Opponent } from "../api";
import { getAccount } from "../auth";
import { usePublishSlotBotSetup } from "./slotbot-setup-context";

// 실제 API 로 등록 → 후보 → 계획 제안 → 초안. 입력은 계약 모양 JSON 그대로 (검사는 백엔드가 함).
function parse(text: string): unknown {
  try { return JSON.parse(text); } catch { throw new Error("JSON 형식이 올바르지 않아요."); }
}

export function LiveSetup() {
  const [agentJson, setAgentJson] = useState("");
  const [agent, setAgent] = useState<RegisterAgentResponse | null>(null);
  const [slotId, setSlotId] = useState<number | null>(null);
  const [candidateJson, setCandidateJson] = useState("");
  const [extra, setExtra] = useState<number[]>([]);
  const [packId, setPackId] = useState("");
  const [request, setRequest] = useState<PlanProposalRequest | null>(null);
  const [proposal, setProposal] = useState<PlanProposalResponse | null>(null);
  const [experimentId, setExperimentId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [candidateList, setCandidateList] = useState<ListCandidatesResponse | null>(null);
  const [candidateError, setCandidateError] = useState("");
  const [practice, setPractice] = useState(false);
  const [smoke, setSmoke] = useState(false);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [registered, setRegistered] = useState<{ version: number; slot: number } | null>(null);
  const [opponents, setOpponents] = useState<{ slot: number; list: Opponent[] } | null>(null);
  const [opponentError, setOpponentError] = useState("");
  const [opponent, setOpponent] = useState<Opponent | null>(null);
  // 다른 사용자의 에이전트·외부 CLI 에이전트와의 정식 비교는 Plus 전용(dev 464eb629). 로그인 없는 로컬 모드는 막지 않는다
  const [externalAllowed, setExternalAllowed] = useState(false);
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const candidateCount = extra.length;

  useEffect(() => {
    let current = true;
    const refresh = () => getAccount().then(({ options, me }) => {
      if (current) setExternalAllowed(!options.providers.length || me?.plan === "subscription");
    }).catch(() => { if (current) setExternalAllowed(false); });
    void refresh();
    window.addEventListener("focus", refresh);
    return () => { current = false; window.removeEventListener("focus", refresh); };
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const version = Number(params.get("version")), slot = Number(params.get("slot"));
    if (Number.isSafeInteger(version) && version > 0 && Number.isSafeInteger(slot) && slot > 0) {
      setRegistered({ version, slot });
      setSlotId(slot);
    }
  }, []);

  useEffect(() => {
    if (slotId === null) return;
    let current = true;
    listCandidates(slotId).then(
      (result) => { if (current) { setCandidateList(result); setCandidateError(""); } },
      (reason: Error) => { if (current) setCandidateError(reason.message); },
    );
    return () => { current = false; };
  }, [slotId, candidateCount]);
  const carriedBaseline = registered && candidateList?.slot_id === registered.slot
    ? candidateList.candidates.find((candidate) => candidate.is_baseline) : undefined;
  const slot = agent?.slots.find((s) => s.slot_id === slotId) ??
    (registered && carriedBaseline ? { slot_id: registered.slot, baseline_candidate_id: carriedBaseline.candidate_id } : null);
  const versionId = agent?.agent_version_id ?? registered?.version;
  usePublishSlotBotSetup(!smoke && versionId && slot && extra.length > 0 && Number.isSafeInteger(Number(packId)) && Number(packId) > 0
    ? { agent_version_id: versionId, slot_id: slot.slot_id, pack_version_id: Number(packId), split: practice ? "dev" : "held" } : null);
  // "에이전트 전체" 자리면 도구 후보 대신 겨룰 상대 에이전트를 고른다
  const agentSlot = agent?.slots.find((s) => s.slot_id === slotId);
  const wholeAgent = agentSlot ? agentSlot.service === null : carriedBaseline?.component_kind === "whole_agent";
  const opponentList = opponents && opponents.slot === slotId ? opponents.list : null;
  // 다른 사용자의 에이전트는 Plus 만 고를 수 있어서, 고를 수 있는 것만 센다(비면 '아직 없어요' 안내)
  const shownOpponents = (opponentList ?? []).filter((item) => item.own || externalAllowed);

  useEffect(() => {
    if (!wholeAgent || slotId === null) return;
    let current = true;
    setOpponentError("");
    listOpponents(slotId).then(
      (list) => { if (current) setOpponents({ slot: slotId, list }); },
      (reason: Error) => { if (current) setOpponentError(reason.message); },
    );
    return () => { current = false; };
  }, [wholeAgent, slotId, externalAllowed]);
  const saved = candidateList && candidateList.slot_id === slotId ? candidateList.candidates.filter((candidate) => !candidate.is_baseline) : [];
  const restrictedSelection = !externalAllowed && saved.some((c) => c.requires_subscription && extra.includes(c.candidate_id));
  let rawExternal = false;
  try { const spec = JSON.parse(candidateJson)?.component_spec; rawExternal = spec?.run_by === "cli" && spec?.kind === "whole_agent"; } catch { /* 형식 오류는 추가할 때 알려 준다 */ }
  const estimates = candidateList && candidateList.slot_id === slotId
    ? candidateList.candidates.filter((candidate) => candidate.is_baseline || extra.includes(candidate.candidate_id))
    : [];
  const cost = (range: number[] | null) => range
    ? [...new Set(range.map((value) => value.toLocaleString("ko-KR", { maximumFractionDigits: 4 })))].join("~") + "원"
    : "실측 전";

  async function act(work: () => Promise<void>) {
    setError(""); setSubscriptionRequired(false); setBusy(true);
    try { await work(); } catch (e) {
      setError((e as Error).message);
      if (e instanceof ApiError && e.code === "subscription_required") { setSubscriptionRequired(true); setExternalAllowed(false); }
    } finally { setBusy(false); }
  }
  const register = () => act(async () => {
    const saved = await registerAgent(parse(agentJson) as never);
    setRegistered(null);
    setAgent(saved); setSlotId(saved.slots.find((s) => s.comparable)?.slot_id ?? null);
    setExtra([]); setSkipped([]); setProposal(null); setExperimentId(null);
  });
  const addCandidate = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주세요.");
    const { candidate_id } = await registerCandidate(slot.slot_id, parse(candidateJson) as never);
    setExtra((prev) => [...prev, candidate_id]); setCandidateJson(""); setProposal(null);
  });
  const packNumber = () => {
    const pack = Number(packId);
    if (!Number.isSafeInteger(pack) || pack < 1) throw new Error("평가팩 버전 번호를 입력해 주세요.");
    return pack;
  };
  const makeCandidates = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주세요.");
    const made = await autoCandidates(slot.slot_id, packNumber());
    setExtra(made.candidates.map((candidate) => candidate.candidate_id)); setSkipped(made.skipped);
    setProposal(null); setExperimentId(null);
    setCandidateList(await listCandidates(slot.slot_id));
  });
  // 상대를 후보로 등록. 같은 상대를 다시 고르면 요청과 키가 같아 서버가 전에 만든 후보 번호를 그대로 준다
  // 고른 것은 바로 표시하고, 등록에 실패하면 전에 고른 상대로 되돌린다
  const pickOpponent = (picked: Opponent) => {
    if (!picked.own && !externalAllowed) return;
    const before = { opponent, extra };
    setOpponent(picked); setExtra([]); setProposal(null); setExperimentId(null);
    return act(async () => {
      try {
        if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주세요.");
        const id = picked.agent_version_id;
        const { candidate_id } = await registerCandidate(slot.slot_id, {
          label: `V${id}`, name: picked.name, idempotency_key: `opponent-${slot.slot_id}-${id}`,
          component_spec: { schema_version: 1, kind: "whole_agent", run_by: "engine", agent_version_id: id },
        } as never);
        setExtra([candidate_id]);
        setCandidateList(await listCandidates(slot.slot_id));
      } catch (e) {
        setOpponent(before.opponent); setExtra(before.extra);
        throw e;
      }
    });
  };
  function toggleCandidate(id: number) {
    setExtra((prev) => prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]);
    setProposal(null); setExperimentId(null);
  }
  const propose = () => act(async () => {
    if (!versionId || !slot) throw new Error("에이전트와 바꿔 볼 부분을 먼저 정해 주세요.");
    const req = { agent_version_id: versionId, slot_id: slot.slot_id, pack_version_id: packNumber(),
      candidate_ids: [slot.baseline_candidate_id, ...extra], ...(practice && { split: "dev", ...(smoke && { reps: 1 }) }) } as PlanProposalRequest;
    const proposed = await proposePlan(req);
    // An explicit practice-only edited plan, not a statistically powered evaluation.
    const reduced = practice && smoke;
    setProposal(reduced ? { ...proposed, plan: { ...proposed.plan, tasks: [{ ...proposed.plan.tasks[0], batch_no: 1 }] },
      prereg: { ...proposed.prereg, max_env_retries: 0 },
      n_templates: 1, n_tasks: 1, trials: req.candidate_ids.length,
      warnings: ["연동 확인용 1문항·1회 계획입니다. 후보 채택 여부나 일반 성능 판단에 사용하지 마세요."] } : proposed);
    setRequest(req); setExperimentId(null);
  });
  const create = () => act(async () => {
    if (!proposal || !request) return;
    const { experiment_id } = await createExperiment({
      agent_version_id: request.agent_version_id, slot_id: request.slot_id, pack_version_id: request.pack_version_id,
      candidates: request.candidate_ids, reps: proposal.reps, prereg: proposal.prereg, plan: proposal.plan,
      proposal: { request, as_of: proposal.as_of },
    } as never);
    setExperimentId(experiment_id);
  });

  const plusOnly = (text: string) => <p className="banner">{text} <a href="/pricing">Plus 구독 안내</a></p>;
  const jsonField = <details className="mt-4"><summary>직접 만든 후보 넣기 (JSON)</summary>
    <div className="field"><label htmlFor="candidate-json">후보 요청 (register_candidate_request)</label><textarea id="candidate-json" rows={6} value={candidateJson} onChange={(e) => setCandidateJson(e.target.value)} placeholder='{"label": "B", "name": "...", "component_spec": {...}}' /></div>
    {rawExternal && !externalAllowed && plusOnly("외부 CLI 에이전트 평가는 Plus 전용이에요.")}
    <Button onClick={addCandidate} disabled={busy || !candidateJson.trim() || extra.length >= 2 || (rawExternal && !externalAllowed)}>후보 추가</Button>
  </details>;
  const packField = <div className="field"><label htmlFor="pack">평가팩 버전 번호 (잠긴 팩)</label><input id="pack" type="number" min={1} value={packId} aria-describedby="pack-note" onChange={(e) => { setPackId(e.target.value); setProposal(null); setExperimentId(null); }} /><p id="pack-note" className="small muted mt-1">잠긴 평가팩의 버전 번호를 넣어 주세요. 목록에서 고르는 기능은 준비 중이에요.</p></div>;

  return <>
    <div className="screen-title"><h1 tabIndex={-1}>{wholeAgent ? "에이전트 비교 만들기" : "비교 만들기"}</h1><p className="muted">{wholeAgent ? "내 에이전트와 상대 에이전트를 같은 문항으로 겨뤄요." : "비교할 후보와 문항을 정하고 계획을 받아 초안으로 저장해요."} 실행은 다음 화면에서 시작해요.</p></div>
    {error && <p role="alert" className="err">{error}</p>}
    {subscriptionRequired && <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>}
    {registered ? <section className="card">
      <h2>1. 등록한 파일 명세</h2>
      <p>에이전트 버전 #{registered.version} · 바꿔 볼 부분 #{registered.slot}{wholeAgent && " (에이전트 전체)"}</p>
      {candidateError ? <p role="alert" className="err">{candidateError}</p>
        : <p role="status">{carriedBaseline ? `기준 후보 #${carriedBaseline.candidate_id}` : "기준 후보를 불러오는 중이에요."}</p>}
    </section> : <section className="card">
      <h2>1. 에이전트 등록</h2>
      <div className="field"><label htmlFor="agent-json">등록 요청 (register_agent_request)</label><textarea id="agent-json" rows={8} value={agentJson} onChange={(e) => setAgentJson(e.target.value)} placeholder='{"name": "...", "version": {...}}' /></div>
      <Button onClick={register} disabled={busy || !agentJson.trim()}>등록</Button>
      {agent && <div className="field mt-4"><label htmlFor="slot">바꿔 볼 부분</label><select id="slot" value={slotId ?? ""} onChange={(e) => { setSlotId(Number(e.target.value)); setExtra([]); setSkipped([]); setProposal(null); }}>
        {agent.slots.map((s) => <option key={s.slot_id} value={s.slot_id} disabled={!s.comparable}>{s.name}{s.service ? ` · ${s.service}/${s.access}` : ""}{s.comparable ? "" : ` (비교 불가: ${s.not_comparable_reason ?? ""})`}</option>)}
      </select><small>에이전트 #{agent.agent_id} · 버전 #{agent.agent_version_id} · 기준 후보 #{slot?.baseline_candidate_id ?? "-"}</small></div>}
    </section>}
    {slot && wholeAgent && <section className="card mt-4" aria-labelledby="opponent-title">
      <h2 id="opponent-title">2. 다른 에이전트와 비교</h2>
      <div className="banner opponent-note"><p>두 에이전트 모두 내 에이전트의 도구로 문항을 풀어요. 상대에게서는 모델, 지시문, 역할만 가져와요.</p><p>다른 사용자의 지시문은 보여 주지 않아요.</p></div>
      {packField}
      {!externalAllowed && plusOnly("다른 사용자의 에이전트나 외부 CLI 에이전트와 비교하려면 Plus가 필요해요.")}
      {opponentError ? <div role="alert" className="err">{opponentError}</div>
        : !opponentList ? <p role="status" className="small muted">비교할 수 있는 에이전트를 불러오는 중이에요.</p>
        : !shownOpponents.length ? <div className="howto"><b>비교할 수 있는 에이전트가 아직 없어요</b><p className="small muted">역할 구성이 내 에이전트의 도구와 맞는 에이전트만 보여요. 다른 에이전트를 등록하면 여기에 나와요.</p></div>
        : <div className="opponent-groups" role="group" aria-labelledby="opponent-pick">
          <p id="opponent-pick" className="opponent-pick">비교할 에이전트</p>
          {([[true, "내 에이전트"], [false, "다른 사용자의 에이전트"]] as const).map(([own, title]) => {
          const group = shownOpponents.filter((item) => item.own === own);
          return group.length > 0 && <fieldset key={title} disabled={busy} className="opponent-group">
            <legend>{title} <span className="small muted">{group.length}개</span></legend>
            {group.map((item) => <label key={item.agent_version_id} className="opt">
              <input type="radio" name="opponent" checked={opponent?.agent_version_id === item.agent_version_id} onChange={() => pickOpponent(item)} />
              <span>{item.name} <span className="small muted">버전 #{item.agent_version_id}</span></span>
            </label>)}
          </fieldset>;
        })}</div>}
      {opponent && extra.length > 0 && <p role="status" className="small muted mt-2">상대: {opponent.name} (후보 #{extra[0]})</p>}
      {jsonField}
    </section>}
    {slot && !wholeAgent && <section className="card mt-4">
      <h2>2. 비교 후보 (기준 말고 최대 2개)</h2>
      {packField}
      <p className="small muted">지금 쓰는 도구로 후보를 만들어요. 도구를 검색해서 쓰는 후보와, 평가에 필요한 도구만 남긴 후보예요.</p>
      <Button className="mt-2" onClick={makeCandidates} disabled={busy || !packId}>후보 자동으로 만들기</Button>
      {skipped.map((reason) => <p key={reason} role="status" className="small muted mt-2">{reason}</p>)}
      {saved.length > 0 && <fieldset className="mt-4" disabled={busy}>
        <legend className="mb-2">비교할 후보 고르기</legend>
        {saved.map(({ candidate_id, label, name, requires_subscription }) => <label key={candidate_id} className="opt">
          <input type="checkbox" checked={extra.includes(candidate_id)} disabled={!extra.includes(candidate_id) && (extra.length >= 2 || (!!requires_subscription && !externalAllowed))} onChange={() => toggleCandidate(candidate_id)} />
          <span>{label} · {name} <span className="small muted">#{candidate_id}</span>{requires_subscription && <span className="small muted"> · Plus 전용</span>}</span>
        </label>)}
      </fieldset>}
      {jsonField}
      <p className="small muted mt-2">후보: 기준 #{slot.baseline_candidate_id}{extra.map((id) => `, #${id}`).join("")}</p>
      {candidateError && <p role="status">{candidateError}</p>}
      <dl className="friendly-facts">
        {estimates.map(({ candidate_id, label, name, tool_tokens: tokens }) => tokens && (
          <div key={candidate_id} className="contents">
            <dt>{label} · {name}</dt>
            <dd>도구 설명 {tokens.approximate ? "약 " : ""}{tokens.initial_tokens.toLocaleString("ko-KR")} 토큰
              {tokens.max_tokens > tokens.initial_tokens && ` (처음 노출 · 검색으로 최대 ${tokens.max_tokens.toLocaleString("ko-KR")} 토큰)`}
            </dd>
          </div>
        ))}
      </dl>
    </section>}
    {slot && extra.length > 0 && <section className="card mt-4">
      <h2>3. 계획 제안</h2>
      <fieldset disabled={busy}>
        <legend className="mb-2">어떤 문항으로 비교할까요?</legend>
        {[{ dev: false, title: "최종 평가 문항", note: "후보를 채택할지 판단할 때 써요." },
          { dev: true, title: "연습 문항", note: "틀린 문항을 보고 고친 후보를 만들 때 써요." }].map(({ dev, title, note }) =>
          <label key={title} className="opt">
            <input type="radio" name="split" checked={practice === dev} onChange={() => { setPractice(dev); setSmoke(false); setProposal(null); setExperimentId(null); }} />
            <span>{title} <span className="small muted">{note}</span></span>
          </label>)}
      </fieldset>
      {practice && <label className="opt"><input type="checkbox" checked={smoke} disabled={busy}
        onChange={(e) => { setSmoke(e.target.checked); setProposal(null); setExperimentId(null); }} />
        연동 확인용 소규모 실행 (1문항 · 후보당 1회)</label>}
      <dl className="friendly-facts">
        {estimates.map(({ candidate_id, label, tool_tokens: tokens }) => tokens && (
          <div key={candidate_id} className="contents">
            <dt>{label} · 시행당 도구 설명 예상 비용</dt>
            <dd>{cost(tokens.estimated_description_cost_krw)}</dd>
            <dt>{label} · 시행당 전체 비용 실측 범위</dt>
            <dd>{cost(tokens.observed_trial_cost_krw)}</dd>
          </div>
        ))}
      </dl>
      <Button onClick={propose} disabled={busy || restrictedSelection}>계획 받기</Button>
      {proposal && <><dl className="friendly-facts mt-4"><dt>문항 유형</dt><dd>{proposal.n_templates}개</dd><dt>문항</dt><dd>{proposal.n_tasks}개</dd><dt>반복</dt><dd>{proposal.reps}번</dd><dt>전체 풀이</dt><dd>{proposal.trials}회</dd></dl>
        {proposal.warnings?.map((w) => <p key={w} className="banner">{w}</p>)}</>}
    </section>}
    {proposal && <div className="page-actions">
      {experimentId
        ? <Button onClick={() => { window.location.href = `/?experiment=${experimentId}`; }}>실험 #{experimentId} 실행 화면으로</Button>
        : <Button onClick={create} disabled={busy || restrictedSelection}>이 계획으로 초안 저장</Button>}
    </div>}
  </>;
}
