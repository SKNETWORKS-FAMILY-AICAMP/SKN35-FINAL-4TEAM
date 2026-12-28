"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { ListCandidatesResponse, PlanProposalRequest, PlanProposalResponse, RegisterAgentResponse } from "@/types/contracts";
import { ApiError, autoCandidates, createExperiment, listAgents, listCandidates, listOpponents, listPackFits, listPacks, makePracticeVersion, proposePlan, registerAgent, registerCandidate, type Agent, type Opponent, type Pack, type PackFit, type SlotBotDraftPreferences } from "../api";
import { getAccount } from "../auth";
import { clearSlotBotDraft, draftMetricLabels, readSlotBotDraft } from "../slotbot-draft";
import { OwnTools } from "./own-tools";
import { usePublishSlotBotSetup } from "./slotbot-setup-context";

// 실제 API 로 등록 → 후보 → 계획 제안 → 초안. 입력은 계약 모양 JSON 그대로 (검사는 백엔드가 함).
function parse(text: string): unknown {
  try { return JSON.parse(text); } catch { throw new Error("JSON 형식이 올바르지 않아요."); }
}

const serviceNames: Record<string, string> = { github: "GitHub", slack: "Slack", db: "DB 지표", ops: "운영 상태·장애", calendar: "변경 일정", queue: "메시지 큐",
  backup: "백업", scheduler: "예약 작업", monitor: "모니터링", billing: "비용", web: "웹 페이지" };
// 도구가 모두 맞아도 이름표가 없으면 초안을 저장할 때 막힌다
const packFits = (fit?: PackFit | null) => !fit || (fit.matched === fit.read_tools && !fit.unlabeled);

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
  const [ownTools, setOwnTools] = useState(false); // 평가팩 대신 내 도구 서버로 문제를 만들어 비교
  const [ownAllowed, setOwnAllowed] = useState(false);
  const [practiceVersion, setPracticeVersion] = useState<number | null>(null);
  const [fits, setFits] = useState<{ slot: number; byPack: Map<number, PackFit | null> } | null>(null);
  const [request, setRequest] = useState<PlanProposalRequest | null>(null);
  const [proposal, setProposal] = useState<PlanProposalResponse | null>(null);
  const [experimentId, setExperimentId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [candidateList, setCandidateList] = useState<ListCandidatesResponse | null>(null);
  const [candidateError, setCandidateError] = useState("");
  const [practicePick, setPractice] = useState<boolean | null>(null); // null이면 아직 안 고름(기본값 사용)
  const [sizePick, setSize] = useState<number | null>(null);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [registered, setRegistered] = useState<{ version: number; slot: number } | null>(null);
  const [opponents, setOpponents] = useState<{ slot: number; list: Opponent[] } | null>(null);
  const [opponentError, setOpponentError] = useState("");
  const [opponent, setOpponent] = useState<Opponent | null>(null);
  // 다른 사용자의 에이전트·외부 CLI 에이전트와의 정식 비교는 Plus 전용(dev 464eb629). 로그인 없는 로컬 모드는 막지 않는다
  const [externalAllowed, setExternalAllowed] = useState(false);
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [draft, setDraft] = useState<SlotBotDraftPreferences | null>(null);
  const [draftOwner, setDraftOwner] = useState<string | null>(null);
  const [draftNotice, setDraftNotice] = useState("");
  const [draftAgents, setDraftAgents] = useState<Agent[] | null>(null);
  const [draftAgentError, setDraftAgentError] = useState("");
  const candidateCount = extra.length;
  const candidateLimit = draft?.candidate_count ?? 2;
  const countMatches = !draft?.candidate_count || candidateCount === draft.candidate_count;

  useEffect(() => {
    let current = true;
    let generation = 0;
    let initialOwner: string | null | undefined;
    const fromDraft = new URLSearchParams(window.location.search).get("slotbot-draft") === "1";
    if (fromDraft) setDraftNotice("초안 조건을 불러오고 있어요.");
    const refresh = () => {
      const seq = ++generation;
      return getAccount().then(({ options, me }) => {
        if (!current || seq !== generation) return;
        setExternalAllowed(!options.providers.length || me?.plan === "subscription");
        if (!fromDraft) return;
        const owner = me ? String(me.user_id) : !options.providers.length ? "local" : null;
        if (initialOwner === undefined) {
          initialOwner = owner;
          const imported = owner ? readSlotBotDraft(owner) : null;
          setDraft(imported); setDraftOwner(imported ? owner : null);
          setDraftNotice(imported ? "" : "전달된 초안 조건이 없거나 만료됐어요. SlotBot에서 다시 전달해 주세요.");
        } else if (owner !== initialOwner) {
          if (initialOwner) clearSlotBotDraft(initialOwner);
          setDraft(null); setDraftOwner(null); setDraftAgents(null); setRegistered(null); setAgent(null); setSlotId(null);
          setExtra([]); setCandidateList(null); setOpponent(null); setProposal(null); setRequest(null); setExperimentId(null);
          setDraftNotice("로그인 계정이 변경되었어요. SlotBot에서 다시 전달해 주세요.");
        }
      }).catch(() => { if (current && seq === generation) {
        setExternalAllowed(false);
        if (fromDraft) { setDraft(null); setDraftOwner(null); setDraftAgents(null); setDraftNotice("로그인 상태를 확인하지 못했어요. SlotBot에서 다시 전달해 주세요."); }
      } });
    };
    void refresh();
    window.addEventListener("focus", refresh);
    return () => { current = false; window.removeEventListener("focus", refresh); };
  }, []);

  useEffect(() => {
    if (!draftOwner) return;
    let current = true;
    listAgents().then(found => { if (current) setDraftAgents(found.filter(a => !a.archived && a.agent_version_id && a.slots?.length)); },
      (err: Error) => { if (current) setDraftAgentError(err.message); });
    return () => { current = false; };
  }, [draftOwner]);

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
    listPackFits(slotId).then((found) => {
      if (!current) return;
      setFits({ slot: slotId, byPack: new Map(found.fits.map((item) => [item.pack_version_id, item.fit])) });
      setOwnAllowed(!!found.own_tasks); if (!found.own_tasks) setOwnTools(false);
    }, () => {}); // 못 불러와도 고를 수 있고, 시작 전에 서버가 다시 대조한다
    return () => { current = false; };
  }, [slotId]);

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
  const pack = packs?.find((item) => String(item.pack_version_id) === packId);
  const fitOf = (id: number) => fits?.slot === slotId ? fits.byPack.get(id) : undefined;
  const fit = pack && fitOf(pack.pack_version_id);
  const focusAxes = {success_rate: "accuracy", cost_per_success: "cost", latency_p50: "latency"} as const;
  // "에이전트 전체" 자리면 도구 후보 대신 겨룰 상대 에이전트를 고른다
  const agentSlot = agent?.slots.find((s) => s.slot_id === slotId);
  const wholeAgent = agentSlot ? agentSlot.service === null : carriedBaseline?.component_kind === "whole_agent";
  // 에이전트 비교는 전체 문항이면 수십만 원까지 들 수 있어 연습 5문항을 기본으로 둔다
  const practice = practicePick ?? wholeAgent;
  const size = sizePick ?? (wholeAgent ? 5 : 0); // 연습 문항 수. 0이면 전체
  const smoke = practice && size > 0;
  usePublishSlotBotSetup(!smoke && versionId && slot && extra.length > 0 && countMatches && Number.isSafeInteger(Number(packId)) && Number(packId) > 0
    ? { agent_version_id: versionId, slot_id: slot.slot_id, pack_version_id: Number(packId), split: practice ? "dev" : "held",
      ...(draft ? {selected_candidate_ids: extra, focus: draft.metrics?.map(m => focusAxes[m]), initial_goal: draft.goal} : {}) } : null);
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
    : "아직 기록이 없어요";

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
  // 등록한 버전은 그대로 두고, 도구만 연습 도구로 바꾼 새 버전으로 이어 간다
  const usePracticeTools = () => act(async () => {
    if (!slot) return;
    const made = await makePracticeVersion(slot.slot_id, packNumber());
    const before = agentSlot ?? { service: wholeAgent ? null : undefined, access: undefined };
    const next = made.slots.find((s) => s.comparable && s.service === before.service && (s.access ?? null) === (before.access ?? null))
      ?? made.slots.find((s) => s.comparable && s.service !== null) ?? made.slots.find((s) => s.comparable);
    if (!next) throw new Error("바꾼 버전에서 비교할 수 있는 부분을 찾지 못했어요.");
    setAgent(made); setPracticeVersion(made.agent_version_id); chooseSlot(made.agent_version_id, next.slot_id);
  });
  const chooseSlot = (version: number, id: number) => {
    setRegistered({ version, slot: id }); setSlotId(id); setExtra([]); setOpponent(null); setSkipped([]);
    setCandidateList(null); setProposal(null); setRequest(null); setExperimentId(null);
    const url = new URL(window.location.href);
    url.searchParams.set("version", String(version)); url.searchParams.set("slot", String(id));
    window.history.replaceState(null, "", url); // 새로 고쳐도 바꾼 버전으로 이어진다
  };
  const addCandidate = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주세요.");
    const { candidate_id } = await registerCandidate(slot.slot_id, parse(candidateJson) as never);
    setExtra((prev) => [...prev, candidate_id]); setCandidateJson(""); setProposal(null);
  });
  const packNumber = () => {
    const pack = Number(packId);
    if (!Number.isSafeInteger(pack) || pack < 1) throw new Error("평가팩을 골라 주세요.");
    return pack;
  };
  const makeCandidates = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주세요.");
    const made = await autoCandidates(slot.slot_id, packNumber());
    // Creating candidates is an explicit existing user action. If several are
    // produced, don't guess which one the user meant when their limit is lower.
    setExtra(made.candidates.length > candidateLimit ? [] : made.candidates.map((candidate) => candidate.candidate_id)); setSkipped(made.skipped);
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
    setExtra((prev) => prev.includes(id) ? prev.filter((item) => item !== id) : prev.length < candidateLimit ? [...prev, id] : prev);
    setProposal(null); setExperimentId(null);
  }
  const propose = () => act(async () => {
    if (!versionId || !slot) throw new Error("에이전트와 바꿔 볼 부분을 먼저 정해 주세요.");
    if (!countMatches) throw new Error(`요청한 후보 ${candidateLimit}개를 선택해 주세요.`);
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
    if (!countMatches || (draft?.candidate_count && request.candidate_ids.length !== candidateLimit + 1)) throw new Error("초안의 후보 수를 확인해 주세요.");
    const { experiment_id } = await createExperiment({
      agent_version_id: request.agent_version_id, slot_id: request.slot_id, pack_version_id: request.pack_version_id,
      candidates: request.candidate_ids, reps: proposal.reps, prereg: proposal.prereg, plan: proposal.plan,
      proposal: { request, as_of: proposal.as_of },
    } as never);
    setExperimentId(experiment_id);
  });

  const plusOnly = (text: string) => <p className="banner">{text} <a href="/pricing">Plus 구독 안내</a></p>;
  const jsonField = <details className="live-json"><summary>직접 만든 후보가 있다면 JSON으로 넣기</summary>
    <div className="field"><label htmlFor="candidate-json">후보 등록 요청 (register_candidate_request)</label><textarea id="candidate-json" rows={6} value={candidateJson} onChange={(e) => setCandidateJson(e.target.value)} placeholder='{"label": "B", "name": "...", "component_spec": {...}}' /></div>
    {rawExternal && !externalAllowed && plusOnly("외부 CLI 에이전트 평가는 Plus 전용이에요.")}
    <Button onClick={addCandidate} disabled={busy || !candidateJson.trim() || extra.length >= candidateLimit || (rawExternal && !externalAllowed)}>후보 추가</Button>
  </details>;
  // 화면 칸 번호. 에이전트를 여기서 등록하는 경우에만 등록 칸이 1번이 된다
  const first = registered ? 1 : 2;
  const num = (n: number) => <span className="live-n" aria-hidden="true">{n}</span>;
  const baselineName = carriedBaseline?.name ?? candidateList?.candidates.find((c) => c.is_baseline)?.name;
  const pickedNames = (candidateList?.slot_id === slotId ? candidateList.candidates : []).filter((c) => extra.includes(c.candidate_id)).map((c) => c.name);

  return <>
    <div className="screen-title"><h1 tabIndex={-1}>{wholeAgent ? "에이전트 비교 만들기" : "비교 만들기"}</h1><p className="muted">{wholeAgent ? "내 에이전트와 다른 에이전트에게 같은 문제를 풀게 해서 비교해요." : "지금 쓰는 구성과 새 후보에게 같은 문제를 풀게 해서 어느 쪽이 나은지 봐요."} 여기서는 저장만 하고, 실행은 다음 화면에서 시작해요.</p></div>
    <ol className="live-steps" aria-label="진행 단계">
      <li className={registered || agent ? "done" : "on"}><i aria-hidden="true">{registered || agent ? "✓" : 1}</i>에이전트 등록</li>
      <li className={registered || agent ? "on" : ""} aria-current={registered || agent ? "step" : undefined}><i aria-hidden="true">2</i>비교 만들기</li>
      <li><i aria-hidden="true">3</i>실행</li><li><i aria-hidden="true">4</i>결과</li>
    </ol>
    {error && <p role="alert" className="err">{error}</p>}
    {subscriptionRequired && <Button asChild><a href="/pricing">Plus 구독 안내</a></Button>}
    {draftNotice && <p role="status" className="banner">{draftNotice}</p>}
    {draft && <section className="card live-draft-preferences" aria-label="SlotBot에서 전달한 실험 초안">
      <h2>SlotBot에서 전달한 실험 초안</h2>
      <dl className="friendly-facts">
        {draft.goal && <><dt>비교 목표</dt><dd>{draft.goal}</dd></>}
        {draft.candidate_count && <><dt>비교 구성</dt><dd>기준 1개 + 후보 {draft.candidate_count}개</dd></>}
        {!!draft.metrics?.length && <><dt>중점 평가 지표</dt><dd>{draft.metrics.map(m => draftMetricLabels[m]).join(", ")}</dd></>}
      </dl>
      <p className="small muted">요청한 지표는 비교의 중점 사항이며 기존 평가 지표와 통계 판정 방식은 그대로 유지해요. 에이전트와 후보를 직접 고른 뒤 시험 규모를 확인하고 저장해 주세요. 아직 저장하거나 실행하지 않았어요.</p>
      <div className="field"><label htmlFor="slotbot-draft-agent">등록된 기준 에이전트와 비교 부분</label>
        <select id="slotbot-draft-agent" disabled={busy || !draftAgents?.length} value={registered ? `${registered.version}:${registered.slot}` : ""} onChange={e => {
          const [version, id] = e.target.value.split(":").map(Number);
          if (!draftAgents?.some(a => a.agent_version_id === version && a.slots?.some(s => s.id === id))) return;
          setRegistered({version, slot: id}); setAgent(null); setSlotId(id); setExtra([]); setOpponent(null); setCandidateList(null); setProposal(null); setRequest(null); setExperimentId(null); setSkipped([]);
        }}>
          <option value="">직접 골라 주세요</option>
          {draftAgents?.flatMap(a => (a.slots ?? []).map(s => <option key={`${a.agent_version_id}:${s.id}`} value={`${a.agent_version_id}:${s.id}`}>{a.name} · {s.name}</option>))}
        </select>
        {draftAgentError && <p role="alert">등록된 에이전트를 불러오지 못했어요. {draftAgentError}</p>}
        {draftAgents?.length === 0 && <p>등록된 비교 가능 에이전트가 없어요. <a href="/?view=agents">내 에이전트</a>에서 등록해 주세요.</p>}
      </div>
      <Button variant="outline" type="button" disabled={busy} onClick={() => { if (draftOwner) clearSlotBotDraft(draftOwner); setDraft(null); setDraftOwner(null); setProposal(null); setRequest(null); setExperimentId(null); }}>전달된 조건 해제</Button>
    </section>}
    <div className="live-layout"><div className="live-main">
    {!registered && !draft && <section className="live-sec">
      <h2>{num(1)}에이전트 등록</h2>
      <div className="field"><label htmlFor="agent-json">등록 요청 (register_agent_request)</label><textarea id="agent-json" rows={8} value={agentJson} onChange={(e) => setAgentJson(e.target.value)} placeholder='{"name": "...", "version": {...}}' /></div>
      <Button onClick={register} disabled={busy || !agentJson.trim()}>등록</Button>
      {agent && <div className="field mt-4"><label htmlFor="slot">바꿔 볼 부분</label><select id="slot" value={slotId ?? ""} onChange={(e) => { setSlotId(Number(e.target.value)); setExtra([]); setSkipped([]); setProposal(null); }}>
        {agent.slots.map((s) => <option key={s.slot_id} value={s.slot_id} disabled={!s.comparable}>{s.name}{s.service ? ` · ${s.service}/${s.access}` : ""}{s.comparable ? "" : ` (비교할 수 없어요: ${s.not_comparable_reason ?? ""})`}</option>)}
      </select></div>}
    </section>}
    {registered && candidateError && <p role="alert" className="err">{candidateError}</p>}
    {registered && !candidateError && !carriedBaseline && <p role="status" className="small muted">지금 쓰는 구성을 불러오고 있어요.</p>}
    {slot && <section className="live-sec">
      <h2>{num(first)}어떤 문제로 시험할까요?</h2>
      {registered && agent && <div className="field"><label htmlFor="practice-slot">바꿔 볼 부분</label>
        <select id="practice-slot" value={slotId ?? ""} disabled={busy} onChange={(e) => chooseSlot(agent.agent_version_id, Number(e.target.value))}>
          {agent.slots.filter((s) => s.comparable).map((s) => <option key={s.slot_id} value={s.slot_id}>{s.name}</option>)}
        </select></div>}
      <div className="field"><label htmlFor="pack">시험 문제 세트</label>
        <select id="pack" value={packId} disabled={!packs?.length} aria-describedby="pack-note" onChange={(e) => { setPackId(e.target.value); setProposal(null); setExperimentId(null); }}>
          <option value="">{packs || packError ? "시험 문제 세트를 골라 주세요" : "불러오고 있어요"}</option>
          {packs?.map((pack) => <option key={pack.pack_version_id} value={pack.pack_version_id}>{pack.name} · {pack.version} · 최종 평가 {pack.held_tasks}문항, 연습 {pack.dev_tasks}문항 (#{pack.pack_version_id}){packFits(fitOf(pack.pack_version_id)) ? "" : " · 내 도구와 안 맞아요"}</option>)}
        </select>
        <p id="pack-note" className="small muted mt-1">후보들이 똑같이 풀 문제 묶음이에요. 지금은 IT 운영 업무만 정식으로 비교해요.</p>
        {pack && <div className="small mt-4" aria-label="고른 문제 세트 소개" role="group">
          {!!pack.services?.length && <p><b>다루는 일</b> {pack.services.map((name) => serviceNames[name] ?? name).join(", ")}{pack.task_types ? ` · 문제 종류 ${pack.task_types}가지` : ""}</p>}
          {!!pack.examples?.length && <><p className="mt-1"><b>이런 문제가 나와요</b> (연습 문항의 예)</p>
            <ul className="list-disc pl-5">{pack.examples.map((text) => <li key={text}>{text.replace(/\{[^{}]+\}/g, "○○")}</li>)}</ul></>}
          {fit && packFits(fit) && fit.read_tools > 0 && <p role="status" className="mt-1">내 조회 도구 {fit.read_tools}개를 모두 쓸 수 있어요.</p>}
          {fit === null && <p role="status" className="mt-1 muted">내 도구와 맞는지는 여기서 미리 알 수 없어요.</p>}
          {fit && (!packFits(fit) || !fit.read_tools) && versionId !== practiceVersion && <div className="banner mt-2" role="group" aria-label="연습 도구로 바꾸기">
            <p><b>이 문제 세트는 연습 도구로 풀어요.</b> {!fit.read_tools ? "이 에이전트에는 이 문제를 풀 때 쓸 조회 도구가 없어요."
              : fit.matched < fit.read_tools ? `내 조회 도구 ${fit.read_tools}개 중 ${fit.read_tools - fit.matched}개가 연습 도구와 달라서(${fit.mismatched.join(", ")}${fit.read_tools - fit.matched > fit.mismatched.length ? " 등" : ""}) 그대로는 시작할 수 없어요.`
              : `하는 일 이름표가 없는 도구가 ${fit.unlabeled}개 있어서 그대로는 시작할 수 없어요.`}</p>
            <p className="mt-1">도구만 연습 도구로 바꾸면 시작할 수 있어요. 지시문과 모델은 그대로 쓰고, 처음 등록한 버전도 지워지지 않아요.</p>
            <p className="mt-1">결과는 내 지시문과 모델이 <b>연습 도구로</b> 얼마나 잘 푸는지예요. 내 도구의 성능은 아니에요. 지시문에 내 도구 이름이 적혀 있으면 점수가 낮게 나올 수 있어요.</p>
            <Button className="mt-2" type="button" onClick={usePracticeTools} disabled={busy}>연습 도구로 바꿔서 계속하기</Button></div>}
          {practiceVersion !== null && versionId === practiceVersion && <p role="status" className="mt-1">연습 도구로 바꾼 새 버전 #{practiceVersion}으로 이어 가요. 결과는 연습 도구 기준이에요.</p>}
        </div>}
        {ownAllowed && <label className="opt mt-2"><input type="checkbox" checked={ownTools} disabled={busy} onChange={(e) => { setOwnTools(e.target.checked); setProposal(null); setExperimentId(null); }} />
          <span>내 도구로 만든 문제로 시험하기 <span className="small muted">문제 세트가 내 도구와 안 맞을 때 써요. 채택 판정은 나오지 않아요.</span></span></label>}
        {packError && <p role="alert" className="err">시험 문제 세트 목록을 불러오지 못했어요. {packError}</p>}
        {packs?.length === 0 && <p role="status">지금 쓸 수 있는 시험 문제 세트가 없어요.</p>}</div>
      {!ownTools && <fieldset disabled={busy} className="live-split">
        <legend>어떤 목적으로 풀까요?</legend>
        {[{ dev: false, title: "최종 평가 문항", note: wholeAgent ? "어느 에이전트가 나은지 결정할 때 골라요. 문항이 많아 비용이 커요." : "후보로 바꿀지 결정할 때 골라요." },
          { dev: true, title: "연습 문항", note: wholeAgent ? "적은 비용으로 먼저 비교해 볼 때 골라요." : "틀린 문제를 보면서 후보를 다듬을 때 골라요." }].map(({ dev, title, note }) =>
          <label key={title} className="opt">
            <input type="radio" name="split" checked={practice === dev} onChange={() => { setPractice(dev); setSize(null); setProposal(null); setExperimentId(null); }} />
            <span>{title} <span className="small muted">{note}</span></span>
          </label>)}
      </fieldset>}
      {!ownTools && practice && <div className="field mt-2"><label htmlFor="practice-size">연습 문항 수</label>
        <select id="practice-size" value={size} disabled={busy} aria-describedby="practice-size-note"
          onChange={(e) => { setSize(Number(e.target.value)); setProposal(null); setExperimentId(null); }}>
          <option value={0}>전체</option>
          {practiceSizes.map((n) => <option key={n} value={n}>{n}문항 · 한 번씩</option>)}
        </select>
        <p id="practice-size-note" className="small muted mt-1">적은 문항으로 먼저 해 보고 늘릴 수 있어요. 문항이 적을수록 비용은 줄지만 결과는 덜 정확해요. 예상 비용은 초안을 저장한 뒤 실행 화면에서 확인해요.</p></div>}
    </section>}
    {slot && wholeAgent && <section className="live-sec" aria-labelledby="opponent-title">
      <h2 id="opponent-title">{num(first + 1)}다른 에이전트와 비교</h2>
      <div className="banner opponent-note"><p>두 에이전트 모두 내 에이전트의 도구로 문제를 풀어요. 상대에게서는 모델, 지시문, 역할만 가져와요.</p><p>다른 사용자의 지시문은 보여 주지 않아요.</p></div>
      {!externalAllowed && plusOnly("다른 사용자의 에이전트나 외부 CLI 에이전트와 비교하려면 Plus가 필요해요.")}
      {opponentError ? <div role="alert" className="err">{opponentError}</div>
        : !opponentList ? <p role="status" className="small muted">비교할 수 있는 에이전트를 불러오고 있어요.</p>
        : !shownOpponents.length ? <div className="howto"><b>비교할 수 있는 에이전트가 아직 없어요</b><p className="small muted">내 에이전트의 도구와 역할 구성이 맞는 에이전트만 보여요. 다른 에이전트를 등록하면 여기에 나와요.</p></div>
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
    {slot && !wholeAgent && <section className="live-sec">
      <h2>{num(first + 1)}비교할 후보 <small>{draft?.candidate_count ? `요청 ${candidateLimit}개` : "최대 2개까지"}</small></h2>
      <p className="small muted">지금 쓰는 도구를 바탕으로 후보를 만들어 드려요. 필요할 때 도구를 검색해서 쓰는 후보와, 시험에 필요한 도구만 남긴 후보예요.</p>
      <Button className="mt-2" onClick={makeCandidates} disabled={busy || !packId}>후보 자동으로 만들기</Button>
      {!packId && <p className="small muted mt-1">위에서 시험 문제 세트를 고르면 만들 수 있어요.</p>}
      {skipped.map((reason) => <p key={reason} role="status" className="small muted mt-2">{reason}</p>)}
      {saved.length > 0 && <fieldset className="mt-4" disabled={busy}>
        <legend className="mb-2">비교할 후보 고르기</legend>
        {saved.map(({ candidate_id, label, name, requires_subscription }) => <label key={candidate_id} className="opt">
          <input type="checkbox" checked={extra.includes(candidate_id)} disabled={!extra.includes(candidate_id) && (extra.length >= candidateLimit || (!!requires_subscription && !externalAllowed))} onChange={() => toggleCandidate(candidate_id)} />
          <span>{name} <span className="small muted">{label}</span>{requires_subscription && <span className="small muted"> · Plus 전용</span>}</span>
        </label>)}
      </fieldset>}
      {jsonField}
      {candidateError && !registered && <p role="status">{candidateError}</p>}
      {estimates.some((c) => c.tool_tokens) && <dl className="friendly-facts">
        {estimates.map(({ candidate_id, name, tool_tokens: tokens }) => tokens && (
          <div key={candidate_id} className="contents">
            <dt>{name} · 도구 설명 길이</dt>
            <dd>{tokens.approximate ? "약 " : ""}{tokens.initial_tokens.toLocaleString("ko-KR")}토큰
              {tokens.max_tokens > tokens.initial_tokens && ` (평소 보이는 양 · 검색하면 최대 ${tokens.max_tokens.toLocaleString("ko-KR")}토큰)`}
            </dd>
          </div>
        ))}
      </dl>}
    </section>}
    {slot && ownTools && <section className="live-sec">
      <h2>{num(first + 2)}내 도구로 문제 만들고 비교하기</h2>
      <OwnTools key={slot.slot_id} slotId={slot.slot_id} candidateIds={extra} />
    </section>}
    {slot && !ownTools && extra.length > 0 && <section className="live-sec">
      <h2>{num(first + 2)}시험 규모 확인</h2>
      <p className="small muted">고른 내용에 맞춰 몇 문제를 몇 번 풀지 정해 드려요.</p>
      {estimates.some((c) => c.tool_tokens) && <dl className="friendly-facts">
        {estimates.map(({ candidate_id, name, tool_tokens: tokens }) => tokens && (
          <div key={candidate_id} className="contents">
            <dt>{name} · 한 번 풀 때 도구 설명 비용(예상)</dt>
            <dd>{cost(tokens.estimated_description_cost_krw)}</dd>
            <dt>{name} · 한 번 풀 때 전체 비용(지난 실행)</dt>
            <dd>{cost(tokens.observed_trial_cost_krw)}</dd>
          </div>
        ))}
      </dl>}
      {!countMatches && <p className="small muted">요청한 후보 {candidateLimit}개를 선택해 주세요. 현재 {candidateCount}개 선택했어요.</p>}
      <Button onClick={propose} disabled={busy || restrictedSelection || !countMatches || !packFits(fit)}>시험 규모 정하기</Button>
      {proposal?.warnings?.map((w) => <p key={w} className="banner mt-4">{w}</p>)}
    </section>}
    </div>
    {slot && <aside className="card live-summary" aria-labelledby="live-summary-title">
      <h2 id="live-summary-title">이번 비교</h2>
      <dl>
        <div><dt>비교 기준</dt><dd>{baselineName ?? "불러오고 있어요"}</dd></div>
        <div><dt>{wholeAgent ? "상대 에이전트" : "비교할 후보"}</dt>{pickedNames.length ? <dd>{pickedNames.join(" · ")}</dd> : <dd className="is-empty">아직 안 골랐어요</dd>}</div>
        <div><dt>시험 문제</dt>{ownTools ? <dd>내 도구로 만든 문제</dd> : packId ? <dd>세트 #{packId} · {practice ? (smoke ? `연습 ${size}문항` : "연습") : "최종 평가"}</dd> : <dd className="is-empty">아직 안 정했어요</dd>}</div>
      </dl>
      {proposal ? <div className="live-plan"><b>제안된 시험 규모</b>
        <p>{proposal.n_tasks}문제를 {proposal.reps}번씩, 도구 {request?.candidate_ids.length ?? extra.length + 1}개 → 총 {proposal.trials.toLocaleString("ko-KR")}번 풀어요</p>
        {!smoke && <small>문제 종류 {proposal.n_templates}가지</small>}</div>
        : <p className="small muted">{ownTools ? "결과는 왼쪽 아래에 바로 나와요. 저장되지 않으니 필요하면 따로 적어 두세요." : "후보를 고르고 ‘시험 규모 정하기’를 누르면 여기에 나와요."}</p>}
      {proposal && (experimentId
        ? <Button onClick={() => { window.location.href = `/?experiment=${experimentId}`; }}>실행 화면으로 가기</Button>
        : <Button onClick={create} disabled={busy || restrictedSelection || !countMatches}>이대로 저장하기</Button>)}
      {experimentId && <p role="status" className="small muted">저장했어요. 실행은 다음 화면에서 시작해요.</p>}
      <details className="live-tech"><summary>기술 정보</summary><p>에이전트 버전 #{versionId ?? "-"} · 슬롯 #{slot.slot_id} · 기준 후보 #{slot.baseline_candidate_id}{extra.map((id) => ` · 후보 #${id}`).join("")}{packId && ` · 문제 세트 #${packId}`}{experimentId && ` · 실험 #${experimentId}`}</p></details>
    </aside>}
    </div>
  </>;
}
