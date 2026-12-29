import { useState } from "react";
import { Check, ChevronLeft, ChevronRight, CircleHelp, Eye, Filter, PencilLine, Search, ShieldCheck, Terminal } from "lucide-react";

const QUIET_PAGE = 5; // 정보만 가져오는 도구는 5개씩 넘겨 본다. 줄마다 선택 버튼이 있어 10개면 화면이 길어진다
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

export function ToolSafety({ tools, writeMode, method, onTools, onMode }: {
  tools: ToolAccess[]; writeMode: NonNullable<DemoAgent["writeMode"]>; method: string;
  onTools: (tools: ToolAccess[]) => void; onMode: (mode: NonNullable<DemoAgent["writeMode"]>) => void;
}) {
  // 정보만 가져오는 도구는 아래에 접어 두고, 실제 서비스에 반영되는 도구와 미정 도구만 위에 보여 준다. 구분을 바꾸면 그 자리로 옮겨 간다
  const [showRead, setShowRead] = useState(false);
  const [query, setQuery] = useState(""); // 정보만 가져오는 도구 이름 찾기
  const [page, setPage] = useState(0);
  if (!tools.length) return null;
  const writes = tools.some((t) => t.access === "write");
  const count = (access: ToolAccess["access"]) => tools.filter((t) => t.access === access).length;
  const focus = tools.map((tool, index) => ({ tool, index })).filter(({ tool }) => tool.access !== "read");
  const quiet = tools.map((tool, index) => ({ tool, index })).filter(({ tool }) => tool.access === "read");
  const needle = query.trim().toLowerCase();
  const found = needle ? quiet.filter(({ tool }) => tool.name.toLowerCase().includes(needle)) : quiet;
  const pages = Math.max(1, Math.ceil(found.length / QUIET_PAGE));
  const current = Math.min(page, pages - 1);
  const start = current * QUIET_PAGE;
  const shown = found.slice(start, start + QUIET_PAGE);
  const set = (index: number, access: ToolAccess["access"]) => onTools(tools.map((t, i) => i === index ? { ...t, access } : t));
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
      {focus.length ? <><p className="small muted">미리 나눠 두었습니다. 잘못 나뉜 도구만 고쳐 주십시오.</p><div className="tool-col-head" aria-hidden="true"><span>도구명</span><span>도구 유형</span></div>{focus.map(row)}</>
        : <p className="small muted">실제로 반영되는 도구가 없습니다. 모두 정보만 가져옵니다.</p>}
      {quiet.length > 0 && <><button type="button" className="tool-more" aria-expanded={showRead} onClick={() => setShowRead(!showRead)}>{showRead ? "정보만 가져오는 도구 접기" : `정보만 가져오는 도구 ${quiet.length}개 보기`}</button>
        {showRead && <div className="tool-quiet">
          <div className="tool-quiet-bar">
            <label className="tool-search"><Search size={15} aria-hidden="true" /><input type="search" value={query} onChange={(e) => { setQuery(e.target.value); setPage(0); }} placeholder="도구 이름으로 찾기" aria-label="정보만 가져오는 도구 찾기" /></label>
            <span className="small muted" aria-live="polite">{needle ? `${found.length}개 일치` : `${quiet.length}개`}{shown.length > 0 && pages > 1 ? ` · ${start + 1}~${start + shown.length}번째` : ""}</span>
          </div>
          {shown.length ? shown.map(row) : <p className="small muted tool-quiet-none">이름에 ‘{query.trim()}’이(가) 들어가는 도구가 없습니다.</p>}
          {pages > 1 && <nav className="review-tools-pager" aria-label="정보만 가져오는 도구 페이지">
            <button type="button" aria-label="이전 도구 5개" disabled={current === 0} onClick={() => setPage(current - 1)}><ChevronLeft size={16} aria-hidden="true" /></button>
            {pages <= 8 && <span className="review-tools-dots" aria-hidden="true">{Array.from({ length: pages }, (_, i) => <i key={i} className={i === current ? "on" : ""} />)}</span>}
            <span className="tool-quiet-page">{current + 1} / {pages}</span>
            <button type="button" aria-label="다음 도구 5개" disabled={current === pages - 1} onClick={() => setPage(current + 1)}><ChevronRight size={16} aria-hidden="true" /></button>
          </nav>}
        </div>}</>}
    </section>
    {writes && <fieldset className="card write-policy"><legend>실제로 반영되는 도구 처리 방식</legend><div className="write-picks">{([
      { id: "mock", title: "모의 실행 (Mock)", copy: "쓰기 도구를 모의 도구로 대체하고 호출 내역을 기록합니다.", icon: ShieldCheck, best: true },
      ...(method !== "runner" ? [{ id: "exclude", title: "쓰기 문항 제외", copy: "쓰기 작업이 필요한 문항을 평가 대상에서 제외합니다.", icon: Filter, best: false }] : []),
      ...(method === "runner" ? [{ id: "runner", title: "내 테스트 공간에서 실행 (준비 중)", copy: "Runner가 아직 지원하지 않아 고를 수 없습니다.", icon: Terminal, best: false }] : []),
    ] as { id: NonNullable<DemoAgent["writeMode"]>; title: string; copy: string; icon: typeof ShieldCheck; best: boolean }[]).map(({ id, title, copy, icon: Icon, best }) => <label className={`write-pick${writeMode === id ? " on" : ""}${id === "runner" ? " off" : ""}`} key={id}>
      <span className="write-pick-top"><input type="radio" name="write-mode" disabled={id === "runner"} checked={writeMode === id} onChange={() => onMode(id)} /><Icon size={16} aria-hidden="true" />{best && <span className="pill tool-best">추천</span>}</span>
      <b>{title}</b><small>{copy}</small>
    </label>)}</div>
      {writeMode !== "runner" && <div className="write-safe" role="note"><ShieldCheck size={18} aria-hidden="true" /><span><b>안전한 평가 환경</b>{writeMode === "mock" ? "쓰기 도구는 모의 실행되며 실제 서비스의 데이터는 변경되지 않습니다." : "쓰기 작업이 필요한 문항은 평가에서 제외되며 실제 서비스의 데이터는 변경되지 않습니다."}</span></div>}
    </fieldset>}
  </>;
}
