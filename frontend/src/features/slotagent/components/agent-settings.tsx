import { useState } from "react";
import { Check, CircleHelp, Eye, PencilLine, ShieldCheck } from "lucide-react";
import type { DemoAgent, ToolAccess } from "../mocks/demo";

export const providers = ["Claude", "GPT", "Gemini", "DeepSeek"];
export function AgentSettings({ prompt, provider, model, temperature, onChange, part = "all" }: {
  prompt: string; provider: string; model: string; temperature: number; part?: "all" | "model" | "prompt";
  onChange: (value: { prompt?: string; provider?: string; model?: string; temperature?: number }) => void;
}) {
  return <>
    {part !== "model" && <div className="field"><label htmlFor="agent-prompt">에이전트에게 주는 기본 지시 <span className="muted">*</span></label><textarea id="agent-prompt" value={prompt} maxLength={10000} onChange={(e) => onChange({ prompt: e.target.value })} placeholder="예: 도구로 확인한 사실만 답하고, 메시지를 보내기 전에 확인받아 주십시오." /><small>평소 에이전트에게 주는 지시(시스템 프롬프트)를 그대로 넣어 주십시오. 비교할 때도 이 지시는 바꾸지 않습니다.</small></div>}
    {part !== "prompt" && <><div className="grid g2"><div className="field"><label htmlFor="agent-provider">모델 종류</label><select id="agent-provider" value={provider} onChange={(e) => onChange({ provider: e.target.value, model: "" })}>{providers.map((p) => <option key={p}>{p}</option>)}</select></div><div className="field"><label htmlFor="agent-model">사용 중인 모델 버전 <span className="muted">*</span></label><input id="agent-model" value={model} maxLength={100} onChange={(e) => onChange({ model: e.target.value })} placeholder="예: gpt-4.1-mini (지금 쓰는 정확한 버전)" /><small>지금 쓰고 있는 모델 버전을 적어 주십시오.</small></div></div>
    <details className="friendly-details"><summary>답변의 다양성 설정 <span className="muted">(온도)</span></summary><div className="field"><label htmlFor="agent-temperature">온도 값</label><input id="agent-temperature" type="number" min={0} max={2} step={0.1} value={temperature} onChange={(e) => onChange({ temperature: Number(e.target.value) })} /><small>낮을수록 답변이 일정하고, 높을수록 다양해집니다. 현재 에이전트 설정과 같은 값을 입력해 주십시오. 모델마다 허용 범위가 달라 실제 연결 때 다시 확인합니다.</small></div></details></>}
  </>;
}

export function ToolSafety({ tools, writeMode, method, confirmed, onTools, onMode, onConfirm }: {
  tools: ToolAccess[]; writeMode: NonNullable<DemoAgent["writeMode"]>; method: string; confirmed: boolean;
  onTools: (tools: ToolAccess[]) => void; onMode: (mode: NonNullable<DemoAgent["writeMode"]>) => void; onConfirm: (checked: boolean) => void;
}) {
  // 정보만 가져오는 도구는 접어 두고, 실제 서비스에 반영되는 도구와 미정 도구만 보여 준다. 한 번 손댄 도구는 정보만 가져옴으로 바꿔도 목록에 남긴다
  const [touched, setTouched] = useState<number[]>([]);
  const [showRead, setShowRead] = useState(false);
  if (!tools.length) return null;
  const writes = tools.some((t) => t.access === "write");
  const count = (access: ToolAccess["access"]) => tools.filter((t) => t.access === access).length;
  const focus = tools.map((tool, index) => ({ tool, index })).filter(({ tool, index }) => tool.access !== "read" || touched.includes(index));
  const quiet = tools.map((tool, index) => ({ tool, index })).filter(({ tool, index }) => tool.access === "read" && !touched.includes(index));
  const set = (index: number, access: ToolAccess["access"]) => { setTouched((prev) => prev.includes(index) ? prev : [...prev, index]); onTools(tools.map((t, i) => i === index ? { ...t, access } : t)); onConfirm(false); };
  const row = ({ tool, index }: { tool: ToolAccess; index: number }) => <div className="tool-safety-row" key={`${tool.name}-${index}`}>
    <b className="tool-safety-name">{tool.access === "write" ? <PencilLine size={18} className="access-write" aria-hidden="true" /> : tool.access === "read" ? <Eye size={18} className="access-read" aria-hidden="true" /> : <CircleHelp size={18} className="access-unknown" aria-hidden="true" />}{tool.name}{tool.access === "unknown" && <span className="pill tool-unknown">확인해 주십시오</span>}</b>
    <div className="access-seg" role="radiogroup" aria-label={`${tool.name}이(가) 하는 일`}>
      {([["read", "정보만 가져옵니다"], ["write", "실제로 반영됩니다"]] as const).map(([value, label]) => <label key={value} className={tool.access === value ? `on ${value}` : ""}><input type="radio" name={`access-${index}`} checked={tool.access === value} onChange={() => set(index, value)} />{tool.access === value && <Check size={13} strokeWidth={3} aria-hidden="true" />}{label}</label>)}
    </div>
  </div>;
  return <>
    <p className="tool-lead">도구마다 <b>실행하면 실제 서비스에 반영되는지</b> 확인해 주십시오. 반영되는 도구는 시험할 때 실제로 실행하지 않습니다.</p>
    <div className="tool-counts"><div><small>전체 도구</small><b>{tools.length}개</b></div><div><small>정보만 가져오는 도구</small><b>{count("read")}개</b></div><div className="w"><small>실제로 반영되는 도구</small><b>{count("write")}개</b></div></div>
    <section className="card tool-check" aria-labelledby="tool-check-title">
      <h3 id="tool-check-title">실제 서비스에 반영되는 도구 {count("write")}개{count("unknown") > 0 && <span className="pill tool-unknown">미정 {count("unknown")}개</span>}</h3>
      {focus.length ? <><p className="small muted">미리 나눠 두었습니다. 잘못 나뉜 도구만 고쳐 주십시오.</p><div className="tool-col-head" aria-hidden="true"><span>도구</span><span>실행하면</span></div>{focus.map(row)}</>
        : <p className="small muted">실제로 반영되는 도구가 없습니다. 모두 정보만 가져옵니다.</p>}
      {quiet.length > 0 && <><button type="button" className="tool-more" aria-expanded={showRead} onClick={() => setShowRead(!showRead)}>{showRead ? "정보만 가져오는 도구 접기" : `정보만 가져오는 도구 ${quiet.length}개 보기`}</button>
        {showRead && <div className="tool-quiet">{quiet.map(row)}</div>}</>}
    </section>
    {writes && <fieldset className="card write-policy"><legend>실제로 반영되는 도구는 시험할 때 어떻게 하시겠습니까?</legend><div className="write-picks">{[
      ["mock", "보내지 않고 기록만 하기", "가짜 도구로 바꿔서, 무엇을 보내려 했는지만 남깁니다. 문제는 그대로 다 풉니다.", true],
      ...(method !== "runner" ? [["exclude", "바꾸는 문제는 빼기", "실제로 바뀌는 일은 없지만 문제 수가 줄어, 다른 결과와 비교하기 어렵습니다.", false]] : []),
      ...(method === "runner" ? [["runner", "내 테스트 공간에서 실행하기 (준비 중)", "Runner가 아직 지원하지 않아 고를 수 없습니다.", false]] : []),
    ].map(([id, title, copy, best]) => <label className={`write-pick${writeMode === id ? " on" : ""}${id === "runner" ? " off" : ""}`} key={id as string}><input type="radio" name="write-mode" disabled={id === "runner"} checked={writeMode === id} onChange={() => { onMode(id as NonNullable<DemoAgent["writeMode"]>); onConfirm(false); }} /><span><b>{title}{best && <span className="pill tool-best">추천</span>}</b><small>{copy}</small></span></label>)}</div>
      {writeMode !== "runner" && <div className="write-safe" role="note"><ShieldCheck size={22} aria-hidden="true" /><span>{writeMode === "mock" ? <><b>실제로는 아무것도 보내지 않습니다</b>시험하는 동안 실제로 반영되는 도구 {count("write")}개는 가짜 도구로 바뀝니다.</> : <><b>바꾸는 일이 필요한 문제는 시험에서 뺍니다</b>실제로 바뀌는 일은 일어나지 않습니다. 대신 문제 수가 줄어듭니다.</>}</span></div>}
    </fieldset>}
    <label className="confirmation-check"><input type="checkbox" checked={confirmed} onChange={(e) => onConfirm(e.target.checked)} /><span>실제로 반영되는 도구와 시험 방식을 확인했습니다.</span></label>
  </>;
}
