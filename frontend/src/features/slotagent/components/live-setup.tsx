"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { ListCandidatesResponse, PlanProposalRequest, PlanProposalResponse, RegisterAgentResponse } from "@/types/contracts";
import { ApiError, autoCandidates, createExperiment, listCandidates, listOpponents, listPacks, proposePlan, registerAgent, registerCandidate, type Opponent, type Pack } from "../api";
import { getAccount } from "../auth";
import { PilotChat } from "./pilot-chat";
import { openSlotBot } from "./global-slotbot";

// 실제 API 로 등록 → 후보 → 계획 제안 → 초안. 입력은 계약 모양 JSON 그대로 (검사는 백엔드가 함).
function parse(text: string): unknown {
  try { return JSON.parse(text); } catch { throw new Error("JSON 형식이 올바르지 않아요."); }
}

const practiceSizes = [1, 5, 10, 30];
// 문항은 유형 순서로 오므로, 앞에서만 자르지 않고 고르게 건너뛰며 골라 한 유형에 몰리지 않게 한다.
function spread<T>(items: T[], size: number) {
  return Array.from({ length: size }, (_, i) => items[Math.floor(i * items.length / size)]);
}

export function LiveSetup() {
  const [agentJson, setAgentJson] = useState("");
  const [agent, setAgent] = useState<RegisterAgentResponse | null>(null);
  const [slotId, setSlotId] = useState<number | null>(null);
  const [candidateJson, setCandidateJson] = useState("");
  const [extra, setExtra] = useState<number[]>([]);
  const [packId, setPackId] = useState("");
  const [packs, setPacks] = useState<Pack[] | null>(null);
  const [packError, setPackError] = useState("");
  const [request, setRequest] = useState<PlanProposalRequest | null>(null);
  const [proposal, setProposal] = useState<PlanProposalResponse | null>(null);
  const [experimentId, setExperimentId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [candidateList, setCandidateList] = useState<ListCandidatesResponse | null>(null);
  const [candidateError, setCandidateError] = useState("");
  const [practice, setPractice] = useState(false);
  const [size, setSize] = useState(0); // 연습 문항 수. 0이면 전체
  const [skipped, setSkipped] = useState<string[]>([]);
  const [registered, setRegistered] = useState<{ version: number; slot: number } | null>(null);
  const [externalAllowed, setExternalAllowed] = useState(false);
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [opponents, setOpponents] = useState<Opponent[]>([]);
  const [opponentId, setOpponentId] = useState("");
  const [opponentError, setOpponentError] = useState("");
  const candidateCount = extra.length;
  const smoke = size > 0;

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
    let current = true;
    listPacks().then((found) => {
      if (!current) return;
      setPacks(found);
      if (found.length === 1) setPackId(String(found[0].pack_version_id)); // 하나뿐이면 고를 것이 없다
    }, (reason: Error) => { if (current) setPackError(reason.message); });
    return () => { current = false; };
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
  const saved = candidateList && candidateList.slot_id === slotId ? candidateList.candidates.filter((candidate) => !candidate.is_baseline) : [];
  const wholeSlot = candidateList?.slot_id === slotId && candidateList.candidates.some((c) => c.is_baseline && c.component_kind === "whole_agent");
  const restrictedSelection = !externalAllowed && saved.some((c) => c.requires_subscription && extra.includes(c.candidate_id));
  let rawExternal = false;
  try { rawExternal = JSON.parse(candidateJson)?.component_spec?.run_by === "cli" && JSON.parse(candidateJson)?.component_spec?.kind === "whole_agent"; } catch { /* invalid JSON is handled on submit */ }
  useEffect(() => {
    setOpponentId(""); setOpponents([]); setOpponentError("");
    if (!wholeSlot || slotId === null) return;
    let current = true;
    listOpponents(slotId).then(({ opponents }) => { if (current) setOpponents(opponents); },
      (reason: Error) => { if (current) setOpponentError(reason.message); });
    return () => { current = false; };
  }, [wholeSlot, slotId, externalAllowed]);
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
      if (e instanceof ApiError && e.code === "subscription_required") {
        setSubscriptionRequired(true); setExternalAllowed(false);
      }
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
  const addOpponent = () => act(async () => {
    const opponent = opponents.find((item) => String(item.agent_version_id) === opponentId);
    if (!slot || !opponent || (!opponent.own && !externalAllowed)) return;
    const labels = new Set(candidateList?.candidates.map((c) => c.label));
    let label = "B";
    for (let i = 2; labels.has(label); i++) label = `B${i}`;
    const { candidate_id } = await registerCandidate(slot.slot_id, {
      label, name: opponent.name, component_spec: { schema_version: 1, kind: "whole_agent", run_by: "engine", agent_version_id: opponent.agent_version_id },
    });
    setExtra((prev) => [...prev, candidate_id]); setOpponentId(""); setProposal(null); setExperimentId(null);
  });
  const packNumber = () => {
    const pack = Number(packId);
    if (!Number.isSafeInteger(pack) || pack < 1) throw new Error("평가팩을 골라 주세요.");
    return pack;
  };
  const makeCandidates = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주세요.");
    const made = await autoCandidates(slot.slot_id, packNumber());
    setExtra(made.candidates.map((candidate) => candidate.candidate_id)); setSkipped(made.skipped);
    setProposal(null); setExperimentId(null);
    setCandidateList(await listCandidates(slot.slot_id));
  });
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
    const tasks = reduced ? spread(proposed.plan.tasks, Math.min(size, proposed.plan.tasks.length)) : [];
    setProposal(reduced ? { ...proposed, plan: { ...proposed.plan, tasks: tasks.map((task) => ({ ...task, batch_no: 1 })) as typeof proposed.plan.tasks },
      prereg: size === 1 ? { ...proposed.prereg, max_env_retries: 0 } : proposed.prereg,
      n_tasks: tasks.length, trials: req.candidate_ids.length * tasks.length,
      warnings: [`연습 ${tasks.length}문항을 한 번씩만 푸는 작은 계획이에요. 잘 돌아가는지, 비용이 얼마나 드는지 볼 때만 쓰고 후보를 채택할지는 최종 평가로 판단하세요.`] } : proposed);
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

  return <>
    <div className="screen-title"><h1 tabIndex={-1}>비교 만들기</h1><p className="muted">비교할 후보와 문항을 정하고 계획을 받아 초안으로 저장해요. 실행은 다음 화면에서 시작해요.</p></div>
    {error && <p role="alert" className="err">{error}</p>}
    {subscriptionRequired && <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>}
    {registered ? <section className="card">
      <h2>1. 등록한 파일 명세</h2>
      <p>에이전트 버전 #{registered.version} · 바꿔 볼 부분 #{registered.slot}</p>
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
    {slot && <section className="card mt-4">
      <h2>2. 비교 후보 (기준 말고 최대 2개)</h2>
      <div className="field"><label htmlFor="pack">평가팩</label>
        <select id="pack" value={packId} disabled={!packs?.length} aria-describedby="pack-note" onChange={(e) => { setPackId(e.target.value); setProposal(null); setExperimentId(null); }}>
          <option value="">{packs || packError ? "평가팩 선택" : "불러오는 중이에요."}</option>
          {packs?.map((pack) => <option key={pack.pack_version_id} value={pack.pack_version_id}>{pack.name} · {pack.version} · 최종 평가 {pack.held_tasks}문항, 연습 {pack.dev_tasks}문항 (#{pack.pack_version_id})</option>)}
        </select>
        <p id="pack-note" className="small muted mt-1">후보들이 똑같이 풀 문제 묶음이에요. 에이전트가 하는 일과 맞는 것을 골라 주세요.</p>
        {packError && <p role="alert" className="err">평가팩 목록을 불러오지 못했어요. {packError}</p>}
        {packs?.length === 0 && <p role="status">지금 쓸 수 있는 평가팩이 없어요.</p>}</div>
      <p className="small muted">지금 쓰는 도구로 후보를 만들어요. 도구를 검색해서 쓰는 후보와, 평가에 필요한 도구만 남긴 후보예요.</p>
      <Button className="mt-2" onClick={makeCandidates} disabled={busy || !packId}>후보 자동으로 만들기</Button>
      {skipped.map((reason) => <p key={reason} role="status" className="small muted mt-2">{reason}</p>)}
      {wholeSlot && <div className="mt-4">
        <h3>정식 외부 에이전트 평가</h3>
        {!externalAllowed && <p className="banner">외부 CLI 및 타사 에이전트 평가는 Plus 전용입니다. <a href="/pricing">Plus 구독 안내</a></p>}
        <div className="field"><label htmlFor="opponent">비교할 에이전트</label>
          <select id="opponent" value={opponentId} onChange={(e) => setOpponentId(e.target.value)}>
            <option value="">에이전트 선택</option>
            {opponents.filter((item) => externalAllowed || item.own).map((item) => <option key={item.agent_version_id} value={item.agent_version_id}>{item.name} ({item.own ? "내 에이전트" : "타사 / Plus"})</option>)}
          </select>
        </div>
        <Button onClick={addOpponent} disabled={busy || !opponentId || extra.length >= 2}>비교 에이전트 추가</Button>
        {opponentError && <p role="status">{opponentError}</p>}
      </div>}
      {saved.length > 0 && <fieldset className="mt-4" disabled={busy}>
        <legend className="mb-2">비교할 후보 고르기</legend>
        {saved.map(({ candidate_id, label, name, requires_subscription }) => <label key={candidate_id} className="opt">
          <input type="checkbox" checked={extra.includes(candidate_id)} disabled={!extra.includes(candidate_id) && (extra.length >= 2 || (!!requires_subscription && !externalAllowed))} onChange={() => toggleCandidate(candidate_id)} />
          <span>{label} · {name} <span className="small muted">#{candidate_id}</span>{requires_subscription && <span className="small muted"> · Plus 전용</span>}</span>
        </label>)}
      </fieldset>}
      <details className="mt-4"><summary>직접 만든 후보 넣기 (JSON)</summary>
        <div className="field"><label htmlFor="candidate-json">후보 요청 (register_candidate_request)</label><textarea id="candidate-json" rows={6} value={candidateJson} onChange={(e) => setCandidateJson(e.target.value)} placeholder='{"label": "B", "name": "...", "component_spec": {...}}' /></div>
        {rawExternal && !externalAllowed && <p className="banner">외부 CLI 평가는 Plus 전용입니다. <a href="/pricing">Plus 구독 안내</a></p>}
        <Button onClick={addCandidate} disabled={busy || !candidateJson.trim() || extra.length >= 2 || (rawExternal && !externalAllowed)}>후보 추가</Button>
      </details>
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
        {[{ dev: false, title: "최종 평가 문항", note: "후보를 채택할지 판단할 때 써요. 문항 수는 줄일 수 없어요." },
          { dev: true, title: "연습 문항", note: "적은 문항으로 먼저 해 보거나, 틀린 문항을 보고 고친 후보를 만들 때 써요." }].map(({ dev, title, note }) =>
          <label key={title} className="opt">
            <input type="radio" name="split" checked={practice === dev} onChange={() => { setPractice(dev); setSize(0); setProposal(null); setExperimentId(null); }} />
            <span>{title} <span className="small muted">{note}</span></span>
          </label>)}
      </fieldset>
      {practice && <div className="field mt-2"><label htmlFor="practice-size">연습 문항 수</label>
        <select id="practice-size" value={size} disabled={busy} aria-describedby="practice-size-note"
          onChange={(e) => { setSize(Number(e.target.value)); setProposal(null); setExperimentId(null); }}>
          <option value={0}>전체</option>
          {practiceSizes.map((n) => <option key={n} value={n}>{n}문항 · 한 번씩</option>)}
        </select>
        <p id="practice-size-note" className="small muted mt-1">적은 문항으로 먼저 해 보고 늘릴 수 있어요. 문항이 적을수록 비용은 줄지만 결과는 덜 정확해요. 예상 비용은 초안을 저장한 뒤 실행 화면에서 확인해요.</p></div>}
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
      {proposal && <><dl className="friendly-facts mt-4">{!smoke && <><dt>문항 유형</dt><dd>{proposal.n_templates}개</dd></>}<dt>문항</dt><dd>{proposal.n_tasks}개</dd><dt>반복</dt><dd>{proposal.reps}번</dd><dt>전체 풀이</dt><dd>{proposal.trials}회</dd></dl>
        {proposal.warnings?.map((w) => <p key={w} className="banner">{w}</p>)}</>}
    </section>}
    <section className="card mt-4">
      <Button variant="outline" onClick={openSlotBot}>SlotBot에게 실험 준비 묻기</Button>
      {!smoke && versionId && slot && extra.length > 0 && Number.isSafeInteger(Number(packId)) && Number(packId) > 0 &&
        <PilotChat key={`${slot.slot_id}:${packId}:${practice ? "dev" : "held"}`}
          context={{ agent_version_id: versionId, slot_id: slot.slot_id, pack_version_id: Number(packId), split: practice ? "dev" : "held" }} />}
    </section>
    {proposal && <div className="page-actions">
      {experimentId
        ? <Button onClick={() => { window.location.href = `/?experiment=${experimentId}`; }}>실험 #{experimentId} 실행 화면으로</Button>
        : <Button onClick={create} disabled={busy || restrictedSelection}>이 계획으로 초안 저장</Button>}
    </div>}
  </>;
}
