"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Clock, Target, Wallet } from "lucide-react";
import type { ListCandidatesResponse, PlanProposalRequest, PlanProposalResponse, RegisterAgentResponse } from "@/types/contracts";
import { ApiError, autoCandidates, createExperiment, listAgents, listCandidates, listOpponents, listPackFits, listPacks, makePracticeVersion, proposePlan, registerAgent, registerCandidate, type Agent, type Opponent, type Pack, type PackFit, type SlotBotDraftPreferences } from "../api";
import { getAccount } from "../auth";
import { clearSlotBotDraft, draftMetricLabels, readSlotBotDraft } from "../slotbot-draft";
import { FOCUS_AXES, FOCUS_OPTIONS, saveFocus, type FocusMetric } from "../focus-metrics";
import { OwnTools } from "./own-tools";
import { usePublishSlotBotSetup } from "./slotbot-setup-context";

// 실제 API 로 등록 → 후보 → 계획 제안 → 초안. 입력은 계약 모양 JSON 그대로 (검사는 백엔드가 함).
function parse(text: string): unknown {
  try { return JSON.parse(text); } catch { throw new Error("JSON 형식이 올바르지 않습니다."); }
}

const serviceNames: Record<string, string> = { github: "GitHub", slack: "Slack", db: "DB 지표", ops: "운영 상태·장애", calendar: "변경 일정", queue: "메시지 큐",
  backup: "백업", scheduler: "예약 작업", monitor: "모니터링", billing: "비용", web: "웹 페이지" };
// 서버·예시가 주는 후보 이름을 화면 표기로 맞춘다 (지금 쓰는 도구 26개 → 기존 도구 구성 (26개)). 모르는 이름은 그대로 둔다
const candidateLabel = (name: string) => {
  const m = /^(지금 쓰는 도구|지금 구성|필요한 것만|필요한 도구만|직접 만든 도구)(?: (\d+)개)?$/.exec(name.trim());
  if (!m) return name;
  const head = m[1].startsWith("지금") ? "기존 도구 구성" : m[1].startsWith("필요한") ? "필수 도구 구성" : "사용자 정의 도구";
  return m[2] ? `${head} (${m[2]}개)` : head;
};
// 오른쪽 요약의 기준 줄: 이름에 도구 수가 있으면 수만 적는다
const baselineNote = (name: string) => { const m = /(\d+)개/.exec(name); return m ? `도구 ${m[1]}개` : candidateLabel(name); };
// 다른 사용자의 에이전트 목록을 한 번에 보여 주는 수
const OTHERS_PAGE = 5;
// 우선 표시 지표 카드의 아이콘
const FOCUS_ICONS = { success_rate: Target, cost_per_success: Wallet, latency_p50: Clock } as const;
// 도구가 모두 맞아도 이름표가 없으면 초안을 저장할 때 막힌다
const packFits = (fit?: PackFit | null) => !fit || (fit.matched === fit.read_tools && !fit.unlabeled);

type Candidate = ListCandidatesResponse["candidates"][number];
type Planned = { key: string; proposal?: PlanProposalResponse; request?: PlanProposalRequest; error?: string };
type SectionId = "pack" | "split" | "pick" | "focus";

const practiceSizes = [1, 5, 10, 30];
// 문항은 유형 순서로 오므로, 앞에서만 자르지 않고 고르게 건너뛰며 골라 한 유형에 몰리지 않게 한다.
function spread<T>(items: T[], size: number) {
  return Array.from({ length: size }, (_, i) => items[Math.floor(i * items.length / size)]);
}
// 연습 몇 문항만 한 번씩 푸는 작은 계획으로 줄인다. 통계적으로 충분한 평가가 아니라 연습용으로 명시한 계획이다.
function shapeProposal(proposed: PlanProposalResponse, req: PlanProposalRequest, size: number): PlanProposalResponse {
  if (req.split !== "dev" || size <= 0) return proposed;
  const tasks = spread(proposed.plan.tasks, Math.min(size, proposed.plan.tasks.length));
  return { ...proposed, plan: { ...proposed.plan, tasks: tasks.map((task) => ({ ...task, batch_no: 1 })) as typeof proposed.plan.tasks },
    prereg: size === 1 ? { ...proposed.prereg, max_env_retries: 0 } : proposed.prereg,
    n_tasks: tasks.length, trials: req.candidate_ids.length * tasks.length,
    warnings: [`연습 ${tasks.length}문항을 한 번씩만 푸는 작은 계획입니다. 잘 돌아가는지, 비용이 얼마나 드는지 볼 때만 쓰고 후보로 바꿀지는 최종 평가로 판단하십시오.`] };
}
const krw = (value: number) => value.toLocaleString("ko-KR", { maximumFractionDigits: value < 100 ? 1 : 0 });
const range = (low: number, high: number) => `약 ${krw(low)}${high > low ? `~${krw(high)}` : ""}원`;

type Props = {
  /** 앱 안에서 열 때: 어떤 에이전트 버전의 어떤 자리를 비교할지. 없으면 주소(?version=&slot=)에서 읽는다 */
  target?: { version: number; slot: number };
  /** 앱 안에서 열 때: 위쪽 단계 줄은 앱이 그리므로 이 화면의 단계 표시는 숨긴다 */
  embedded?: boolean;
  /** 저장한 뒤 실행 화면으로 넘기는 방법. 없으면 주소를 옮긴다 */
  onCreated?: (experimentId: number) => void;
};

export function LiveSetup({ target, embedded = false, onCreated }: Props = {}) {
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
  const [planned, setPlanned] = useState<Planned | null>(null);
  const [experimentId, setExperimentId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [candidateList, setCandidateList] = useState<ListCandidatesResponse | null>(null);
  const [candidateError, setCandidateError] = useState("");
  const [practicePick, setPractice] = useState<boolean | null>(null); // 풀 목적. null 은 아직 안 고름
  const [sizePick, setSize] = useState<number | null>(null); // 연습 문항 수. 0이면 전체, null 은 아직 안 고름
  const [skipped, setSkipped] = useState<string[]>([]);
  const [registered, setRegistered] = useState<{ version: number; slot: number } | null>(null);
  const [opponents, setOpponents] = useState<{ slot: number; list: Opponent[] } | null>(null);
  const [opponentError, setOpponentError] = useState("");
  const [opponent, setOpponent] = useState<Opponent | null>(null);
  const [otherLimit, setOtherLimit] = useState(OTHERS_PAGE); // 다른 사용자의 에이전트는 처음에 몇 개만 보여 준다
  const [scrollTo, setScrollTo] = useState<SectionId | null>(null); // 상대를 고르면 다음 칸으로 부드럽게 내려간다
  useEffect(() => {
    if (!scrollTo) return;
    const target = document.getElementById(`lv-${scrollTo}`)?.parentElement;
    target?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
    setScrollTo(null);
  }, [scrollTo]);
  // 펼친 칸. undefined 면 아직 안 고른 첫 칸을 펼치고, null 이면 모두 접는다
  const [open, setOpen] = useState<SectionId | null | undefined>(undefined);
  // 다른 사용자의 에이전트·외부 CLI 에이전트와의 정식 비교는 Plus 전용(dev 464eb629). 로그인 없는 로컬 모드는 막지 않는다
  const [externalAllowed, setExternalAllowed] = useState(false);
  const [subscriptionRequired, setSubscriptionRequired] = useState(false);
  const [draft, setDraft] = useState<SlotBotDraftPreferences | null>(null);
  const [draftOwner, setDraftOwner] = useState<string | null>(null);
  const [draftNotice, setDraftNotice] = useState("");
  const [draftAgents, setDraftAgents] = useState<Agent[] | null>(null);
  const [draftAgentError, setDraftAgentError] = useState("");
  const [focusPick, setFocusPick] = useState<FocusMetric[]>([]); // 중요하게 볼 지표. 비어 있으면 아직 안 고름
  const candidateCount = extra.length;
  const candidateLimit = draft?.candidate_count ?? 2;
  const countMatches = !draft?.candidate_count || candidateCount === draft.candidate_count;
  const locked = busy || experimentId !== null; // 저장한 뒤 실행 화면으로 넘어가는 동안은 바꾸지 않는다

  useEffect(() => {
    let current = true;
    let generation = 0;
    let initialOwner: string | null | undefined;
    const fromDraft = new URLSearchParams(window.location.search).get("slotbot-draft") === "1";
    if (fromDraft) setDraftNotice("초안 조건을 불러오고 있습니다.");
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
          if (imported?.metrics?.length) setFocusPick(FOCUS_OPTIONS.map((o) => o.id).filter((id) => imported.metrics!.includes(id)));
          setDraftNotice(imported ? "" : "전달된 초안 조건이 없거나 만료되었습니다. SlotBot에서 다시 전달해 주십시오.");
        } else if (owner !== initialOwner) {
          if (initialOwner) clearSlotBotDraft(initialOwner);
          setDraft(null); setDraftOwner(null); setDraftAgents(null); setRegistered(null); setAgent(null); setSlotId(null);
          setExtra([]); setCandidateList(null); setOpponent(null); setPlanned(null); setExperimentId(null); setOpen(undefined);
          setDraftNotice("로그인 계정이 변경되었습니다. SlotBot에서 다시 전달해 주십시오.");
        }
      }).catch(() => { if (current && seq === generation) {
        setExternalAllowed(false);
        if (fromDraft) { setDraft(null); setDraftOwner(null); setDraftAgents(null); setDraftNotice("로그인 상태를 확인하지 못했습니다. SlotBot에서 다시 전달해 주십시오."); }
      } });
    };
    void refresh();
    window.addEventListener("focus", refresh);
    return () => { current = false; window.removeEventListener("focus", refresh); };
  }, []);

  const targetVersion = target?.version, targetSlot = target?.slot;
  useEffect(() => {
    if (!draftOwner) return;
    let current = true;
    listAgents().then(found => { if (current) setDraftAgents(found.filter(a => !a.archived && a.agent_version_id && a.slots?.length)); },
      (err: Error) => { if (current) setDraftAgentError(err.message); });
    return () => { current = false; };
  }, [draftOwner]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const version = targetVersion ?? Number(params.get("version")), slot = targetSlot ?? Number(params.get("slot"));
    if (Number.isSafeInteger(version) && version > 0 && Number.isSafeInteger(slot) && slot > 0) {
      setRegistered({ version, slot });
      setSlotId(slot);
    }
  }, [targetVersion, targetSlot]);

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
  const needsPracticeTools = !ownTools && !!fit && (!packFits(fit) || !fit.read_tools) && versionId !== practiceVersion;
  // "에이전트 전체" 자리면 도구 후보 대신 겨룰 상대 에이전트를 고른다
  const agentSlot = agent?.slots.find((s) => s.slot_id === slotId);
  const wholeAgent = agentSlot ? agentSlot.service === null : carriedBaseline?.component_kind === "whole_agent";
  // 목적은 어느 비교든 직접 고른다. 에이전트 비교는 전체 문항이면 수십만 원까지 들 수 있어, 연습을 고르면 5문항을 기본으로 둔다
  const practice = practicePick;
  const size = practice ? sizePick ?? (wholeAgent ? 5 : 0) : 0;
  const smoke = size > 0;
  const purposeChosen = practice !== null;
  // 고른 중점 지표는 늘 SlotBot 에 넘기고, SlotBot 초안으로 왔으면 고른 후보·목표도 함께 넘긴다
  usePublishSlotBotSetup(purposeChosen && !smoke && versionId && slot && extra.length > 0 && countMatches && Number.isSafeInteger(Number(packId)) && Number(packId) > 0
    ? { agent_version_id: versionId, slot_id: slot.slot_id, pack_version_id: Number(packId), split: practice ? "dev" : "held",
      ...(focusPick.length ? { focus: focusPick.map((m) => FOCUS_AXES[m]) } : {}),
      ...(draft ? {selected_candidate_ids: extra, initial_goal: draft.goal} : {}) } : null);
  const opponentList = opponents && opponents.slot === slotId ? opponents.list : null;
  // 에이전트끼리 비교는 내 다른 에이전트와도 Plus 전용(①, 12/27). Free 는 서버가 빈 목록을 주므로 '아직 없어요' 대신 Plus 안내를 띄운다
  const shownOpponents = externalAllowed ? opponentList ?? [] : [];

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
  const slotCandidates = candidateList && candidateList.slot_id === slotId ? candidateList.candidates : [];
  const saved = slotCandidates.filter((candidate) => !candidate.is_baseline);
  const baseline = slotCandidates.find((candidate) => candidate.is_baseline);
  const restrictedSelection = !externalAllowed && saved.some((c) => c.requires_subscription && extra.includes(c.candidate_id));
  let rawExternal = false;
  try { const spec = JSON.parse(candidateJson)?.component_spec; rawExternal = spec?.run_by === "cli" && spec?.kind === "whole_agent"; } catch { /* 형식 오류는 추가할 때 알려 준다 */ }

  // 고른 것이 다 갖춰지면 시험 규모를 바로 받아 온다. 고른 것이 바뀌면 열쇠가 달라져 이전 계획은 쓰지 않는다
  const packNumber = Number(packId);
  const planKey = versionId && slot && Number.isSafeInteger(packNumber) && packNumber > 0 && extra.length > 0 && !restrictedSelection && purposeChosen && countMatches && !ownTools && packFits(fit)
    ? JSON.stringify({ size, req: { agent_version_id: versionId, slot_id: slot.slot_id, pack_version_id: packNumber,
      candidate_ids: [slot.baseline_candidate_id, ...extra], ...(practice && { split: "dev", ...(smoke && { reps: 1 }) }) } })
    : "";
  useEffect(() => {
    if (!planKey) return;
    const { req, size: n } = JSON.parse(planKey) as { req: PlanProposalRequest; size: number };
    let current = true;
    const timer = window.setTimeout(() => {
      proposePlan(req).then(
        (proposed) => { if (current) setPlanned({ key: planKey, proposal: shapeProposal(proposed, req, n), request: req }); },
        (reason: Error) => {
          if (!current) return;
          setPlanned({ key: planKey, error: reason.message });
          if (reason instanceof ApiError && reason.code === "subscription_required") { setSubscriptionRequired(true); setExternalAllowed(false); }
        },
      );
    }, 250);
    return () => { current = false; window.clearTimeout(timer); };
  }, [planKey]);
  const plan = planned && planned.key === planKey ? planned : null;
  const proposal = plan?.proposal ?? null;
  const request = plan?.request ?? null;
  const planning = !!planKey && !plan;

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
    setExtra([]); setSkipped([]); setExperimentId(null); setOpen(undefined);
  });
  // 등록한 버전은 그대로 두고, 도구만 연습 도구로 바꾼 새 버전으로 이어 간다
  const usePracticeTools = () => act(async () => {
    if (!slot) return;
    const made = await makePracticeVersion(slot.slot_id, packNumber);
    const before = agentSlot ?? { service: wholeAgent ? null : undefined, access: undefined };
    const next = made.slots.find((s) => s.comparable && s.service === before.service && (s.access ?? null) === (before.access ?? null))
      ?? made.slots.find((s) => s.comparable && s.service !== null) ?? made.slots.find((s) => s.comparable);
    if (!next) throw new Error("바꾼 버전에서 비교할 수 있는 부분을 찾지 못했습니다.");
    setAgent(made); setPracticeVersion(made.agent_version_id); chooseSlot(made.agent_version_id, next.slot_id);
  });
  const chooseSlot = (version: number, id: number) => {
    setRegistered({ version, slot: id }); setSlotId(id); setExtra([]); setOpponent(null); setSkipped([]);
    setCandidateList(null); setPlanned(null); setExperimentId(null); setOpen(undefined);
    const url = new URL(window.location.href);
    url.searchParams.set("version", String(version)); url.searchParams.set("slot", String(id));
    window.history.replaceState(null, "", url); // 새로 고쳐도 바꾼 버전으로 이어진다
  };
  const addCandidate = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주십시오.");
    const { candidate_id } = await registerCandidate(slot.slot_id, parse(candidateJson) as never);
    setExtra((prev) => [...prev, candidate_id]); setCandidateJson(""); setOpen("pick");
  });
  const makeCandidates = () => act(async () => {
    if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주십시오.");
    if (!pack) throw new Error("평가팩을 골라 주십시오.");
    const made = await autoCandidates(slot.slot_id, pack.pack_version_id);
    // 초안이 요청한 후보 수보다 많이 만들어지면 어느 것을 쓸지 짐작하지 않고 직접 고르게 둔다
    setExtra(made.candidates.length > candidateLimit ? [] : made.candidates.map((candidate) => candidate.candidate_id)); setSkipped(made.skipped); setOpen("pick");
    setExperimentId(null);
    setCandidateList(await listCandidates(slot.slot_id));
  });
  // 상대를 후보로 등록. 같은 상대를 다시 고르면 요청과 키가 같아 서버가 전에 만든 후보 번호를 그대로 준다
  // 고른 것은 바로 표시하고, 등록에 실패하면 전에 고른 상대로 되돌린다
  const pickOpponent = (picked: Opponent) => {
    if (!externalAllowed) return;
    const before = { opponent, extra };
    setOpponent(picked); setExtra([]);
    if (ownTools) setOpen("pick"); else { setOpen("focus"); setScrollTo("focus"); }
    return act(async () => {
      try {
        if (!slot) throw new Error("바꿔 볼 부분을 먼저 골라 주십시오.");
        const id = picked.agent_version_id;
        const { candidate_id } = await registerCandidate(slot.slot_id, {
          label: `V${id}`, name: picked.name, idempotency_key: `opponent-${slot.slot_id}-${id}`,
          component_spec: { schema_version: 1, kind: "whole_agent", run_by: "engine", agent_version_id: id },
        } as never);
        setExtra([candidate_id]);
        setCandidateList(await listCandidates(slot.slot_id));
      } catch (e) {
        setOpponent(before.opponent); setExtra(before.extra); setOpen("pick");
        throw e;
      }
    });
  };
  function toggleCandidate(id: number) {
    setExtra((prev) => prev.includes(id) ? prev.filter((item) => item !== id) : prev.length < candidateLimit ? [...prev, id] : prev);
    setOpen("pick");
  }
  // 저장하고 바로 실행 화면으로 넘어간다
  const create = () => act(async () => {
    if (!proposal || !request) return;
    if (!countMatches || (draft?.candidate_count && request.candidate_ids.length !== candidateLimit + 1)) throw new Error("초안의 후보 수를 확인해 주십시오.");
    const { experiment_id } = await createExperiment({
      agent_version_id: request.agent_version_id, slot_id: request.slot_id, pack_version_id: request.pack_version_id,
      candidates: request.candidate_ids, reps: proposal.reps, prereg: proposal.prereg, plan: proposal.plan,
      proposal: { request, as_of: proposal.as_of },
    } as never);
    setExperimentId(experiment_id);
    saveFocus(experiment_id, focusPick);
    if (onCreated) onCreated(experiment_id);
    else window.location.href = `/?experiment=${experiment_id}`;
  });

  const plusOnly = (text: string) => <p className="banner">{text} <a href="/pricing">Plus 구독 안내</a></p>;
  const jsonField = <details className="live-json"><summary>사용자 정의 후보 등록 (JSON)</summary>
    <div className="field"><label htmlFor="candidate-json">후보 등록 요청 (register_candidate_request)</label><textarea id="candidate-json" rows={6} value={candidateJson} onChange={(e) => setCandidateJson(e.target.value)} placeholder='{"label": "B", "name": "...", "component_spec": {...}}' /></div>
    {rawExternal && !externalAllowed && plusOnly("외부 CLI 에이전트 평가는 Plus 전용입니다.")}
    <Button onClick={addCandidate} disabled={locked || !candidateJson.trim() || extra.length >= candidateLimit || (rawExternal && !externalAllowed)}>후보 추가</Button>
  </details>;
  const baselineName = carriedBaseline?.name ?? baseline?.name;
  const pickedNames = slotCandidates.filter((c) => extra.includes(c.candidate_id)).map((c) => candidateLabel(c.name));
  const facts = (candidate: Candidate) => {
    const tokens = candidate.tool_tokens;
    if (!tokens) return null;
    const base = baseline?.tool_tokens?.initial_tokens;
    const shorter = !candidate.is_baseline && base && tokens.initial_tokens < base ? Math.round((1 - tokens.initial_tokens / base) * 100) : 0;
    return <span className="lv-facts">
      <span className="lv-tokens"><small>도구 설명</small>
        <span>{tokens.approximate ? "약 " : ""}<b>{tokens.initial_tokens.toLocaleString("ko-KR")}</b>토큰{tokens.max_tokens > tokens.initial_tokens && <span className="muted"> (검색하면 최대 {tokens.max_tokens.toLocaleString("ko-KR")})</span>}</span></span>
      {tokens.observed_trial_cost_krw && <span>한 번 풀 때 {range(...tokens.observed_trial_cost_krw)} (지난 실행)</span>}
      {shorter > 0 && <span className="lv-good">도구 설명 {shorter}% 짧습니다</span>}
    </span>;
  };
  function toggleFocus(id: FocusMetric) {
    setFocusPick((prev) => prev.includes(id) ? prev.filter((item) => item !== id) : FOCUS_OPTIONS.map((o) => o.id).filter((m) => m === id || prev.includes(m)));
    setOpen("focus");
  }
  const focusText = FOCUS_OPTIONS.filter((o) => focusPick.includes(o.id)).map((o) => o.title).join(" · ");
  const purposeText = practice ? (smoke ? `연습 ${size}문항 · 한 번씩` : "연습 문항 전체") : "최종 평가 문항";
  // 지난 실행 비용이 모든 후보에 있을 때만 전체 비용을 어림한다
  const totalCost = (() => {
    if (!proposal || !request) return null;
    const costs = request.candidate_ids.map((id) => slotCandidates.find((c) => c.candidate_id === id)?.tool_tokens?.observed_trial_cost_krw);
    if (costs.some((cost) => !cost)) return null;
    const each = proposal.trials / request.candidate_ids.length;
    return range(costs.reduce((sum, cost) => sum + cost![0], 0) * each, costs.reduce((sum, cost) => sum + cost![1], 0) * each);
  })();

  // 화면 칸. 에이전트를 여기서 등록하는 경우에만 등록 칸이 1번이 된다
  const sections: { id: SectionId; title: string; short: string; value: string; done: boolean; optional?: boolean; warn?: string; body: () => ReactNode }[] = slot ? [
    { id: "pack", title: "평가팩", short: "평가팩", value: ownTools ? "내 도구로 만든 문제" : pack ? [pack.name, pack.version].filter(Boolean).join(" ") : "", done: ownTools || (!!pack && packFits(fit)),
      warn: !ownTools && pack && !packFits(fit) ? "연습 도구로 바꿔야 시작할 수 있습니다" : undefined, body: () => <>
      {registered && agent && <div className="field"><label htmlFor="practice-slot">바꿔 볼 부분</label>
        <select id="practice-slot" value={slotId ?? ""} disabled={locked} onChange={(e) => chooseSlot(agent.agent_version_id, Number(e.target.value))}>
          {agent.slots.filter((s) => s.comparable).map((s) => <option key={s.slot_id} value={s.slot_id}>{s.name}</option>)}
        </select></div>}
      <p className="small muted lv-lead">후보들이 똑같이 풀 문제 묶음입니다. 지금은 IT 운영 업무만 정식으로 비교합니다.</p>
      {packError && <p role="alert" className="err">평가팩 목록을 불러오지 못했습니다. {packError}</p>}
      {!packs && !packError && <p role="status" className="small muted">평가팩을 불러오고 있습니다.</p>}
      {packs?.length === 0 && <p role="status">지금 쓸 수 있는 평가팩이 없습니다.</p>}
      {!!packs?.length && <fieldset className="lv-choices" disabled={locked}>
        <legend className="sr-only">평가팩</legend>
        {packs.map((item) => <label key={item.pack_version_id} className="lv-choice">
          <input type="radio" name="pack" value={item.pack_version_id} checked={packId === String(item.pack_version_id)}
            onChange={() => { setPackId(String(item.pack_version_id)); if (smoke && size > item.dev_tasks) setSize(0); setOpen(undefined); }} />
          <span><b>{item.name}</b> <span className="small muted">{item.version}</span>
            <span className="lv-facts"><span>최종 평가 {item.held_tasks}문항</span><span>연습 {item.dev_tasks}문항</span>{!!item.task_types && <span>문제 종류 {item.task_types}가지</span>}
              {!!item.services?.length && <span>{item.services.map((name) => serviceNames[name] ?? name).join(", ")}</span>}
              {!packFits(fitOf(item.pack_version_id)) && <span>내 도구와 안 맞습니다</span>}</span></span>
        </label>)}
      </fieldset>}
      {pack && !ownTools && <div className="small mt-4" aria-label="고른 문제 세트 소개" role="group">
          {!!pack.examples?.length && <><p className="mt-1"><b>이런 문제가 나옵니다</b> (연습 문항의 예)</p>
            <ul className="list-disc pl-5">{pack.examples.map((text) => <li key={text}>{text.replace(/\{[^{}]+\}/g, "○○")}</li>)}</ul></>}
          {fit && packFits(fit) && fit.read_tools > 0 && <p role="status" className="mt-1">내 조회 도구 {fit.read_tools}개를 모두 쓸 수 있습니다.</p>}
          {fit === null && <p role="status" className="mt-1 muted">내 도구와 맞는지는 여기서 미리 알 수 없습니다.</p>}
          {needsPracticeTools && fit && <div className="banner mt-2" role="group" aria-label="연습 도구로 바꾸기">
            <p><b>이 문제 세트는 연습 도구로 풉니다.</b> {!fit.read_tools ? "이 에이전트에는 이 문제를 풀 때 쓸 조회 도구가 없습니다."
              : fit.matched < fit.read_tools ? `내 조회 도구 ${fit.read_tools}개 중 ${fit.read_tools - fit.matched}개가 연습 도구와 달라서(${fit.mismatched.join(", ")}${fit.read_tools - fit.matched > fit.mismatched.length ? " 등" : ""}) 그대로는 시작할 수 없습니다.`
              : `하는 일 이름표가 없는 도구가 ${fit.unlabeled}개 있어서 그대로는 시작할 수 없습니다.`}</p>
            <p className="mt-1">도구만 연습 도구로 바꾸면 시작할 수 있습니다. 지시문과 모델은 그대로 쓰고, 처음 등록한 버전도 지워지지 않습니다.</p>
            <p className="mt-1">결과는 내 지시문과 모델이 <b>연습 도구로</b> 얼마나 잘 푸는지입니다. 내 도구의 성능은 아닙니다. 지시문에 내 도구 이름이 적혀 있으면 점수가 낮게 나올 수 있습니다.</p>
            <Button className="mt-2" type="button" onClick={usePracticeTools} disabled={locked}>연습 도구로 바꿔서 계속하기</Button></div>}
          {practiceVersion !== null && versionId === practiceVersion && <p role="status" className="mt-1">연습 도구로 바꾼 새 버전 #{practiceVersion}으로 이어 갑니다. 결과는 연습 도구 기준입니다.</p>}
        </div>}
        {ownAllowed && <label className="opt mt-2"><input type="checkbox" checked={ownTools} disabled={locked} onChange={(e) => { setOwnTools(e.target.checked); setOpen(undefined); }} />
          <span>내 도구로 만든 문제로 시험하기 <span className="small muted">문제 세트가 내 도구와 안 맞을 때 씁니다. 채택 판정은 나오지 않습니다.</span></span></label>}
    </> },
    ...(ownTools ? [] : [{ id: "split" as const, title: "평가 목적", short: "평가 목적", value: practice === null ? "" : purposeText, done: practice !== null, body: () => <>
      <fieldset className="lv-choices lv-two" disabled={locked}>
        <legend className="sr-only">평가 목적</legend>
        {[{ dev: false, title: "최종 평가 문항", note: wholeAgent ? "어느 에이전트가 나은지 결정할 때 고릅니다. 문항이 많아 비용이 큽니다." : "후보로 바꿀지 결정할 때 고릅니다." },
          { dev: true, title: "연습 문항", note: wholeAgent ? "적은 비용으로 먼저 비교해 볼 때 고릅니다." : "틀린 문제를 보면서 후보를 다듬을 때 고릅니다." }].map(({ dev, title, note }) =>
          <label key={title} className="lv-choice">
            <input type="radio" name="split" checked={practice === dev} onChange={() => { setPractice(dev); setSize(null); setOpen(dev ? "split" : undefined); }} />
            <span><b>{title}</b><span className="lv-note">{note}</span></span>
          </label>)}
      </fieldset>
      {practice && <fieldset className="lv-sizes" disabled={locked} aria-describedby="practice-size-note">
        <legend>연습 문항 수</legend>
        <div>{[0, ...practiceSizes].map((n) => <label key={n} className="lv-chip">
          <input type="radio" name="practice-size" value={n} checked={size === n} onChange={() => setSize(n)} />
          <span>{n ? `${n}문항` : `전체${pack ? ` ${pack.dev_tasks}문항` : ""}`}</span>
        </label>)}</div>
        <p id="practice-size-note" className="small muted">{smoke ? `${size}문항을 한 번씩만 풉니다. 잘 돌아가는지, 비용이 얼마나 드는지 먼저 볼 때 좋습니다.` : "적은 문항으로 먼저 해 보고 늘릴 수 있습니다. 문항이 적을수록 비용은 줄지만 결과는 덜 정확합니다."}</p>
      </fieldset>}
    </> }]),
    wholeAgent ? { id: "pick", title: "다른 에이전트와 비교", short: "상대 에이전트", value: pickedNames.join(" · "), done: extra.length > 0 && externalAllowed, body: () => <>
      <div className="banner opponent-note"><p>두 에이전트 모두 내 에이전트의 도구로 문제를 풉니다. 상대에게서는 모델, 지시문, 역할만 가져옵니다.</p><p>다른 사용자의 지시문은 보여 주지 않습니다.</p></div>
      {!externalAllowed ? <div className="banner plus-gate"><b>Plus 구독 회원만 쓸 수 있습니다</b><p>다른 에이전트와 비교(내 다른 에이전트 포함)와 외부 에이전트 평가는 Plus 구독 회원만 이용할 수 있습니다. 도구나 지시문을 바꾸는 비교는 Free에서도 그대로 쓸 수 있습니다.</p><a className="underline" href="/pricing">Plus 요금제 보기</a></div>
        : opponentError ? <div role="alert" className="err">{opponentError}</div>
        : !opponentList ? <p role="status" className="small muted">비교할 수 있는 에이전트를 불러오고 있습니다.</p>
        : !shownOpponents.length ? <div className="howto"><b>비교할 수 있는 에이전트가 아직 없습니다</b><p className="small muted">내 에이전트의 도구와 역할 구성이 맞는 에이전트만 보입니다. 다른 에이전트를 등록하면 여기에 나옵니다.</p></div>
        : <div className="opponent-groups" role="group" aria-labelledby="opponent-pick">
          <p id="opponent-pick" className="opponent-pick">비교할 에이전트</p>
          {([[true, "내 에이전트"], [false, "다른 사용자의 에이전트"]] as const).map(([own, title]) => {
          const group = shownOpponents.filter((item) => item.own === own);
          // 다른 사용자의 에이전트는 5개씩 더 보여 주고, 접어도 고른 상대는 목록에 남긴다
          const limit = own ? group.length : otherLimit, allShown = limit >= group.length;
          const visible = group.filter((item, i) => i < limit || item.agent_version_id === opponent?.agent_version_id);
          return group.length > 0 && <fieldset key={title} disabled={locked} className="opponent-group lv-choices">
            <legend>{title} <span className="small muted">{group.length}개</span></legend>
            {visible.map((item) => <label key={item.agent_version_id} className="lv-choice">
              <input type="radio" name="opponent" checked={opponent?.agent_version_id === item.agent_version_id} onChange={() => pickOpponent(item)} />
              <span><b>{item.name}</b> <span className="small muted">버전 #{item.agent_version_id}</span></span>
            </label>)}
            {!own && group.length > OTHERS_PAGE && <div className="opponent-more"><Button type="button" variant="outline" size="sm" onClick={() => setOtherLimit(allShown ? OTHERS_PAGE : limit + OTHERS_PAGE)}>
              {allShown ? "접기" : `더보기 (${Math.min(OTHERS_PAGE, group.length - limit)}개 더)`}</Button>
              {!allShown && <span className="small muted">{group.length}개 중 {visible.length}개 표시</span>}</div>}
          </fieldset>;
        })}</div>}
      {opponent && extra.length > 0 && <p role="status" className="small muted mt-2">상대: {opponent.name} (후보 #{extra[0]})</p>}
      {externalAllowed && jsonField}
    </> } : { id: "pick", title: "비교 후보", short: "비교 후보", value: pickedNames.join(" · "), done: extra.length > 0 && countMatches, body: () => <>
      <p className="small muted lv-lead">지금 쓰는 구성을 기준으로, 고른 후보가 더 나은지 봅니다. {draft?.candidate_count ? `SlotBot 초안대로 후보 ${candidateLimit}개를 골라 주십시오.` : "최대 2개까지 고를 수 있습니다."}</p>
      {/* 기준과 후보를 같은 모양으로 나란히 두어 무엇과 무엇을 비교하는지 한눈에 보이게 한다 */}
      {(baseline || saved.length > 0) && <div className={`lv-vs${saved.length ? "" : " is-solo"}`}>
        {baseline && <div className="lv-side lv-base"><span className="lv-tag">기준</span>
          <p className="lv-name"><b>{candidateLabel(baseline.name)}</b> <span className="small muted">{baseline.label}</span></p>{facts(baseline)}</div>}
        {baseline && saved.length > 0 && <span className="lv-vs-mark" aria-hidden="true">vs</span>}
        {saved.length > 0 && <fieldset className="lv-choices" disabled={locked}>
          <legend className="sr-only">비교할 후보 고르기</legend>
          {saved.map((candidate) => {
            const on = extra.includes(candidate.candidate_id);
            return <label key={candidate.candidate_id} className="lv-choice lv-check lv-side">
              <input type="checkbox" checked={on} disabled={!on && (extra.length >= candidateLimit || (!!candidate.requires_subscription && !externalAllowed))} onChange={() => toggleCandidate(candidate.candidate_id)} />
              <span className="lv-tag">후보</span>
              <span className="lv-name"><b>{candidateLabel(candidate.name)}</b> <span className="small muted">{candidate.label}</span>{candidate.requires_subscription && <span className="small muted"> · Plus 전용</span>}</span>{facts(candidate)}
            </label>;
          })}
        </fieldset>}
      </div>}
      <div className="lv-make">
        <Button variant={saved.length ? "outline" : "default"} onClick={makeCandidates} disabled={locked || !pack}>후보 자동 생성</Button>
        <span className="small muted">{pack ? "필요할 때 도구를 검색해서 쓰는 후보와, 시험에 필요한 도구만 남긴 후보를 만들어 드립니다." : "평가팩을 고르면 만들 수 있습니다."}</span>
      </div>
      {skipped.map((reason) => <p key={reason} role="status" className="small muted mt-2">{reason}</p>)}
      {jsonField}
      {candidateError && !registered && <p role="status">{candidateError}</p>}
    </> },
    ...(ownTools ? [] : [{ id: "focus" as const, title: "우선 표시 지표", short: "우선 표시 지표", value: focusText, done: focusPick.length > 0, optional: true, body: () => <>
      <p className="small muted lv-lead">결과 화면에서 고른 지표를 먼저 보여 드립니다.<br />여러 개를 고를 수 있고, 고르지 않아도 저장할 수 있습니다. 채택 판정 방식은 바뀌지 않습니다.</p>
      <fieldset className="lv-choices lv-three" disabled={locked}>
        <legend className="sr-only">중요하게 볼 지표</legend>
        {FOCUS_OPTIONS.map((option) => { const Icon = FOCUS_ICONS[option.id]; return <label key={option.id} className="lv-choice lv-check lv-focus">
          <span className="lv-focus-top"><input type="checkbox" checked={focusPick.includes(option.id)} onChange={() => toggleFocus(option.id)} /><Icon size={16} aria-hidden="true" /></span>
          <b>{option.title}</b><span className="lv-note">{option.note}</span>
        </label>; })}
      </fieldset>
      {draft?.metrics?.length ? <p className="small muted mt-2">SlotBot 초안의 중점 지표로 미리 골라 두었습니다.</p> : null}
    </> }]),
  ] : [];
  const firstNumber = registered ? 1 : 2;
  const gated = wholeAgent && !externalAllowed;
  const autoOpen = gated ? "pick" : needsPracticeTools ? "pack" : sections.find((section) => !section.done && !section.optional)?.id ?? null;
  const openId = open === undefined ? autoOpen : open;

  return <>
    <div className="screen-title"><h1 tabIndex={-1}>{wholeAgent ? "에이전트 비교 만들기" : "비교 만들기"}</h1></div>
    {!embedded && <ol className="live-steps" aria-label="진행 단계">
      <li className={registered || agent ? "done" : "on"}><i aria-hidden="true">{registered || agent ? "✓" : 1}</i>에이전트 등록</li>
      <li className={registered || agent ? "on" : ""} aria-current={registered || agent ? "step" : undefined}><i aria-hidden="true">2</i>비교 만들기</li>
      <li><i aria-hidden="true">3</i>실행</li><li><i aria-hidden="true">4</i>결과</li>
    </ol>}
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
      <p className="small muted">요청한 지표는 비교의 중점 사항이며 기존 평가 지표와 통계 판정 방식은 그대로 유지합니다. 에이전트와 후보를 직접 고른 뒤 시험 규모를 확인하고 저장해 주십시오. 아직 저장하거나 실행하지 않았습니다.</p>
      <div className="field"><label htmlFor="slotbot-draft-agent">등록된 기준 에이전트와 비교 부분</label>
        <select id="slotbot-draft-agent" disabled={locked || !draftAgents?.length} value={registered ? `${registered.version}:${registered.slot}` : ""} onChange={e => {
          const [version, id] = e.target.value.split(":").map(Number);
          if (!draftAgents?.some(a => a.agent_version_id === version && a.slots?.some(s => s.id === id))) return;
          setRegistered({version, slot: id}); setAgent(null); setSlotId(id); setExtra([]); setOpponent(null); setCandidateList(null); setPlanned(null); setExperimentId(null); setSkipped([]); setOpen(undefined);
        }}>
          <option value="">직접 골라 주십시오</option>
          {draftAgents?.flatMap(a => (a.slots ?? []).map(s => <option key={`${a.agent_version_id}:${s.id}`} value={`${a.agent_version_id}:${s.id}`}>{a.name} · {s.name}</option>))}
        </select>
        {draftAgentError && <p role="alert">등록된 에이전트를 불러오지 못했습니다. {draftAgentError}</p>}
        {draftAgents?.length === 0 && <p>등록된 비교 가능 에이전트가 없습니다. <a href="/?view=agents">내 에이전트</a>에서 등록해 주십시오.</p>}
      </div>
      <Button variant="outline" type="button" disabled={locked} onClick={() => { if (draftOwner) clearSlotBotDraft(draftOwner); setDraft(null); setDraftOwner(null); setPlanned(null); setExperimentId(null); }}>전달된 조건 해제</Button>
    </section>}
    <div className="live-layout"><div className="lv-main">
    {!registered && !draft && <section className="lv-sec is-open">
      <div className="lv-head"><h2><span className="lv-n" aria-hidden="true">1</span>에이전트 등록</h2></div>
      <div className="lv-body">
        <div className="field"><label htmlFor="agent-json">등록 요청 (register_agent_request)</label><textarea id="agent-json" rows={8} value={agentJson} onChange={(e) => setAgentJson(e.target.value)} placeholder='{"name": "...", "version": {...}}' /></div>
        <Button onClick={register} disabled={locked || !agentJson.trim()}>등록</Button>
        {agent && <div className="field mt-4"><label htmlFor="slot">바꿔 볼 부분</label><select id="slot" value={slotId ?? ""} onChange={(e) => { setSlotId(Number(e.target.value)); setExtra([]); setSkipped([]); setOpen(undefined); }}>
          {agent.slots.map((s) => <option key={s.slot_id} value={s.slot_id} disabled={!s.comparable}>{s.name}{s.service ? ` · ${s.service}/${s.access}` : ""}{s.comparable ? "" : ` (비교할 수 없습니다: ${s.not_comparable_reason ?? ""})`}</option>)}
        </select></div>}
      </div>
    </section>}
    {registered && candidateError && <p role="alert" className="err">{candidateError}</p>}
    {registered && !candidateError && !carriedBaseline && <p role="status" className="small muted">지금 쓰는 구성을 불러오고 있습니다.</p>}
    {sections.map((section, index) => {
      const isOpen = openId === section.id, done = section.done && !isOpen;
      return <section key={section.id} className={`lv-sec${isOpen ? " is-open" : ""}${done ? " is-done" : ""}`}>
        <div className="lv-head">
          <h2><button type="button" aria-expanded={isOpen} aria-controls={`lv-${section.id}`} onClick={() => setOpen(isOpen ? null : section.id)}>
            <span className="lv-n" aria-hidden="true">{done ? "✓" : firstNumber + index}</span>{section.title}
          </button></h2>
          {!isOpen && <span className="lv-val">{section.value || <span className="muted">{section.optional ? "선택 사항" : "필수"}</span>}{section.warn && <span className="lv-val-warn">확인 필요</span>}<span className="lv-change" aria-hidden="true">{section.warn ? "확인하기" : section.value ? "변경하기" : "선택하기"}</span></span>}
        </div>
        <div id={`lv-${section.id}`} className="lv-body" hidden={!isOpen}>{section.body()}</div>
      </section>;
    })}
    {/* 통계 안내는 긴 문단이라 좁은 요약 칸 대신 넓은 왼쪽에 둔다 */}
    {!ownTools && proposal?.warnings?.map((w) => <p key={w} className="banner lv-warn">{w}</p>)}
    {slot && ownTools && <section className="lv-sec is-open">
      <div className="lv-head"><h2><span className="lv-n" aria-hidden="true">{firstNumber + sections.length}</span>내 도구로 문제 만들고 비교하기</h2></div>
      <div className="lv-body"><OwnTools key={slot.slot_id} slotId={slot.slot_id} candidateIds={extra} /></div>
    </section>}
    </div>
    {slot && <aside className="card live-summary" aria-labelledby="live-summary-title">
      <div className="lv-sum-head">
        <h2 id="live-summary-title">비교 설계 요약</h2>
        {gated && <p role="status" className="small muted">Plus 구독 회원만 저장할 수 있습니다</p>}
      </div>
      {ownTools ? <p className="small muted">결과는 왼쪽 아래에 바로 나옵니다. 저장되지 않으니 필요하면 따로 적어 두십시오.</p> : <>
      {/* 왼쪽 칸 순서 그대로 한 줄씩 둔다. 체크 표시와 남은 개수가 진행 막대를 대신한다. 칸은 왼쪽에서 연다 */}
      <ol className="lv-checklist">
        {sections.map((section) => { const ok = section.done && !!section.value; return <li key={section.id} className={ok ? "is-done" : "is-todo"}>
          <span className="lv-mark" aria-hidden="true">{ok ? "✓" : ""}</span>
          <div><small>{section.short}</small>
            {ok ? <b>{section.value}</b> : <b className="is-empty">{section.value || (section.optional ? "선택 사항" : "미선택")}</b>}
            {!ok && section.warn && <span className="lv-row-note lv-row-warn">{section.warn}</span>}
            {section.id === "pick" && <span className="lv-row-note">{wholeAgent ? "내 에이전트는 지금 구성 그대로 씁니다" : `기준 구성: ${baselineName ? baselineNote(baselineName) : "불러오고 있습니다"}`}</span>}
          </div></li>; })}
      </ol>
      <div className="live-plan" aria-live="polite">
        {proposal ? <>
          <dl className="live-plan-list">
            <div><dt>풀이 횟수</dt><dd><b>{proposal.trials.toLocaleString("ko-KR")}번</b></dd></div>
            <div><dt>계산</dt><dd>{wholeAgent ? "에이전트 2" : `기준·후보 ${request?.candidate_ids.length ?? extra.length + 1}`} × 문제 {proposal.n_tasks} × 반복 {proposal.reps}</dd></div>
            {!smoke && <div><dt>문제 유형</dt><dd>{proposal.n_templates}가지</dd></div>}
          </dl>
          <p className="small muted">{totalCost ? `예상 비용 ${totalCost} (지난 실행 기준)` : "비용은 실행 전 승인 화면에서 확인합니다."}</p>
        </> : planning ? <p role="status" className="small muted">몇 번 푸는지 계산하고 있습니다.</p>
          : plan?.error ? <p role="alert" className="err">{plan.error}</p>
          : !countMatches && extra.length > 0 ? <p className="small muted">요청한 후보 {candidateLimit}개를 골라 주십시오. 지금 {candidateCount}개 골랐습니다.</p>
          : <p className="small muted">다 고르면 몇 번 푸는지 바로 계산해 드립니다.</p>}
      </div>
      {/* 저장한 뒤 뒤로 가기로 돌아온 경우: 설정은 잠긴 채 두고 실행 화면으로만 다시 보낸다 */}
      {experimentId && onCreated
        ? <Button onClick={() => onCreated(experimentId)} disabled={busy}>실행 화면으로</Button>
        : <Button onClick={create} disabled={locked || !proposal || restrictedSelection || !countMatches}>{experimentId ? "실행 화면으로 가는 중" : "저장 및 실행 설정"}</Button>}
      {experimentId && <p role="status" className="small muted lv-save-note">저장한 비교입니다. 설정은 바꿀 수 없고, 진행 상황은 실행 화면에서 봅니다.</p>}
      </>}
    </aside>}
    </div>
  </>;
}
