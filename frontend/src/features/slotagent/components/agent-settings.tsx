import { useState } from "react";
import { CircleHelp, Eye, PencilLine, ShieldCheck } from "lucide-react";
import type { DemoAgent, ToolAccess } from "../mocks/demo";

export const providers = ["Claude", "GPT", "Gemini", "DeepSeek"];
export function AgentSettings({ prompt, provider, model, temperature, onChange }: {
  prompt: string; provider: string; model: string; temperature: number;
  onChange: (value: { prompt?: string; provider?: string; model?: string; temperature?: number }) => void;
}) {
  return <>
    <div className="field"><label htmlFor="agent-prompt">에이전트에게 주는 기본 지시 <span className="muted">*</span></label><textarea id="agent-prompt" value={prompt} maxLength={10000} onChange={(e) => onChange({ prompt: e.target.value })} placeholder="예: 도구로 확인한 사실만 답하고, 메시지를 보내기 전에 확인받아 주세요." /><small>평소 에이전트에게 주는 지시(시스템 프롬프트)를 그대로 넣어 주세요. 비교할 때도 이 지시는 바꾸지 않아요.</small></div>
    <div className="grid g2"><div className="field"><label htmlFor="agent-provider">모델 종류</label><select id="agent-provider" value={provider} onChange={(e) => onChange({ provider: e.target.value, model: "" })}>{providers.map((p) => <option key={p}>{p}</option>)}</select></div><div className="field"><label htmlFor="agent-model">사용 중인 모델 버전 <span className="muted">*</span></label><input id="agent-model" value={model} maxLength={100} onChange={(e) => onChange({ model: e.target.value })} placeholder="예: gpt-4.1-mini (지금 쓰는 정확한 버전)" /><small>새 모델을 추천하는 칸이 아니에요. 지금 쓰는 버전을 적어 주세요.</small></div></div>
    <details className="friendly-details"><summary>답변의 다양성 설정 <span className="muted">(온도)</span></summary><div className="field"><label htmlFor="agent-temperature">온도 값</label><input id="agent-temperature" type="number" min={0} max={2} step={0.1} value={temperature} onChange={(e) => onChange({ temperature: Number(e.target.value) })} /><small>낮을수록 답변이 일정하고, 높을수록 다양해져요. 현재 에이전트 설정과 같은 값을 입력해 주세요. 모델마다 허용 범위가 달라 실제 연결 때 다시 확인해요.</small></div></details>
  </>;
}

export function ToolSafety({ tools, writeMode, method, confirmed, onTools, onMode, onConfirm }: {
  tools: ToolAccess[]; writeMode: NonNullable<DemoAgent["writeMode"]>; method: string; confirmed: boolean;
  onTools: (tools: ToolAccess[]) => void; onMode: (mode: NonNullable<DemoAgent["writeMode"]>) => void; onConfirm: (checked: boolean) => void;
}) {
  // 보기만 하는 도구는 접어 두고, 바꾸는 도구와 미정 도구만 보여 준다. 한 번 손댄 도구는 보기만으로 바꿔도 목록에 남긴다
  const [touched, setTouched] = useState<number[]>([]);
  const [showRead, setShowRead] = useState(false);
  if (!tools.length) return null;
  const writes = tools.some((t) => t.access === "write");
  const count = (access: ToolAccess["access"]) => tools.filter((t) => t.access === access).length;
  const focus = tools.map((tool, index) => ({ tool, index })).filter(({ tool, index }) => tool.access !== "read" || touched.includes(index));
  const quiet = tools.map((tool, index) => ({ tool, index })).filter(({ tool, index }) => tool.access === "read" && !touched.includes(index));
  const set = (index: number, access: ToolAccess["access"]) => { setTouched((prev) => prev.includes(index) ? prev : [...prev, index]); onTools(tools.map((t, i) => i === index ? { ...t, access } : t)); onConfirm(false); };
  const row = ({ tool, index }: { tool: ToolAccess; index: number }) => <div className="tool-safety-row" key={`${tool.name}-${index}`}>
    <b className="tool-safety-name">{tool.access === "write" ? <PencilLine size={18} className="access-write" aria-hidden="true" /> : tool.access === "read" ? <Eye size={18} className="access-read" aria-hidden="true" /> : <CircleHelp size={18} className="access-unknown" aria-hidden="true" />}{tool.name}{tool.access === "unknown" && <span className="pill tool-unknown">확인해 주세요</span>}</b>
    <div className="access-seg" role="radiogroup" aria-label={`${tool.name}이(가) 하는 일`}>
      {([["read", "보기만"], ["write", "바꿔요"]] as const).map(([value, label]) => <label key={value} className={tool.access === value ? `on ${value}` : ""}><input type="radio" name={`access-${index}`} checked={tool.access === value} onChange={() => set(index, value)} />{label}</label>)}
    </div>
  </div>;
  return <>
    <p className="tool-lead">시험할 때 실제 메시지가 나가거나 데이터가 바뀌지 않도록, <b>무언가를 바꾸는 도구</b>만 확인해 주세요.</p>
    <div className="tool-counts"><div><small>전체 도구</small><b>{tools.length}개</b></div><div><small>보기만 하는 도구</small><b>{count("read")}개</b></div><div className="w"><small>바꾸는 도구</small><b>{count("write")}개</b></div></div>
    <section className="card tool-check" aria-labelledby="tool-check-title">
      <h3 id="tool-check-title">확인이 필요한 도구{count("unknown") > 0 && <span className="pill tool-unknown">미정 {count("unknown")}개</span>}</h3>
      {focus.length ? <><p className="small muted">설정 파일에 적힌 대로 골라 두었어요. 다르면 바꿔 주세요. 보기도 하고 바꾸기도 하면 ‘바꿔요’를 골라요.</p>{focus.map(row)}</>
        : <p className="small muted">무언가를 바꾸는 도구가 없어요. 모든 도구가 보기만 해요.</p>}
      {quiet.length > 0 && <><button type="button" className="tool-more" aria-expanded={showRead} onClick={() => setShowRead(!showRead)}>{showRead ? "보기만 하는 도구 접기" : `보기만 하는 도구 ${quiet.length}개 보기`}</button>
        {showRead && <div className="tool-quiet">{quiet.map(row)}</div>}</>}
    </section>
    {writes && <fieldset className="card write-policy"><legend>바꾸는 도구는 시험할 때 어떻게 할까요?</legend><div className="write-picks">{[
      ["mock", "보내지 않고 기록만 하기", "가짜 도구로 바꿔서, 무엇을 보내려 했는지만 남겨요. 문제는 그대로 다 풀어요.", true],
      ...(method !== "runner" ? [["exclude", "바꾸는 일이 필요한 문제는 빼기", "실제로 바뀌는 일은 없지만 문제 수가 줄어, 다른 결과와 비교하기 어려워요.", false]] : []),
      ...(method === "runner" ? [["runner", "내 테스트 공간에서 실행하기 (준비 중)", "Runner가 아직 지원하지 않아 고를 수 없어요.", false]] : []),
    ].map(([id, title, copy, best]) => <label className={`write-pick${writeMode === id ? " on" : ""}${id === "runner" ? " off" : ""}`} key={id as string}><input type="radio" name="write-mode" disabled={id === "runner"} checked={writeMode === id} onChange={() => { onMode(id as NonNullable<DemoAgent["writeMode"]>); onConfirm(false); }} /><span><b>{title}{best && <span className="pill tool-best">추천</span>}</b><small>{copy}</small></span></label>)}</div>
      {writeMode !== "runner" && <div className="write-safe" role="note"><ShieldCheck size={22} aria-hidden="true" /><span>{writeMode === "mock" ? <><b>실제로는 아무것도 보내지 않아요</b>시험하는 동안 바꾸는 도구 {count("write")}개는 가짜 도구로 바뀌어요.</> : <><b>바꾸는 일이 필요한 문제는 시험에서 빼요</b>실제로 보내거나 바꾸는 일은 일어나지 않아요. 대신 문제 수가 줄어요.</>}</span></div>}
    </fieldset>}
    <label className="confirmation-check"><input type="checkbox" checked={confirmed} onChange={(e) => onConfirm(e.target.checked)} /><span>바꾸는 도구와 시험 방식을 확인했어요.</span></label>
  </>;
}
