"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Cable, Info, ShieldCheck, PencilLine, Check, CheckCircle2, FileUp, Github, Laptop, Minus, Terminal, PlayCircle, Plug, Plus } from "lucide-react";
import Link from "next/link";
import { compareHref } from "../compare-href";
import { Button } from "@/components/ui/button";
import { sampleAgent, type DemoAgent, type ToolAccess } from "@/features/slotagent/mocks/demo";

import type { RegisterAgentRequest, RegisterAgentResponse } from "@/types/contracts";
import { importGithubSpec, isLocalAgentOpen, registerAgent } from "../api";
import { LocalAgent } from "./local-agent";
import { modelProviders, parseGithubFileUrl, readAgentSpec } from "../spec-upload";
import { AgentSettings, ToolSafety } from "./agent-settings";
import { SpecGraph } from "./spec-graph";
import { SpecGuideDialog } from "./spec-guide-dialog";
import { ReviewPrompt, ReviewTools } from "./review-tools";

export type RegistrationMethod = "api" | "file" | "runner" | "local";
type Method = RegistrationMethod;
const methods = {
  // title 은 방식 고르기 칸의 제목(사용자 상황), label 은 단계 머리·요약에 쓰는 짧은 방식 이름이다.
  // gets 는 고르면 얻는 것: [문구, 되는지(true) · 안 되는지(false) · 정보(null)]
  file: { title: "모델·지시·도구를 알고 있습니다", label: "설정 파일로 등록", description: "파일에 적은 모델·지시·도구로 SlotAgent 서버가 에이전트를 만들어, 연습 도구(MCP 연습 서버)로 시험합니다. 직접 만든 도구는 실행하지 않습니다.", need: "SlotAgent 형식 설정 파일(.json · .yaml)", gets: [["MCP 도구 바꿔 비교", true], ["바꿀지 판단", true], ["직접 만든 도구 비교", false]], icon: FileUp, soon: false },
  runner: { title: "회사 안에서만 돌아갑니다", label: "러너로 설정 파일 실행", description: "같은 설정 파일로, 내 PC나 CI의 실행 도우미(Runner)가 내 실제 도구 서버와 API 키를 써서 시험합니다. 직접 만든 도구·사내 도구까지 실제로 부릅니다.", need: "설정 파일 + 실행 도우미(Runner)", gets: [["직접 만든 도구까지 비교", true], ["바꿀지 판단", true], ["API 키는 내 PC에만", null]], icon: Laptop, soon: false },
  api: { title: "API 주소만 있습니다", label: "API 주소로 등록", description: "서버에 정해 둔 API로 응답·시간·오류를 진단하거나, 내 주소를 적어 둡니다.", need: "API 주소", gets: [["도구 바꿔 비교", false], ["바꿀지 판단", false], ["응답 참고 진단", null]], icon: Plug, soon: false },
  local: { label: "러너로 내 에이전트 그대로 실행" }, // 러너 칸 안에서 고른다
};
type Tile = Exclude<keyof typeof methods, "local">;
/** 서버가 local 을 열었을 때의 러너 칸. 내 PC 에서 도는 두 방식을 한 칸에 모으고 가진 것으로 고르게 한다. */
const runnerTile: (typeof methods)[Tile] = { ...methods.runner, title: "내 PC에서 돌리고 싶어요", label: "러너로 내 PC에서 실행",
  description: "내 PC의 실행 도우미(Runner)가 문항을 받아 풀고, SlotAgent가 채점해요. 가진 것을 골라 주세요.", need: "실행하는 프로그램 또는 설정 파일 + 실행 도우미(Runner)", gets: [["도구 바꿔 비교", true], ["API 키는 내 PC에만", null], ["바꿀지 판단은 설정 파일만", null]] };
// 뒤로 가기로 등록 화면을 벗어났다 돌아와도 입력이 남도록 탭 안에만 보관한다.
const DRAFT = "slotagent-reg-draft-v1";
type Draft = { name: string; job: string; model: string; prompt: string; provider: string; temperature: number; access: ToolAccess[]; writeMode: NonNullable<DemoAgent["writeMode"]>; confirmed: boolean; dryRun: boolean; url: string; tools: string[]; file: string; uploaded: RegisterAgentRequest | null; discovery: DemoAgent["discovery"] };
function readDraft(): Partial<Draft> { try { return JSON.parse(sessionStorage.getItem(DRAFT) || "{}") ?? {}; } catch { return {}; } }
function clearDraft() { try { sessionStorage.removeItem(DRAFT); } catch { /* 저장소를 못 쓰면 지울 것도 없다 */ } }

export function Registration({ method, step, runnerLocked, signedIn, onPlace, onRegistered, onSave: save, onCancel, localAgentId, onLocalAgent }: {
  method: Method | null; step: number; /** Free 요금제라 러너 방식을 고를 수 없음 */ runnerLocked: boolean; signedIn: boolean; onPlace: (method: Method | null, step: number, replace?: boolean) => void; onRegistered?: (agent: DemoAgent) => void;
  onSave: (agent: DemoAgent) => void; onCancel: () => void;
  /** 이름만 등록한 에이전트(local)의 서버 번호. 주소에 남겨 이어서 연다 */ localAgentId?: number | null; onLocalAgent?: (id: number) => void;
}) {
  const setMethod = (next: Method | null) => onPlace(next, 0);
  const setStep = (next: number) => onPlace(method, next);
  const [draft] = useState(readDraft);
  const [name, setName] = useState(draft.name ?? "");
  const [job, setJob] = useState(draft.job ?? "");
  const [model, setModel] = useState(draft.model ?? "");
  const [prompt, setPrompt] = useState(draft.prompt ?? "");
  const [provider, setProvider] = useState(draft.provider ?? "GPT");
  const [temperature, setTemperature] = useState(draft.temperature ?? 0);
  const [access, setAccess] = useState<ToolAccess[]>(draft.access ?? []);
  const [editing, setEditing] = useState<string[]>([]);
  const [dragging, setDragging] = useState(false); // 파일에서 읽은 내용 중 고치는 줄 (name · job · model · prompt)
  const [writeMode, setWriteMode] = useState<NonNullable<DemoAgent["writeMode"]>>(draft.writeMode ?? "mock");
  const [confirmed, setConfirmed] = useState(draft.confirmed ?? false);
  const [dryRun, setDryRun] = useState(draft.dryRun ?? false);
  const [url, setUrl] = useState(draft.url ?? "");
  const [tools, setTools] = useState<string[]>(draft.tools ?? []);
  const [file, setFile] = useState(draft.file ?? "");
  const [uploaded, setUploaded] = useState<RegisterAgentRequest | null>(draft.uploaded ?? null);
  const [receipt, setReceipt] = useState<RegisterAgentResponse | null>(null);
  const [discovery, setDiscovery] = useState<DemoAgent["discovery"]>(draft.discovery ?? "pending");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [githubUrl, setGithubUrl] = useState("");
  const [githubRepo, setGithubRepo] = useState("");
  const [githubRef, setGithubRef] = useState("");
  const [githubPath, setGithubPath] = useState("");
  const [githubUrlBad, setGithubUrlBad] = useState(false);
  const [githubManual, setGithubManual] = useState(false); // 주소로 못 읽는 경우(브랜치에 / 등)만 직접 적는다
  const [leaving, setLeaving] = useState(false); // 입력을 버리고 나가기 전에 한 번 묻는다
  const [guide, setGuide] = useState(false); // 설정 파일 형식 안내 팝업
  const heading = useRef<HTMLHeadingElement>(null);
  const stay = useRef<HTMLButtonElement>(null);
  const first = useRef(true);
  const dirty = Boolean(name.trim() || job.trim() || prompt.trim() || url.trim() || file);
  function onSave(agent: DemoAgent) { clearDraft(); save(agent); }
  /** 방식을 바꾸면 앞 방식으로 읽은 파일은 버린다(connection_type 이 달라 그대로 쓸 수 없다). */
  function chooseMethod(id: Method) { if (id !== method) { setUploaded(null); setTools([]); setAccess([]); setFile(""); setDiscovery("pending"); setConfirmed(false); setWriteMode("mock"); } setError(""); setMethod(id); }
  function leave() { if (dirty && !leaving) { setLeaving(true); return; } clearDraft(); onCancel(); }

  useEffect(() => {
    if (receipt) return;
    try { sessionStorage.setItem(DRAFT, JSON.stringify({ name, job, model, prompt, provider, temperature, access, writeMode, confirmed, dryRun, url, tools, file, uploaded, discovery } satisfies Draft)); } catch { /* 저장소가 가득 차도 입력은 계속한다 */ }
  }, [receipt, name, job, model, prompt, provider, temperature, access, writeMode, confirmed, dryRun, url, tools, file, uploaded, discovery]);
  // 주소로 바로 뒤 단계에 왔는데 앞 단계 입력이 없으면 첫 단계로 돌린다.
  useEffect(() => {
    if (!method || method === "local" || step === 0) return; // local 은 서버 상태로 단계를 정한다
    if (method === "api") { onPlace(method, 0, true); return; } // API 주소 등록은 한 화면뿐이다
    const ready = uploaded && name.trim() && prompt.trim();
    if (!ready) onPlace(method, 0, true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [method, step]);
  // Free 요금제가 러너 등록 주소로 바로 들어오면 방식 고르기로 돌린다. 서버도 등록·연결·시작을 막는다.
  const usesFile = method === "file" || method === "runner"; // 둘 다 설정 파일을 서버에 등록한다
  const blocked = runnerLocked && (method === "runner" || method === "local");
  const [localOpen, setLocalOpen] = useState(false); // 서버가 열어 둔 곳에서만 네 번째 칸을 보인다
  useEffect(() => { if (signedIn) isLocalAgentOpen().then(setLocalOpen).catch(() => undefined); }, [signedIn]);
  useEffect(() => {
    if (blocked) onPlace(null, 0, true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [blocked]);
  // 단계가 바뀌면 새 제목으로 초점을 옮겨 화면 낭독기가 읽게 한다.
  useEffect(() => {
    setLeaving(false);
    if (first.current) { first.current = false; return; }
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [method, step, receipt]);
  useEffect(() => { if (leaving) stay.current?.focus(); }, [leaving]);
  const leaveConfirm = leaving && <div className="leave-confirm" role="group" aria-labelledby="leave-question"><p id="leave-question"><b>입력한 내용을 지우고 나가시겠습니까?</b> 지우면 되살릴 수 없습니다.</p><div className="row"><Button ref={stay} variant="outline" onClick={() => setLeaving(false)}>계속 입력하기</Button><Button onClick={leave}>지우고 나가기</Button></div></div>;

  async function readFile(source?: File | (() => Promise<File>)) {
    if (loading) return;
    setError(""); setFile(""); setUploaded(null); setTools([]); setAccess([]); setEditing([]);
    setConfirmed(false); setDiscovery("pending"); setWriteMode("mock");
    if (!source) return;

    setLoading(true);
    try {
      const upload = typeof source === "function" ? await source() : source;
      const data = await readAgentSpec(upload, method === "runner" ? "runner" : "spec_upload");
      const { version } = data;
      const unsupported = version.spec.tools.filter((tool) => tool.write_mode === "test_space").map((tool) => tool.name);
      if (unsupported.length) throw new Error(`테스트 공간 실행(test_space)은 아직 지원하지 않습니다. ${unsupported.join(", ")} 도구의 write_mode를 fake로 바꿔 다시 올려 주십시오.`);
      setName(data.name); setJob(data.purpose ?? "");
      setPrompt(version.instructions); setModel(version.model); setTemperature(version.temperature);
      setProvider(Object.keys(modelProviders).find(
        (key) => modelProviders[key as keyof typeof modelProviders] === version.model_provider,
      ) ?? "GPT");
      setAccess(version.spec.tools.map((tool) => ({ name: tool.name, access: tool.access })));
      setTools(version.spec.tools.map((tool) => tool.name));
      if (version.spec.tools.some((tool) => tool.write_mode === "exclude_tasks")) setWriteMode("exclude");
      setDiscovery("configured"); setFile(upload.name); setUploaded(data);
      setEditing([...(data.name ? [] : ["name"]), ...(data.purpose ? [] : ["job"]), ...(version.model ? [] : ["model"]), ...(version.instructions ? [] : ["prompt"])]); // 파일에 빠진 칸만 열어 둔다
    } catch (e) {
      setError(e instanceof Error ? e.message : "파일을 읽지 못했습니다. 다른 파일을 골라 주십시오.");
    } finally {
      setLoading(false);
    }
  }

  function changeGithubUrl(value: string) {
    setGithubUrl(value);
    try {
      const parsed = parseGithubFileUrl(value);
      setGithubRepo(parsed.repository); setGithubRef(parsed.ref ?? ""); setGithubPath(parsed.path); setGithubUrlBad(false); setError("");
    } catch {
      setGithubUrlBad(Boolean(value.trim()));
      if (!githubManual) { setGithubRepo(""); setGithubRef(""); setGithubPath(""); } // 직접 적는 중이면 적어 둔 값을 지우지 않는다
    }
  }

  function readGithub() {
    if (!githubRepo.trim() || !githubPath.trim()) {
      setError("GitHub 저장소와 파일 경로를 입력해 주십시오.");
      return;
    }
    void readFile(async () => {
      const data = await importGithubSpec({ repository: githubRepo.trim(), path: githubPath.trim(), ref: githubRef.trim() });
      return new File([data.content], data.filename);
    });
  }

  async function next() {
    if (loading || receipt) return;
    setError("");
    if (step === 0) {
      if (method === "api") {
        try { const parsed = new URL(url); if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password || parsed.search || parsed.hash) throw new Error(); }
        catch { setError("http:// 또는 https://로 시작하고, 아이디·비밀번호나 ?·# 뒤의 값이 없는 주소를 넣어 주십시오."); return; }
      }
      if (usesFile && !uploaded) { setError("먼저 JSON·YAML 설정 파일을 골라 주십시오."); return; }
      if (usesFile) setEditing((prev) => [...new Set([...prev, ...(!name.trim() ? ["name"] : []), ...(!job.trim() ? ["job"] : []), ...(!model.trim() || !Number.isFinite(temperature) || temperature < 0 || temperature > 2 ? ["model"] : []), ...(!prompt.trim() ? ["prompt"] : [])])]);
      if (!name.trim() || (method === "api" && !job.trim())) { setError("에이전트 이름과 맡은 일을 입력해 주십시오."); return; }
    }
    if (step === 0 && (!prompt.trim() || !model.trim() || !Number.isFinite(temperature) || temperature < 0 || temperature > 2)) { setError("기본 지시와 모델 버전을 입력하고, 답변 다양성(온도)은 0~2 사이로 맞춰 주십시오."); return; }
    if (step === 1 && tools.length && (access.some((t) => t.access === "unknown") || !confirmed)) { setError("‘확인해 주십시오’ 표시가 있는 도구를 정하고, 아래 확인란에 체크해 주십시오."); return; }
    if (step < 2) setStep(step + 1);
    else if (usesFile && uploaded) {
      setLoading(true);
      try {
        const updatedTools = uploaded.version.spec.tools.map((tool, index) => {
          const nextAccess = access[index]?.access;
          const { write_mode: _writeMode, ...definition } = tool;
          const mode = method === "runner" ? (writeMode === "runner" ? "test_space" : "fake") : (writeMode === "exclude" ? "exclude_tasks" : "fake");
          return nextAccess === "write"
            ? { ...definition, access: nextAccess, write_mode: mode } as typeof tool
            : { ...definition, access: "read" } as typeof tool;
        }) as typeof uploaded.version.spec.tools;
        const saved = await registerAgent({
          ...uploaded,
          name: name.trim(),
          purpose: job.trim(),
          version: {
            ...uploaded.version,
            model: model.trim(),
            model_provider: modelProviders[provider as keyof typeof modelProviders],
            temperature,
            instructions: prompt,
            // 파일 업로드는 최종 답을 submit_answer 로 받게 켠다. 이 값이 있어야 서버가 "에이전트 전체" 자리를 만들어 에이전트끼리 비교할 수 있다(①, 12/24)
            spec: { ...uploaded.version.spec, tools: updatedTools,
              // runtime 이 없던 파일은 서버 기본값(snapshot.DEFAULT_RUNTIME)과 같은 필수 칸을 채운다
              ...(method === "file" && { runtime: { max_steps: 30, timeout_sec: 300, ...uploaded.version.spec.runtime, answer_tool: true } }) },
          },
        });
        if (!saved || !Number.isSafeInteger(saved.agent_id) || !Number.isSafeInteger(saved.agent_version_id) || !Array.isArray(saved.slots)) {
          throw new Error("서버의 등록 응답을 확인하지 못했습니다.");
        }
        // 등록되자마자 내 에이전트 목록에 넣는다. 등록 완료 화면에서 바로 비교 만들기로 떠나도 다시 찾을 수 있다.
        clearDraft(); setReceipt(saved); onRegistered?.(serverAgent(saved));
      } catch (e) {
        setError(e instanceof Error ? e.message : "서버에 등록하지 못했습니다.");
      } finally {
        setLoading(false);
      }
    } else if (method && method !== "local") {
      onSave({ id: crypto.randomUUID(), name: name.trim(), job: job.trim(), model: model.trim() || "미지정", method, tools, discovery, prompt: prompt.trim(), provider, temperature, toolAccess: access, writeMode, ...(method === "api" ? { connectionUrl: url.trim(), dryRun } : {}) });
    }
  }

  /** 서버 등록 결과로 내 에이전트 카드에 넣을 정보. 비교 만들기에 쓸 자리(slot)도 함께 남긴다. */
  function serverAgent(saved: RegisterAgentResponse): DemoAgent {
    return { id: String(saved.agent_id), name: name.trim(), job: job.trim(), model: model.trim(), method: method === "runner" ? "runner" : "file", tools, discovery, provider, temperature, toolAccess: access,
      writeMode, serverVersionId: saved.agent_version_id, serverAgentId: saved.agent_id,
      serverSlots: saved.slots.filter((slot) => slot.comparable).map((slot) => ({ id: slot.slot_id, name: slot.name })) };
  }
  if (receipt) return <section className="card receipt">
    <CheckCircle2 size={32} className="text-[var(--green)] mb-4" aria-hidden="true" />
    <h1 ref={heading} tabIndex={-1}>에이전트를 등록했습니다</h1>
    <p role="status">‘{name.trim()}’ 설정을 서버에 저장했습니다. 실제 에이전트 설정은 바뀌지 않았습니다.</p>
    {(() => {
      // 설정 파일에서 서비스·읽기쓰기가 같은 도구 수를 세어 타일에 보여 준다
      const counts = new Map<string, number>();
      const walk = (o: unknown) => { if (Array.isArray(o)) o.forEach(walk); else if (o && typeof o === "object") { const t = o as Record<string, unknown>; if (typeof t.name === "string" && (t.access === "read" || t.access === "write")) { const key = `${String(t.service ?? "").toLowerCase()}|${t.access}`; counts.set(key, (counts.get(key) ?? 0) + 1); } Object.values(t).forEach(walk); } };
      walk(uploaded);
      type Slot = RegisterAgentResponse["slots"][number];
      const toolCount = (slot: Slot) => slot.service ? counts.get(`${slot.service.toLowerCase()}|${slot.access ?? "read"}`) : undefined;
      const open = receipt.slots.filter((slot) => slot.comparable), checkOnly = receipt.slots.filter((slot) => !slot.comparable);
      const tile = (slot: Slot) => { const whole = slot.service === null; const n = toolCount(slot);
        return <a key={slot.slot_id} className={`receipt-tile${whole ? " whole" : ""}`} href={compareHref(receipt.agent_version_id, slot.slot_id)} aria-label={`${slot.name} 비교 만들기`}><b>{slot.name}</b><small>{whole ? "다른 에이전트와 겨룹니다" : n ? `도구 ${n}개` : "다른 도구로 바꿔 비교합니다"}</small><span aria-hidden="true">비교 만들기 →</span></a>; };
      return <>
        {open.length > 0 && <><h2 className="receipt-sub">무엇을 비교해 보시겠습니까?</h2><p className="small muted">하나를 고르면 비교 만들기 화면으로 갑니다. 나중에 내 에이전트에서도 할 수 있습니다.</p>
          <div className="receipt-tiles">{[...open.filter((s) => s.service !== null), ...open.filter((s) => s.service === null)].map(tile)}</div></>}
        {!open.length && <p className="note">이 설정에는 다른 도구로 바꿔 비교할 수 있는 부분이 없습니다.{method === "file" && receipt.slots[0] && <> 도구를 연습 도구로 바꾸면 비교할 수 있습니다. <Link className="underline" href={compareHref(receipt.agent_version_id, receipt.slots[0].slot_id)}>연습 도구로 바꿔 비교 만들기</Link></>}</p>}
        {checkOnly.length > 0 && <p className="receipt-check"><PencilLine size={17} aria-hidden="true" /><span><b>{checkOnly.map((s) => s.name).join(" · ")}</b>: 지금 상태 점검만 할 수 있습니다. 바꾸는 도구라 다른 도구와 바꿔 비교하지는 않습니다.</span></p>}
      </>;
    })()}
    {method === "runner" && <p className="note">Runner를 연결할 준비가 되었습니다. 내 계정 화면에서 연결 코드를 받은 뒤 login → doctor → run 순서로 실행해 주십시오. 아직 Runner가 연결된 것은 아닙니다.</p>}
    <div className="page-actions receipt-foot">{method === "runner"
      ? <Button variant="outline" asChild><Link href="/login">연결 코드 받기 (내 계정)</Link></Button>
      : <Button variant="outline" onClick={() => onSave(serverAgent(receipt))}>내 에이전트 보기</Button>}
      <details className="receipt-tech"><summary>기술 정보</summary>에이전트 #{receipt.agent_id} · 버전 #{receipt.agent_version_id} · 문의할 때 알려 주십시오</details></div>
  </section>;

  if (method === "local" && !blocked) return <LocalAgent agentId={localAgentId ?? null} onAgent={(id) => onLocalAgent?.(id)} onCancel={onCancel} onList={onCancel} onFile={() => setMethod("file")} />;

  if (!method || blocked) return <><Button variant="ghost" size="sm" className="back-link" onClick={leave}><ArrowLeft size={16} /> 돌아가기</Button><div className="screen-title"><h1 ref={heading} tabIndex={-1}>에이전트를 어떻게 등록하시겠습니까?</h1><p className="muted">지금 가진 것에 맞는 칸을 골라 주십시오. 쓰고 있는 에이전트 설정은 바뀌지 않습니다. <b>지금은 IT 운영 업무만 정식으로 비교합니다.</b> 도구가 달라도 등록할 수 있고, 비교할 때 연습 도구로 바꿀 수 있습니다.</p></div><div className="method-tiles">{(Object.keys(methods) as Method[]).filter((id): id is Tile => id !== "local").map((id) => {
    const both = id === "runner" && localOpen, item = both ? runnerTile : methods[id];
    const gets = <span className="method-gets">{item.gets.map(([text, ok]) => <span key={text as string} className={`method-get${ok ? " ok" : ""}`}>{ok === true ? <Check size={13} aria-hidden="true" /> : ok === false ? <Minus size={13} aria-hidden="true" /> : null}{ok === false && <span className="sr-only">안 됨: </span>}{text}</span>)}</span>;
    const inner = <><span className="service-icon"><item.icon size={22} /></span><span className="method-kind">{item.label}</span><h3>{item.title}{id === "runner" && runnerLocked ? <span className="pill soon">Plus</span> : item.soon && <span className="pill soon">준비 중</span>}</h3><p>{item.description}</p><p className="method-need">{id === "runner" && runnerLocked ? <><b>Plus 요금제에서 쓸 수 있습니다.</b> 요금제 보기</> : <>필요한 것 · {item.need}</>}</p>
      {gets}</>;
    // API 칸은 칸 안에서 할 일을 고른다. 칩(얻는 것)은 다른 칸처럼 맨 아래에 둬 세 칸의 줄을 맞춘다.
    if (id === "api") return <section className="select-card method-tile api-tile" key={id} aria-labelledby="api-tile-title">
      <span className="service-icon"><item.icon size={22} /></span><span className="method-kind">{item.label}</span><h3 id="api-tile-title">{item.title}</h3><p>{item.description}</p>
      <div className="api-tile-actions">
        <button type="button" className="api-tile-save" onClick={() => { setUploaded(null); setTools([]); setAccess([]); setFile(""); setDiscovery("pending"); setConfirmed(false); setWriteMode("mock"); setError(""); setMethod(id); }}><PencilLine size={16} aria-hidden="true" /><span className="api-tile-save-label">API 주소 적어 두기</span><span className="api-tile-save-sub">요청은 보내지 않습니다</span></button>
        <p className="api-tile-note">응답 진단 · 참고용이라 채점·교체 판정은 하지 않습니다</p>
        <Button size="sm" asChild><Link href="/api-diagnostics" aria-label="외부 API 기본 진단 시작하기">기본 진단</Link></Button>
        <Button size="sm" variant="outline" asChild><Link href="/api-diagnostics/compare" aria-label="외부 API 비교 진단 시작하기">비교 진단</Link></Button>
      </div>
      {gets}</section>;
    if (both && !runnerLocked) return <section className="select-card method-tile api-tile" key={id} aria-labelledby="runner-tile-title">
      <span className="service-icon"><item.icon size={22} /></span><span className="method-kind">{item.label}</span><h3 id="runner-tile-title">{item.title}</h3><p>{item.description}</p>
      <div className="api-tile-actions">
        <button type="button" className="api-tile-save" onClick={() => chooseMethod("local")}><Terminal size={16} aria-hidden="true" /><span>실행 프로그램이 있어요</span><span className="api-tile-save-sub">연습·내 도구</span></button>
        <button type="button" className="api-tile-save" onClick={() => chooseMethod("runner")}><FileUp size={16} aria-hidden="true" /><span>설정 파일만 있어요</span><span className="api-tile-save-sub">내 도구</span></button>
        <p className="api-tile-note">프로그램은 고치지 않고 그대로 돌려요. 설정 파일은 SlotAgent 형식 JSON·YAML이에요.</p>
      </div>
      {gets}</section>;
    return id === "runner" && runnerLocked ? <Link className="select-card method-tile soon" key={id} href="/pricing">{inner}</Link>
      : <button className={`select-card method-tile${item.soon ? " soon" : ""}`} key={id} onClick={() => chooseMethod(id)}>{inner}</button>; })}</div>
    <div className="try-example"><PlayCircle size={24} aria-hidden="true" /><div><h3>아직 준비가 안 됐다면</h3><p>GitHub 도우미 예시로 비교 과정을 처음부터 끝까지 먼저 해 봅니다. 아무것도 연결하지 않습니다.</p></div><Button className="ml-auto" onClick={() => onSave({ ...sampleAgent })}>예시로 체험하기</Button></div><MethodCompare local={localOpen} /><p className="method-other small muted">설정 파일은 SlotAgent 형식으로 따로 만들어야 합니다. <button type="button" className="link-button underline" onClick={() => setGuide(true)}>형식 안내 보기</button>에서 JSON·YAML 예시를 보고 서로 바꿀 수 있습니다. 전체 예시: <a className="underline" href="/examples/agent-spec.json" download>JSON</a> · <a className="underline" href="/examples/agent-spec.yaml" download>YAML</a></p>{leaveConfirm}<SpecGuideDialog open={guide} kind="file" onClose={() => setGuide(false)} /></>;

  // API 주소 등록은 주소를 이 브라우저에 적어 두기만 한다(요청을 보내지 않음). 그래서 단계 없이 한 화면, 필수는 주소·이름·하는 일 세 칸이다.
  if (method === "api") {
    const saveApi = () => {
      setError("");
      try { const parsed = new URL(url.trim()); if (!["http:", "https:"].includes(parsed.protocol) || parsed.username || parsed.password || parsed.search || parsed.hash) throw new Error(); }
      catch { setError("http:// 또는 https://로 시작하고, 아이디·비밀번호나 ?·# 뒤의 값이 없는 주소를 넣어 주십시오."); return; }
      if (!name.trim() || !job.trim()) { setError("에이전트 이름과 하는 일을 적어 주십시오."); return; }
      onSave({ id: crypto.randomUUID(), name: name.trim(), job: job.trim(), model: model.trim() || "미지정", method: "api", tools: [], discovery: "pending", prompt: prompt.trim(), toolAccess: [], connectionUrl: url.trim(), dryRun });
    };
    return <div className="registration api-memo">
      <Button variant="ghost" size="sm" className="back-link" onClick={() => { setMethod(null); setError(""); }}><ArrowLeft size={16} /> 등록 방식 다시 고르기</Button>
      <div className="screen-title"><p className="small muted mb-2">API 주소로 등록</p><h1 ref={heading} tabIndex={-1}>API 주소 적어 두기</h1><p className="muted">나중에 비교할 때 찾기 쉽도록 주소와 이름을 남겨 둡니다.</p></div>
      <div className="card api-memo-card">
        <p className="api-memo-info" role="note"><Info size={18} aria-hidden="true" /><span><b>이 주소로 요청을 보내지 않습니다.</b> 이 브라우저에만 저장합니다. 도구를 바꿔 비교하려면 <button type="button" className="link-button underline" onClick={() => chooseMethod("file")}>설정 파일로 등록</button>해 주십시오.</span></p>
        <div className="field"><label htmlFor="api-url">API 주소</label><input id="api-url" type="url" inputMode="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://api.my-team.com/agent" aria-describedby="api-url-hint" /><small id="api-url-hint">아이디·비밀번호·키가 들어 있지 않은 주소만 적어 주십시오.</small></div>
        <div className="field"><label htmlFor="agent-name">에이전트 이름</label><input id="agent-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 고객 문의 봇" /></div>
        <div className="field"><label htmlFor="agent-job">하는 일</label><input id="agent-job" maxLength={1000} value={job} onChange={(e) => setJob(e.target.value)} placeholder="예: 고객 문의를 분류해 담당자에게 넘깁니다." /></div>
        <details className="api-memo-more"><summary>더 적어 두기 (선택)</summary>
          <div className="field"><label htmlFor="agent-model">쓰는 모델 <span className="muted">선택</span></label><input id="agent-model" maxLength={120} value={model} onChange={(e) => setModel(e.target.value)} placeholder="예: Claude, gpt-4.1-mini" /></div>
          <div className="field"><label htmlFor="agent-prompt">기본 지시 <span className="muted">선택</span></label><textarea id="agent-prompt" maxLength={8000} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="평소 에이전트에게 주는 지시를 메모해 둡니다." /></div>
        </details>
        {error && <p role="alert" className="err mt-4">{error}</p>}{leaveConfirm}
        <div className="page-actions"><Button variant="outline" onClick={leave}>취소</Button><Button onClick={saveApi}><Plus size={16} /> 이 브라우저에 저장</Button></div>
      </div>
      <div className="api-memo-diag"><p><b>응답이 괜찮은지 실제로 보고 싶다면</b>서버에 정해 둔 API로 응답·걸린 시간·오류를 진단합니다.</p><span className="api-memo-links"><Link href="/api-diagnostics" aria-label="서버 지정 API로 기본 진단 시작하기">기본 진단</Link><Link href="/api-diagnostics/compare" aria-label="서버 지정 API A/B 비교 시작하기">A/B 비교</Link></span></div>
    </div>;
  }

  const stepNames = [["소개", "파일·이름·지시"], ["도구 확인", "바꾸는 도구"], ["등록", "마지막 확인"]];
  // 러너는 서버 등록 뒤 내 PC·CI에서 연결하는 단계가 남는다. 이 화면 밖의 일이라 흐리게 보여 준다
  const laterStep = method === "runner" && <li className="later"><span className="reg-step-n" aria-hidden="true">4</span><span><b>PC에서 연결<span className="sr-only"> (등록한 뒤에 합니다)</span></b><small>등록 뒤 Runner 실행</small></span></li>;
  return <div className="registration reg-wizard"><Button variant="ghost" size="sm" className="back-link" disabled={loading} onClick={() => { if (step) setStep(step - 1); else { setMethod(null); setError(""); } }}><ArrowLeft size={16} /> {step ? "이전 단계" : "등록 방식 다시 고르기"}</Button><nav className="reg-steps" aria-label="등록 단계"><ol>{stepNames.map(([label, hint], i) => <li key={label} className={i < step ? "done" : i === step ? "on" : ""} aria-current={i === step ? "step" : undefined}><span className="reg-step-n" aria-hidden="true">{i < step ? <Check size={13} /> : i + 1}</span><span><b>{label}</b><small>{i === 0 && i < step && name.trim() ? name.trim() : hint}</small></span></li>)}{laterStep}</ol></nav>
  <div className="reg-main"><div className="screen-title"><p className="small muted mb-2">{step + 1} / 3 · {methods[method].label}</p><h1 ref={heading} tabIndex={-1}>{["에이전트를 소개해 주십시오", "도구 정보를 확인해 주십시오", "이 정보로 등록하시겠습니까?"][step]}</h1></div><div className="card">
    {step === 0 && <>{usesFile && <div className="file-step"><input id="config-file" className="file-input sr-only" type="file" aria-label="설정 파일 (JSON·YAML)" disabled={loading} accept=".json,.yaml,.yml" onChange={(e) => { void readFile(e.target.files?.[0]); e.target.value = ""; }} />{uploaded ? <div className="file-done" role="status"><Check size={18} aria-hidden="true" /><span><b>{file}</b>을(를) 읽었습니다</span><label htmlFor="config-file" className="file-again">다른 파일 올리기</label></div> : <><label htmlFor="config-file" className={`file-drop${dragging ? " over" : ""}`} onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(e) => { e.preventDefault(); setDragging(false); void readFile(e.dataTransfer.files?.[0]); }}><span className="file-drop-ic" aria-hidden="true"><FileUp size={24} /></span><b>{loading ? "파일을 읽고 있습니다…" : "파일을 여기에 끌어 놓거나 눌러서 골라 주십시오"}</b><small>JSON·YAML · 1MB까지 · SlotAgent 형식</small></label><p className="file-starter">파일이 아직 없습니까? {method === "file" ? "예시(IT 운영 연습용 도구 59개)를 받아 값만 바꿉니다." : "예시를 받아 값만 바꿉니다."}<span className="file-links"><a href={method === "runner" ? "/examples/runner-spec.json" : "/examples/agent-spec.json"} download>JSON 예시 받기</a><a href={method === "runner" ? "/examples/runner-spec.yaml" : "/examples/agent-spec.yaml"} download>YAML 예시 받기</a><button type="button" className="link-button" onClick={() => setGuide(true)}>형식 안내·JSON↔YAML 바꾸기</button></span></p>
      <fieldset className="file-github" disabled={loading}>
        <legend className="file-or">또는 GitHub에 올려 둔 파일 가져오기</legend>
        <label htmlFor="github-file-url">공개 저장소의 파일 주소</label>
        <div className="file-github-row">
          <span className="file-github-box"><Github size={18} aria-hidden="true" /><input id="github-file-url" value={githubUrl} maxLength={1800} onChange={(e) => changeGithubUrl(e.target.value)} placeholder="https://github.com/팀/저장소/blob/main/agent-spec.yaml" aria-invalid={githubUrlBad || undefined} aria-describedby="github-file-help" /></span>
          <Button variant="outline" type="button" disabled={loading || !githubRepo.trim() || !githubPath.trim()} onClick={readGithub}>가져오기</Button>
        </div>
        <div id="github-file-help" className="file-github-help">
          {githubUrlBad ? <p className="file-github-bad">github.com/소유자/저장소/blob/브랜치/파일.yaml 형태의 파일 주소를 넣어 주십시오.</p>
            : githubRepo && githubPath && !githubManual ? <ul className="file-github-parsed" aria-label="주소에서 읽은 정보"><li><b>저장소</b><code>{githubRepo}</code></li><li><b>브랜치</b><code>{githubRef || "기본 브랜치"}</code></li><li><b>파일</b><code>{githubPath}</code></li></ul>
            : <p>비공개 저장소는 파일을 내려받아 위에 올려 주십시오. 코드를 실행하거나 저장소에 쓰지 않습니다. API 키·비밀번호는 파일에 넣지 마십시오.</p>}
          <button type="button" className="link-button" aria-expanded={githubManual} aria-controls="github-manual" onClick={() => setGithubManual((v) => !v)}>{githubManual ? "직접 적기 닫기" : "브랜치에 /가 있거나 주소가 없으면 직접 적기"}</button>
        </div>
        {githubManual && <div id="github-manual" className="file-github-manual">
          <label className="full">저장소 (소유자/이름)<input value={githubRepo} maxLength={140} onChange={(e) => setGithubRepo(e.target.value)} placeholder="my-team/my-agent" /></label>
          <label>브랜치·태그·커밋 (선택)<input value={githubRef} maxLength={200} onChange={(e) => setGithubRef(e.target.value)} placeholder="기본 브랜치" /></label>
          <label>파일 경로<input value={githubPath} maxLength={1024} onChange={(e) => setGithubPath(e.target.value)} placeholder="config/agent-spec.yaml" /></label>
        </div>}
      </fieldset><details className="friendly-details file-format"><summary>등록 파일에 무엇을 적습니까?</summary>
        <p className="small muted mt-2">JSON이나 YAML 중 편한 것으로 한 파일에 적습니다. LangGraph 같은 다른 도구의 설정 파일이나 코드는 바로 읽지 못해서 이 형식으로 옮겨 적어야 합니다.</p>
        <ul className="small">
          <li><b>name</b> 에이전트 이름, <b>purpose</b> 맡은 일</li>
          <li><b>version</b> 모델 회사와 모델 이름, 온도, 기본 지시(instructions)</li>
          <li><b>version.connection_type</b> {method === "runner" ? "runner" : "spec_upload"}</li>
          <li><b>version.spec.services</b> 도구가 연결된 서비스</li>
          <li><b>version.spec.tools</b> 도구마다 이름, 설명, 받는 값, 서비스, 읽기·쓰기 구분, 하는 일 이름표(capabilities). 조회 도구도 이름표가 없으면 실험을 만들 때 막힐 수 있습니다.</li>
        </ul>
        <p className="small muted">{method === "runner" ? "위의 예시 파일에서 값만 바꿔 쓰면 됩니다." : <>줄마다 설명을 단 <a className="underline" href="/examples/agent-minimal.yaml" download>가장 짧은 예시(YAML)</a>에서 값만 바꿔 쓰면 됩니다.</>}</p>
      {method === "file" && <p className="small muted">역할이 여러 개이고 분기나 반복이 있으면 구조 예시를 참고하십시오: <a className="underline" href="/examples/agent-graph.json" download>구조 JSON</a> · <a className="underline" href="/examples/agent-graph.yaml" download>구조 YAML</a></p>}</details></>}</div>}{method === "runner" && <p className="banner">설정 파일의 connection_type이 runner여야 합니다. 서버에 등록한 뒤 연결 코드를 받아 내 PC나 CI에서 연결합니다. API 키는 설정 파일에 넣지 말고 실행할 PC에만 보관하십시오.</p>}{usesFile ? uploaded && (() => { const toggle = (key: string) => setEditing((prev) => prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]); const btn = (key: string, label: string) => <button type="button" className="read-edit" aria-label={`${label} ${editing.includes(key) ? "수정 끝내기" : "수정"}`} onClick={() => toggle(key)}>{editing.includes(key) ? "완료" : "수정"}</button>; const empty = <span className="muted">아직 없습니다</span>; const writes = access.filter((t) => t.access === "write").length; return <section className="read-card" aria-labelledby="read-title"><h2 id="read-title">파일에서 이렇게 읽었습니다</h2><p className="small muted">다른 부분만 수정해 주십시오. 실제 에이전트 설정은 바뀌지 않습니다.</p><dl className="read-list"><div className="read-row"><dt>이름</dt><dd>{editing.includes("name") ? <><label htmlFor="agent-name" className="sr-only">에이전트 이름</label><input id="agent-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 우리 팀 GitHub 도우미" autoFocus /></> : name.trim() || empty}</dd>{btn("name", "이름")}</div><div className="read-row"><dt>맡은 일</dt><dd>{editing.includes("job") ? <><label htmlFor="agent-job" className="sr-only">어떤 일을 맡고 있습니까?</label><textarea id="agent-job" maxLength={1000} value={job} onChange={(e) => setJob(e.target.value)} placeholder="예: 배포 상태와 이슈, PR을 찾아 팀에 알려 줍니다." /></> : job.trim() || empty}</dd>{btn("job", "맡은 일")}</div><div className={`read-row${editing.includes("model") ? " read-settings" : ""}`}><dt>모델</dt><dd>{editing.includes("model") ? <AgentSettings part="model" prompt={prompt} provider={provider} model={model} temperature={temperature} onChange={(value) => { if (value.prompt !== undefined) setPrompt(value.prompt); if (value.provider !== undefined) setProvider(value.provider); if (value.model !== undefined) setModel(value.model); if (value.temperature !== undefined) setTemperature(value.temperature); }} /> : model.trim() ? `${provider} · ${model} · 답변 다양성 ${temperature}` : empty}</dd>{btn("model", "모델")}</div><div className={`read-row${editing.includes("prompt") ? " read-settings" : ""}`}><dt>기본 지시</dt><dd>{editing.includes("prompt") ? <AgentSettings part="prompt" prompt={prompt} provider={provider} model={model} temperature={temperature} onChange={(value) => { if (value.prompt !== undefined) setPrompt(value.prompt); if (value.provider !== undefined) setProvider(value.provider); if (value.model !== undefined) setModel(value.model); if (value.temperature !== undefined) setTemperature(value.temperature); }} /> : prompt.trim() ? <span className="read-clamp">{prompt}</span> : empty}</dd>{btn("prompt", "기본 지시")}</div><div className="read-row"><dt>도구</dt><dd>{tools.length ? `${tools.length}개 · 조회만 ${tools.length - writes - access.filter((t) => t.access === "unknown").length} · 실제로 바꾸는 도구 ${writes}` : "적힌 도구가 없습니다"}</dd><span className="small muted read-later">다음 단계에서 확인</span></div></dl>{(() => { const custom = method === "file" && uploaded ? uploaded.version.spec.tools.filter((t) => !String((t as { origin?: unknown }).origin ?? "").startsWith("mcp:")).length : 0;
        return custom > 0 && <p className="note mt-4" role="note"><b>직접 만든 도구 {custom}개는 이 방식에서 비교할 수 없습니다.</b> 설정 파일 방식은 SlotAgent 연습 도구(MCP)로만 시험합니다. 직접 만든 도구까지 비교하려면 {runnerLocked ? <Link className="underline" href="/pricing">Plus 요금제의 Runner 연결</Link> : <button type="button" className="link-button underline" onClick={() => chooseMethod("runner")}>Runner로 연결</button>}을 써 주십시오.</p>; })()}</section>; })() : <><p className="small muted">* 표시는 꼭 채워야 하는 칸입니다.</p><div className="field"><label htmlFor="agent-name">에이전트 이름 <span className="muted">*</span></label><input id="agent-name" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder="예: 우리 팀 GitHub 도우미" /></div><div className="field"><label htmlFor="agent-job">어떤 일을 맡고 있습니까? <span className="muted">*</span></label><textarea id="agent-job" maxLength={1000} value={job} onChange={(e) => setJob(e.target.value)} placeholder="예: 배포 상태와 이슈, PR을 찾아 팀에 알려줍니다." /></div><AgentSettings prompt={prompt} provider={provider} model={model} temperature={temperature} onChange={(value) => { if (value.prompt !== undefined) setPrompt(value.prompt); if (value.provider !== undefined) setProvider(value.provider); if (value.model !== undefined) setModel(value.model); if (value.temperature !== undefined) setTemperature(value.temperature); }} /></>}</>}
    {step === 1 && <><h2>{usesFile ? (tools.length ? `설정 파일에서 도구 ${tools.length}개를 찾았습니다` : "설정 파일에 적힌 도구") : "에이전트가 쓰는 도구"}</h2>{discovery === "pending" ? <div className="howto"><b>아직 도구를 모르는 상태입니다</b><p>입력한 API의 내부 도구 목록은 조회하지 않습니다. 지금은 기본 정보만 저장할 수 있습니다.</p></div> : <><p className="muted small mb-4">파일에 적힌 그대로 가져왔습니다. 실제로 호출되는지는 아직 확인하지 않았습니다.</p>{!tools.length && <p className="small muted">설정 파일에 적힌 도구가 없습니다.</p>}</>}<ToolSafety tools={access} writeMode={writeMode} method={method} confirmed={confirmed} onTools={setAccess} onMode={setWriteMode} onConfirm={setConfirmed} /><p className="note mt-6">GitHub 조회 도구가 있어야 다른 GitHub 도구와 바꿔 비교할 수 있습니다. 예시 에이전트로 먼저 해 볼 수도 있습니다.</p></>}
    {step === 2 && <><CheckCircle2 size={32} className="text-[var(--green)] mb-6" /><section className="review-group" aria-labelledby="review-basic"><h3 id="review-basic">기본 정보</h3><dl className="review-kv"><div><dt>에이전트 이름</dt><dd>{name}</dd></div><div><dt>모델</dt><dd>{provider} · {model} · 답변 다양성 {temperature}</dd></div><div className="wide"><dt>맡은 일</dt><dd>{job}</dd></div>{prompt.trim() && <div className="wide"><dt>기본 지시</dt><dd><ReviewPrompt text={prompt} /></dd></div>}</dl></section><section className="review-group" aria-labelledby="review-run"><h3 id="review-run">실행 방식</h3><dl className="review-kv"><div><dt>등록 방식</dt><dd>{methods[method].label}</dd></div><div><dt>쓰기 동작</dt><dd>{access.some((t) => t.access === "write") ? writeMode === "mock" ? "보내지 않고 기록만 남기기" : writeMode === "exclude" ? "쓰기 문제 제외" : "내 테스트 공간에서 실행" : "확인된 쓰기 도구 없음"}</dd></div></dl></section><section className="review-group" aria-labelledby="review-tools"><h3 id="review-tools">도구</h3>{discovery === "pending" ? <p className="muted">아직 모름</p> : tools.length ? <ReviewTools tools={tools} access={access} /> : <p className="muted">적힌 도구 없음</p>}</section><p className="note mt-6">{usesFile ? "설정 파일 내용과 방금 고른 읽기·쓰기 구분을 서버에 저장합니다." : "기본 정보만 이 브라우저에 저장합니다. 실제로 연결하지는 않습니다."}</p></>}
    {step > 0 && usesFile && uploaded && <SpecGraph spec={uploaded.version.spec} model={model} />}
    {error && <p role="alert" className="err mt-4">{error}</p>}{leaveConfirm}{usesFile && <SpecGuideDialog open={guide} kind={method === "runner" ? "runner" : "file"} onClose={() => setGuide(false)} onUse={(made) => void readFile(made)} />}<div className="page-actions">{step ? <Button variant="outline" disabled={loading} onClick={() => setStep(step - 1)}><ArrowLeft size={16} /> 이전</Button> : <Button variant="outline" disabled={loading} onClick={leave}>취소</Button>}<Button onClick={next} disabled={loading}>{step === 2 ? <><Plus size={16} /> {usesFile ? (loading ? "서버에 등록 중…" : "서버에 등록") : "이 브라우저에 저장"}</> : "다음"}</Button></div></div></div>
  <aside className="reg-preview" aria-label="등록될 모습 미리보기"><p className="reg-preview-cap">내 에이전트에 이렇게 들어갑니다</p><div className="reg-pcard">
    <span className="pill b">{methods[method].label}</span>
    <b className="reg-pcard-name">{name.trim() || "에이전트 이름"}</b>
    <p className="small muted">{job.trim() || "맡은 일을 적어 주십시오"}</p>
    <p className="small">{model.trim() ? `${provider} · ${model.trim()}` : "모델은 설정 파일에서 읽습니다"}</p>
    {(() => {
      const total = access.length || tools.length;
      const reads = access.filter((t) => t.access === "read").length;
      const writes = access.filter((t) => t.access === "write").length;
      const unknown = access.filter((t) => t.access === "unknown").length;
      return <div className="reg-pcard-tools"><p className="reg-pcard-sec">도구</p>{total ? <>
        <dl className="reg-pcard-nums"><div><dt>전체</dt><dd>{total}</dd></div><div><dt>조회만</dt><dd>{access.length ? reads : "–"}</dd></div><div className="w"><dt>바꾸는 도구</dt><dd>{access.length ? writes : "–"}</dd></div></dl>
        <p className="reg-pcard-say"><ShieldCheck size={15} aria-hidden="true" /><span>{unknown ? `확인이 필요한 도구 ${unknown}개는 도구 확인 단계에서 정합니다.` : !writes ? "바꾸는 도구가 없습니다." : writeMode === "exclude" ? "바꾸는 도구가 쓰이는 문제는 시험에서 뺍니다." : writeMode === "runner" ? "바꾸는 도구는 내 테스트 공간에서 실행합니다." : "바꾸는 도구는 시험할 때 보내지 않고 기록만 합니다."}</span></p>
      </> : <p className="small muted">{discovery === "pending" ? "도구는 아직 모릅니다" : "적힌 도구 없음"}</p>}</div>;
    })()}
    <div className="reg-pcard-prog" role="img" aria-label={`3단계 중 ${step + 1}단계: ${stepNames[step][0]}`}>{stepNames.map(([label], i) => <i key={label} className={i < step ? "y" : i === step ? "now" : ""} />)}</div>
    <p className="reg-pcard-progt"><span><b>{step + 1} / 3</b> {stepNames[step][0]}</span><span>{step < 2 ? `다음: ${stepNames[step + 1][0] === "도구 확인" ? "바꾸는 도구 확인" : usesFile ? "서버에 등록" : "이 브라우저에 저장"}` : usesFile ? "서버에 등록하면 끝납니다" : "저장하면 끝납니다"}</span></p>
  </div></aside></div>;
}

/** 방식 고르기 화면의 비교표. 방식마다 무엇까지 테스트되는지 나란히 보여 준다.
 * 근거: backend common/checks.py(WRITE_MODES·build_slots), common/snapshot.py(러너는 에이전트 전체 비교 불가),
 * runner_execute.py(러너도 우리 실행 엔진 run_agent 를 내 PC의 MCP 설정으로 돌린다. 고객 코드는 실행하지 않음),
 * api/eng_customer_tasks.py(내 도구로 시험은 파일 등록만), agent-settings.tsx(러너 테스트 공간 실행은 준비 중). 바뀌면 같이 고친다. */
function MethodCompare({ local }: { local: boolean }) {
  // 세 번째 칸(Runner · 실행 프로그램)은 내 에이전트를 그대로 실행하는 방식. 서버가 열었을 때만 보여 준다 (engine/eng_cli.py · eng_cli_gateway.py)
  const rows: [string, string, string, string, string][] = [
    ["누가 실행합니까", "SlotAgent 서버가 파일 내용으로 에이전트를 만들어 실행합니다", "내 PC·CI의 Runner가 같은 설정 파일로 에이전트를 만들어 실행합니다", "내 PC의 Runner가 내 프로그램을 그대로 실행합니다", "실행하지 않습니다. 서버에 정해 둔 API에 요청만 보냅니다"],
    ["어떤 도구를 부릅니까", "SlotAgent 연습 서버(MCP)의 도구와 연습 데이터", "내 PC에 설정한 MCP 도구 서버: 직접 만든 도구·사내 도구 포함", "SlotAgent 연습 서버(MCP)의 도구, 또는 내 실제 MCP 도구", "부르지 않습니다"],
    ["테스트되는 범위", "파일에 적은 모델·기본 지시 + 연습 도구 호출", "파일에 적은 모델·기본 지시 + 내 실제 도구 호출·내 네트워크 환경", "내 코드의 로직까지 포함한 에이전트 전체 + 도구 호출. 버전과 도구 구성을 바꿔 차이를 볼 수 있습니다", "응답 내용·걸린 시간·오류 (참고용 진단)"],
    ["테스트되지 않는 것", "직접 만든(custom) 도구 실행·비교, 사내망 안의 도구", "다른 에이전트와 '에이전트 전체' 비교, 연습 도구로 바꿔 시험", "바꿀지 판단, 최종 평가 문항. 내 실제 도구로 푼 결과는 내 PC에만 남습니다. 모델·지시만 바꾸려면 새 버전으로 연결합니다", "도구 바꿔 비교, 바꿀지 판단"],
    ["바꾸는(쓰기) 도구", "가짜 도구로 바꾸거나 그 문제를 뺍니다", "가짜 도구로 바꿉니다 (내 테스트 공간 실행은 준비 중)", "가짜 도구로 바꿉니다. 내 진짜 도구는 직접 꺼야 합니다", "드라이런으로 설정했다고 적어 두기만 합니다"],
    ["준비할 것", "SlotAgent 형식 JSON·YAML 파일", "runner 형식 설정 파일 + Runner 실행 (Plus)", "터미널에서 실행하는 에이전트 + Runner 실행 (Plus)", "API 주소"],
  ];
  return <details className="friendly-details method-compare">
    <summary>방식별로 무엇까지 테스트됩니까?</summary>
    <div className="method-compare-wrap"><table className="method-compare-table">
      <caption className="sr-only">등록 방식별 테스트 범위</caption>
      <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">설정 파일(JSON·YAML)</th><th scope="col">Runner · 설정 파일</th>{local && <th scope="col">Runner · 실행 프로그램</th>}<th scope="col">API 주소</th></tr></thead>
      <tbody>{rows.map(([head, ...cells]) => <tr key={head}><th scope="row">{head}</th>{cells.filter((_, i) => local || i !== 2).map((cell, i) => <td key={i}>{cell}</td>)}</tr>)}</tbody>
    </table></div>
    <p className="small muted">한 줄 요약: <b>설정 파일은 연습 도구로</b>, <b>설정 파일을 쓰는 Runner는 내 실제 도구로</b> 시험합니다. 이 두 방식은 파일에 적은 모델·지시·도구로 에이전트를 만들기 때문에, 파일에 적지 않은 내 코드의 로직(LangGraph 코드 등)은 실행하지 않습니다.{local && <> 내 코드까지 그대로 시험하려면 러너에서 <b>실행 프로그램이 있어요</b>를 골라 주십시오.</>}</p>
  </details>;
}
