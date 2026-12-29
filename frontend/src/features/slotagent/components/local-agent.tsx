"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { addVersionCandidate, autoCandidates, createExperiment, getLocalAgent, getRunnerLinkCode, getRunQuote, proposePlan, registerLocalAgent, runExperiment, runWithoutCost, type LocalAgentState, type RunQuote } from "../api";
import { KEYS } from "./runner-connect";
import { RunnerInstall } from "./runner-install";

const STEPS = [["이름", "이름만 적습니다"], ["PC에서 연결", "명령 한 줄 실행"], ["문항 풀기", "연결 확인 뒤 시작"]] as const;
const KEY_NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;
const HOST = /^[A-Za-z0-9.-]+(:\d{1,5})?$/;
const words = (text: string) => text.split(/[\s,]+/).filter(Boolean);
const message = (e: unknown, fallback: string) => e instanceof Error ? e.message : fallback;
// 실행이 끝난 상태. 그 밖(locked · running)이면 계속 확인한다
const ENDED = ["done", "stopped", "failed"];

/** 이름만 등록하고 내 PC 의 에이전트를 그대로 돌려 연습 문항을 푸는 화면. 이름 → 터미널에서 연결 → 문항 풀기.
 *  실행 명령과 키 이름은 서버로 보내지 않고 화면의 명령을 만드는 데만 쓴다. */
export function LocalAgent({ agentId, onAgent, onCancel, onList, onFile }: {
  agentId: number | null; onAgent: (id: number) => void; onCancel: () => void; onList: () => void; onFile: () => void;
}) {
  const [name, setName] = useState("");
  const [job, setJob] = useState("");
  const [state, setState] = useState<LocalAgentState | null>(null);
  const [code, setCode] = useState<{ text: string; until: number } | null>(null); // 새로고침하면 사라진다. 새 코드를 받으면 된다
  const [relink, setRelink] = useState(false); // 이미 연결했던 에이전트를 다시 연결하는 중
  const [now, setNow] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [lost, setLost] = useState(false); // 상태를 못 읽는 중
  const heading = useRef<HTMLHeadingElement>(null);

  const connected = Boolean(state?.version) && !relink;
  const step = agentId === null ? 0 : connected ? 2 : 1;
  const watching = agentId !== null && (!state || step === 1 || Boolean(state.run && !ENDED.includes(state.run.status)));

  // 연결과 풀이 상태는 끝날 때까지 3초마다 본다.
  useEffect(() => {
    if (agentId === null || !watching) return;
    let active = true, timer = 0;
    const look = async () => {
      try {
        const next = await getLocalAgent(agentId);
        if (!active) return;
        setState(next); setLost(false);
        if (relink && !next.waiting && next.linked) { setRelink(false); setCode(null); }
      } catch { if (active) setLost(true); }
      if (active) timer = window.setTimeout(look, 3000);
    };
    void look();
    return () => { active = false; window.clearTimeout(timer); };
  }, [agentId, watching, relink]);
  useEffect(() => {
    if (!code) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [code]);
  const shown = useRef(step);
  useEffect(() => { // 단계가 바뀌면 새 제목으로 초점을 옮긴다
    if (shown.current === step) return;
    shown.current = step;
    heading.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [step]);

  async function register(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (!name.trim()) { setError("에이전트 이름을 적어 주십시오."); document.getElementById("local-name")?.focus(); return; }
    setBusy(true); setError("");
    try {
      const made = await registerLocalAgent({ name: name.trim(), ...(job.trim() ? { purpose: job.trim() } : {}) });
      setCode({ text: made.connection_code, until: Date.parse(made.expires_at) });
      onAgent(made.agent_id);
    } catch (err) { setError(message(err, "등록하지 못했습니다. 잠시 뒤 다시 시도해 주십시오.")); }
    finally { setBusy(false); }
  }
  async function newCode(again: boolean) {
    if (busy || agentId === null) return;
    setBusy(true); setError("");
    try {
      const made = await getRunnerLinkCode(agentId);
      setCode({ text: made.connection_code, until: Date.parse(made.expires_at) }); setNow(Date.now());
      setRelink(again); setState((prev) => prev && { ...prev, waiting: true });
    } catch (err) { setError(message(err, "연결 코드를 받지 못했습니다.")); }
    finally { setBusy(false); }
  }

  const shownName = state?.name ?? name.trim();
  const title = (text: string, note: string) => <div className="screen-title"><p className="small muted mb-2">{step + 1} / 3 · 러너로 내 에이전트 그대로 실행</p><h1 ref={heading} tabIndex={-1}>{text}</h1><p className="muted">{note}</p></div>;
  const alert = error && <p role="alert" className="err">{error}</p>;
  return <div className="registration reg-wizard">
    <nav className="reg-steps" aria-label="등록 단계"><ol>{STEPS.map(([label, note], i) => <li key={label} className={i < step ? "done" : i === step ? "on" : "later"} aria-current={i === step ? "step" : undefined}>
      <span className="reg-step-n" aria-hidden="true">{i < step ? "✓" : i + 1}</span><span><b>{label}{i < step && <span className="sr-only"> 끝남</span>}</b><small>{note}</small></span></li>)}</ol></nav>
    <div className="reg-main">
      {step === 0 && <>
        {title("에이전트 이름을 알려 주십시오", "설정 파일은 필요 없습니다. 에이전트는 내 PC에서 그대로 돌아갑니다.")}
        <form className="card" onSubmit={register} noValidate>
          <div className="field"><label htmlFor="local-name">에이전트 이름</label><input id="local-name" maxLength={80} placeholder="예: 고객 문의 봇" value={name} aria-invalid={Boolean(error) && !name.trim()} onChange={(e) => { setName(e.target.value); setError(""); }} /></div>
          <div className="field"><label htmlFor="local-job">하는 일 <span className="muted">선택</span></label><input id="local-job" maxLength={1000} placeholder="예: 고객 문의를 분류해 담당자에게 넘깁니다." value={job} onChange={(e) => setJob(e.target.value)} /></div>
          {alert}
          <div className="page-actions"><Button type="button" variant="outline" onClick={onCancel}>취소</Button><Button type="submit" disabled={busy}>{busy ? "등록하고 있습니다" : "연결 코드 받기"}</Button></div>
        </form>
        <p className="small muted mt-4">내 PC 대신 SlotAgent에서 돌리고 싶다면 <button type="button" className="underline" onClick={onFile}>설정 파일로 등록하기</button></p>
      </>}
      {step === 1 && <>
        {title("내 PC의 터미널에서 실행해 주십시오", "PowerShell에 명령을 붙여 넣고 물어보는 것에 답하면 연결됩니다.")}
        <Connect agentId={agentId!} code={code && code.until > now ? code.text : null} />
        <section className="card local-status" role="status" aria-label="연결 상태">
          {code && code.until > now
            ? <><b><span className="run-live-dot" aria-hidden="true" /> 연결을 기다리고 있습니다</b><p className="small muted">{new Date(code.until).toLocaleTimeString("ko-KR", { hour: "numeric", minute: "2-digit" })}까지 한 번만 쓸 수 있는 코드입니다. 연결되면 다음 화면으로 넘어갑니다.</p></>
            : <><b>{code ? "연결 코드가 만료됐습니다" : "연결 코드를 받아 주십시오"}</b><p className="small muted">새 코드를 받으면 위의 명령에 들어갑니다. 전에 받은 코드는 쓸 수 없게 됩니다.</p><Button disabled={busy} onClick={() => newCode(relink)}>새 코드 받기</Button></>}
          {lost && <p className="small">연결 상태를 확인하지 못하고 있습니다. 계속 다시 확인하겠습니다.</p>}
        </section>
        {alert}
        <p className="small muted mt-4">나중에 이어서 해도 됩니다. 내 에이전트 목록에 남아 있습니다. <button type="button" className="underline" onClick={onList}>내 에이전트 보기</button></p>
      </>}
      {step === 2 && state?.version && <>
        {title("내 PC와 연결됐습니다", "이제 연습 문항을 풀 수 있습니다. 푸는 동안 터미널을 닫지 마십시오.")}
        <section className="card"><h2>내 PC에서 알려 준 정보</h2>
          <dl className="friendly-facts"><dt>에이전트</dt><dd>{state.version.agent.name}</dd><dt>버전</dt><dd>{state.version.agent.version}</dd><dt>모델</dt><dd>{state.version.models.join(", ") || "알려 주지 않았습니다"}</dd><dt>등록 버전</dt><dd>{state.version.version_no}번째</dd></dl>
          <p className="small muted mt-3">실행 명령이나 명령에 적은 파일이 바뀌면 새 버전으로 등록됩니다.</p>
          <p className="small muted mt-3">연결은 이 PC에 저장됐습니다. 터미널을 닫았다면 썼던 명령을 그대로 다시 실행해 주십시오. &lsquo;직접 설정하기&rsquo;로 만든 명령은 <code>--code</code>와 그 뒤의 코드를 지우고 실행합니다. 다른 PC에서 쓰거나 명령을 잊었다면 다시 연결하면 됩니다.</p>
          <Button className="mt-3" size="sm" variant="outline" disabled={busy} onClick={() => newCode(true)}>다시 연결하기</Button>
        </section>
        <Practice state={state} onStarted={(run) => setState({ ...state, run })} />
        <Compare state={state} />
        <OwnTools agentId={state.agent_id} />
        {lost && <p role="status" className="small muted">상태를 확인하지 못하고 있습니다. 계속 다시 확인하겠습니다.</p>}
        {alert}
        <div className="page-actions"><Button variant="outline" onClick={onList}>내 에이전트 보기</Button></div>
      </>}
    </div>
    <aside className="reg-preview" aria-label="등록될 모습 미리보기"><p className="reg-preview-cap">내 에이전트에 이렇게 들어갑니다</p><div className="reg-pcard"><span className="pill">러너로 내 에이전트 그대로 실행</span><b className="reg-pcard-name">{shownName || "에이전트 이름"}</b>{step === 0 && <p className="small muted">{job.trim() || "하는 일은 비워도 됩니다"}</p>}
      <ul className="reg-ready">{["이름", "PC와 연결", "연습 문항 풀기"].map((label, i) => <li key={label} className={i < step || (i === 2 && state?.run?.status === "done") ? "y" : undefined}>{label}</li>)}</ul></div></aside>
  </div>;
}

/** 터미널에 붙여 넣을 명령 한 줄. 진짜 도구를 껐다고 확인하고 연결 코드를 받기 전에는 복사할 수 없다. */
function Command({ label, line, off, code, problem = "" }: { label: string; line: string; off: boolean; code: string | null; problem?: string }) {
  const [copied, setCopied] = useState("복사");
  async function copy() {
    try { await navigator.clipboard.writeText(line); setCopied("복사했습니다"); } catch { setCopied("직접 복사해 주십시오"); }
    window.setTimeout(() => setCopied("복사"), 2000);
  }
  return <><div className="local-cmd"><code tabIndex={0} aria-label={label}>{line}</code><Button size="sm" variant="outline" aria-label={`${label} ${copied}`} disabled={!off || !code || Boolean(problem)} onClick={copy}>{copied}</Button></div>
    <p className="small muted" role="status">{problem || (!off ? "2번을 확인하면 복사할 수 있습니다." : !code ? "아래에서 연결 코드를 받으면 복사할 수 있습니다." : "")}</p></>;
}

/** 설치 → 진짜 도구 끄기 → 명령 하나. 실행 파일·모델 회사·키는 러너가 터미널에서 물어본다(scripts/eng_runner_start.py agent). */
function Connect({ agentId, code }: { agentId: number; code: string | null }) {
  const [off, setOff] = useState(false);
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const start = `slotagent-runner agent --url ${origin} --code ${code ?? "<연결 코드>"} --profile agent-${agentId}`;
  return <section className="card local-connect">
    <h2>1. 러너 설치하기 (처음 한 번)</h2>
    <RunnerInstall />
    <h2 className="local-sec">2. 진짜 도구 끄기</h2>
    <p className="banner">에이전트에 진짜 Slack·GitHub 같은 도구가 연결돼 있으면 문항을 풀다가 진짜 서비스에 글을 쓸 수 있습니다. 러너가 모두 막지는 못하니 꼭 직접 꺼 주십시오.</p>
    <label className="local-check"><input type="checkbox" checked={off} onChange={(e) => setOff(e.target.checked)} /> 진짜 도구를 껐고, SlotAgent 연습 도구만 쓰게 했습니다</label>
    <h2 className="local-sec">3. 명령 붙여 넣기</h2>
    <p className="small muted">PowerShell에 아래 명령을 붙여 넣고, 물어보는 것에 답하십시오.</p>
    <Command label="실행할 명령" line={start} off={off} code={code} />
    <ul className="local-facts"><li><b>에이전트 파일</b>: 실행 파일을 PowerShell 창에 끌어다 놓으십시오.</li><li><b>모델 회사와 키</b>: 번호로 고르고 키를 붙여 넣으십시오. 키는 화면에 보이지 않고, 서버로 보내지 않습니다.</li></ul>
    <p className="small muted"><b>연결됐습니다</b>가 나오면 끝입니다. 푸는 동안 창을 켜 두십시오.</p>
    <details className="mt-3"><summary>내 에이전트 파일에 필요한 것</summary>
      <p className="small mt-3">러너는 문항마다 에이전트를 새로 실행합니다. 에이전트는 아래 네 가지를 해야 합니다.</p>
      <ul className="local-facts"><li>표준 입력으로 문항 글을 읽습니다.</li><li>첫 번째 인자나 <code>SLOTAGENT_MCP_URL</code> 환경 변수의 주소를 MCP 도구 서버로 씁니다.</li><li>그 서버에 <code>SLOTAGENT_MCP_TOKEN</code> 환경 변수의 값을 Bearer 토큰으로 보냅니다.</li><li>답은 연습 도구 <code>submit_answer</code>로 냅니다.</li></ul>
      <p className="small muted">Codex는 고칠 것이 없습니다. 파일 대신 <code>codex</code>라고 적으십시오.</p></details>
    <details className="mt-3"><summary>잘 안 될 때</summary>
      <p className="small mt-3"><code>--agent-version</code>이 필요하다는 오류가 나오면 전에 설치한 옛 러너입니다. 1번의 설치 명령을 새로 받아 다시 설치하십시오.</p></details>
    <details className="mt-3"><summary>직접 설정하기 (다른 회사 모델, 두 버전 비교)</summary><Custom agentId={agentId} code={code} off={off} /></details>
  </section>;
}

/** 묻지 않고 한 번에 돌리는 명령을 만든다. 다른 회사의 모델, 두 버전 비교, 파일 하나로 실행하지 않는 에이전트에 쓴다. */
function Custom({ agentId, code, off }: { agentId: number; code: string | null; off: boolean }) {
  const [command, setCommand] = useState('python my_agent.py "{mcp_url}"');
  // 모델 회사. 러너가 처음부터 여는 주소는 KEYS 의 네 곳뿐이라, 다른 회사는 주소도 받아 --allow-host 로 연다
  const [companies, setCompanies] = useState<string[]>([]);
  const [otherKeys, setOtherKeys] = useState("");
  const [hosts, setHosts] = useState("");
  const pick = (id: string) => setCompanies((now) => now.includes(id) ? now.filter((c) => c !== id)
    : id === "none" ? ["none"] : [...now.filter((c) => c !== "none"), id]);
  const custom = companies.includes("other");
  const keys = [...new Set([...Object.keys(KEYS).filter((id) => companies.includes(id)).map((id) => KEYS[id].name), ...(custom ? words(otherKeys) : [])])];
  const openHosts = custom ? words(hosts) : [];
  const [version, setVersion] = useState("1");
  const [other, setOther] = useState(""); // 함께 연결할 다른 버전의 실행 명령
  const [otherVersion, setOtherVersion] = useState("2");
  const badKey = keys.find((key) => !KEY_NAME.test(key));
  const problem = !command.trim() ? "실행 명령을 적어 주십시오." : !companies.length ? "에이전트가 쓰는 모델 회사를 골라 주십시오." : badKey ? "키 이름 칸에는 OPENAI_API_KEY 같은 이름만 적어 주십시오. 키 값은 넣지 마십시오."
    : custom && !keys.length && !openHosts.length ? "다른 회사의 키 이름이나 주소를 적어 주십시오."
    : openHosts.some((host) => !HOST.test(host)) ? "모델 서버 주소는 https:// 없이 api.example.com처럼 적어 주십시오."
    : [version, ...(other.trim() ? [otherVersion] : [])].some((v) => !/^[A-Za-z0-9][A-Za-z0-9._+-]*$/.test(v.trim())) ? "버전은 1.2.0처럼 영어·숫자·점으로 적어 주십시오." : "";
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const line = `slotagent-runner agent --url ${origin} --code ${code ?? "<연결 코드>"} --profile agent-${agentId} --agent-version ${version.trim()}${other.trim() ? ` --agent-version ${otherVersion.trim()}` : ""}${keys.map((key) => ` --pass-env ${key}`).join("")}${openHosts.map((host) => ` --allow-host ${host}`).join("")} -- ${command.trim()}${other.trim() ? ` --vs ${other.trim()}` : ""}`;
  return <>
    <div className="field mt-3"><label htmlFor="local-command">실행 명령</label><input id="local-command" className="mono" spellCheck={false} autoComplete="off" value={command} onChange={(e) => setCommand(e.target.value)} aria-describedby="local-command-note" />
      <small id="local-command-note">파일은 <code>D:\agent\my_agent.py</code>처럼 전체 경로로 적어 주십시오. <code>&quot;{"{mcp_url}"}&quot;</code> 자리에는 문항마다 도구 서버 주소가 들어가고, 접속 토큰은 <code>SLOTAGENT_MCP_TOKEN</code> 환경 변수로, 문항 글은 표준 입력으로 넘깁니다.</small></div>
    <div className="field" role="group" aria-labelledby="local-company"><span id="local-company" className="font-semibold">에이전트가 쓰는 모델 회사</span>
      <div className="flex flex-wrap gap-2 my-2">{[...Object.entries(KEYS).map(([id, k]) => [id, k.company]), ["other", "다른 회사"], ["none", "키가 필요 없어요"]].map(([id, label]) =>
        <Button key={id} type="button" size="sm" variant={companies.includes(id) ? "default" : "outline"} aria-pressed={companies.includes(id)} onClick={() => pick(id)}>{label}</Button>)}</div>
      <small>여러 개를 골라도 됩니다. 아래 명령을 치기 전에 같은 PowerShell 창에 키를 넣어 주십시오{keys.length > 0 && !badKey && <>: <code>{keys.map((key) => `$env:${key} = "내 키"`).join("; ")}</code></>}. Codex도 로그인 대신 OpenAI 키를 씁니다. 여기서 고르고 적은 것은 서버로 보내지 않습니다.</small></div>
    {custom && <><div className="field"><label htmlFor="local-keys">다른 회사의 키 이름</label><input id="local-keys" className="mono" spellCheck={false} autoComplete="off" placeholder="MISTRAL_API_KEY" value={otherKeys} onChange={(e) => setOtherKeys(e.target.value)} aria-describedby="local-keys-note" />
      <small id="local-keys-note">키 값이 아니라 환경 변수 이름만 적습니다. 여러 개면 쉼표로 나눕니다.</small></div>
      <div className="field"><label htmlFor="local-hosts">모델 서버 주소</label><input id="local-hosts" className="mono" spellCheck={false} autoComplete="off" placeholder="api.mistral.ai" value={hosts} onChange={(e) => setHosts(e.target.value)} aria-describedby="local-hosts-note" />
      <small id="local-hosts-note">러너는 위의 네 회사 말고는 막습니다. 여기 적은 주소는 열어 줍니다. 모델을 부르는 주소만 적어 주십시오.</small></div></>}
    <div className="field"><label htmlFor="local-version">에이전트 버전</label><input id="local-version" className="mono" spellCheck={false} autoComplete="off" value={version} onChange={(e) => setVersion(e.target.value)} aria-describedby="local-version-note" />
      <small id="local-version-note">내가 알아볼 수 있는 이름이면 됩니다.</small></div>
    <details className="mt-3"><summary>두 버전을 함께 연결해 비교하기</summary>
      <div className="field mt-3"><label htmlFor="local-other">다른 버전의 실행 명령</label><input id="local-other" className="mono" spellCheck={false} autoComplete="off" placeholder={'python my_agent_v2.py "{mcp_url}"'} value={other} onChange={(e) => setOther(e.target.value)} aria-describedby="local-other-note" />
        <small id="local-other-note">고친 파일은 다른 이름으로 저장해 주십시오. 두 버전이 같은 문항을 번갈아 풉니다.</small></div>
      <div className="field"><label htmlFor="local-other-version">다른 버전 이름</label><input id="local-other-version" className="mono" spellCheck={false} autoComplete="off" value={otherVersion} onChange={(e) => setOtherVersion(e.target.value)} /></div>
    </details>
    <Command label="직접 설정한 명령" line={line} off={off} code={code} problem={problem} />
  </>;
}

type Ids = { agent_version_id: number; slot_id: number; pack_version_id: number };
/** 실험을 만들어 시작한다. 채점에 AI 를 쓰는 서버면 그 비용을 먼저 보여 주고 확인을 받는다. */
function useStart(onStarted: (id: number, started: { status: string; trials_total: number }) => void) {
  const [asked, setAsked] = useState<{ id: number; quote: RunQuote } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function begin(id: number, quote: RunQuote) {
    const judge = quote.judge_krw?.[1] ?? 0;
    const started = judge > 0 ? await runExperiment(id, quote.quote_id, judge) : await runWithoutCost(id);
    setAsked(null);
    onStarted(id, started);
  }
  async function guarded(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await work(); } catch (e) { setError(message(e, "시작하지 못했습니다. 잠시 뒤 다시 시도해 주십시오.")); } finally { setBusy(false); }
  }
  /** candidates 의 첫째가 기준. 하나면 진단, 둘이면 비교 */
  async function prepare(ids: Ids, candidates: [number] | [number, number], count: number) {
    const request = { ...ids, candidate_ids: candidates };
    const plan = await proposePlan(request);
    // 문항은 유형 순서라 앞에서만 자르지 않고 고르게 고른다
    const all = plan.plan.tasks, size = Math.min(count, all.length);
    const tasks = Array.from({ length: size }, (_, i) => all[Math.floor(i * all.length / size)]) as typeof all;
    const made = await createExperiment({ ...ids, kind: candidates.length > 1 ? "compare" : "diagnose", candidates, prereg: plan.prereg, plan: { ...plan.plan, tasks }, reps: plan.reps,
      proposal: { request, as_of: plan.as_of } });
    const quote = await getRunQuote(made.experiment_id);
    if (quote.judge_krw === null) throw new Error("채점 비용을 알 수 없어 시작하지 않았습니다. 관리자에게 알려 주십시오.");
    if (quote.judge_krw[1] > 0) setAsked({ id: made.experiment_id, quote }); else await begin(made.experiment_id, quote);
  }
  const notice = <>
    {asked && <div className="note" role="group" aria-label="채점 비용 확인"><p><b>채점에 AI 비용이 듭니다.</b> 약 {asked.quote.judge_krw![0].toLocaleString()}~{asked.quote.judge_krw![1].toLocaleString()}원이고, 이 금액에 도달하면 채점을 멈춥니다.</p>
      <div className="row"><Button variant="outline" onClick={() => setAsked(null)}>취소</Button><Button disabled={busy} onClick={() => guarded(() => begin(asked.id, asked.quote))}>확인하고 시작하기</Button></div></div>}
    {error && <p role="alert" className="err">{error}</p>}
  </>;
  return { asked: asked !== null, busy, guarded, prepare, notice };
}

/** 연습 문항 수를 고르고 시작한다. */
function Practice({ state, onStarted }: { state: LocalAgentState; onStarted: (run: NonNullable<LocalAgentState["run"]>) => void }) {
  const [count, setCount] = useState(3);
  const { run } = state, version = state.version!;
  const going = run !== null && !ENDED.includes(run.status);
  const { asked, busy, guarded, prepare, notice } = useStart((id, started) =>
    onStarted({ experiment_id: id, status: started.status, total: started.trials_total, ended: 0, running: 0, passed: 0, held: 0, failed: 0 }));
  const ids = { agent_version_id: version.agent_version_id, slot_id: version.slot_id, pack_version_id: version.pack_version_id };

  return <section className="card" aria-labelledby="local-practice">
    <h2 id="local-practice">연습 문항으로 풀어 보기</h2>
    <ul className="local-facts"><li>조회 문항 14가지 유형에서 하나씩 골라 풉니다.</li><li>모델 비용은 내 키의 계정에서 나갑니다.</li><li>내 PC에서 돌린 참고 결과입니다. 다른 에이전트와 순위를 매기지 않습니다.</li></ul>
    {run && <div className="local-run" role="status">
      <b>{going ? run.ended >= run.total ? "채점하고 있습니다" : `문항을 풀고 있습니다 · ${run.ended} / ${run.total}` : run.status === "done" ? `${run.total}문항을 모두 풀었습니다` : "끝까지 풀지 못하고 멈췄습니다"}</b>
      {going && run.ended < run.total && run.running === 0 && <p className="small muted">터미널에서 문항을 받아 가기를 기다리고 있습니다. 터미널을 닫았다면 위에서 다시 연결해 주십시오.</p>}
      {run.status === "done" && <><dl className="local-score"><div><dt>통과</dt><dd>{run.passed}</dd></div><div><dt>보류</dt><dd>{run.held}</dd></div><div><dt>실패</dt><dd>{run.failed}</dd></div>{run.total > run.passed + run.held + run.failed && <div><dt>채점 못 함</dt><dd>{run.total - run.passed - run.held - run.failed}</dd></div>}</dl>
        <p className="small muted">보류는 답은 냈지만 SlotAgent 도구로 확인한 근거가 모자라 맞았다고 하지 못한 문항입니다.</p></>}
    </div>}
    {!going && !asked && <><div className="choices" role="group" aria-label="풀 문항 수">{[3, 7, 14].map((n) => <button type="button" key={n} className={`tchip${count === n ? " on" : ""}`} aria-pressed={count === n} onClick={() => setCount(n)}>{n}문항</button>)}</div>
      <Button disabled={busy} onClick={() => guarded(() => prepare(ids, [version.candidate_id], count))}>{busy ? "준비하고 있습니다" : run ? "다시 풀기" : "연습 문항 풀기"}</Button></>}
    {notice}
  </section>;
}

/** 내 실제 도구로 시험하는 명령. 문제·답·결과가 서버로 오지 않아 화면은 명령만 보여 준다. */
function OwnTools({ agentId }: { agentId: number }) {
  const origin = typeof window === "undefined" ? "" : window.location.origin;
  const steps: [string, string, string][] = [
    ["도구 읽기", "slotagent-runner tools servers.json --out eval.json", "servers.json은 평소 쓰는 mcpServers 설정과 같은 모양입니다. eval.json에서 조회만 하는 도구인데 write로 적힌 것은 read로 고쳐 주십시오."],
    ["문제 만들기", 'slotagent-runner draft eval.json --purpose "에이전트가 하는 일" --count 10', "AI가 내 자료로 문제를 만들고, 정답은 도구 응답에서 다시 계산합니다. OPENAI_API_KEY가 필요하고 비용은 내 계정에서 나갑니다. 맞는 문제만 approved를 true로 바꿔 주십시오."],
    ["풀고 비교하기", `slotagent-runner agent --url ${origin} --profile agent-${agentId} --own-tasks eval.json --out result.json`, "연결할 때처럼 에이전트 파일과 모델 키를 물어봅니다. --own-setups로 도구 구성을 비교할 수 있습니다. 두 버전을 비교하려면 ‘직접 설정하기’로 만든 명령에서 --code와 코드를 지우고 -- 앞에 --own-tasks eval.json --out result.json을 넣으십시오."],
  ];
  return <section className="card" aria-labelledby="local-own">
    <h2 id="local-own">내 실제 도구로 시험하기</h2>
    <ul className="local-facts"><li>러너가 내 MCP 서버를 대신 불러 줍니다. 쓰기 도구는 보내지 않고 가짜 결과를 줍니다.</li><li>문제·답·결과는 내 PC에만 남습니다. 도구 응답은 모델 회사로 전달되니 민감한 값을 뺀 자료를 써 주십시오.</li><li>참고 결과입니다. 웹 리포트와 바꿀지 판단에는 들어가지 않습니다.</li></ul>
    <details className="mt-3"><summary>실행할 명령 보기</summary>
      {steps.map(([label, line, note], i) => <div key={label} className="mt-3"><b>{i + 1}. {label}</b><div className="local-cmd"><code tabIndex={0} aria-label={`${label} 명령`}>{line}</code></div><p className="small muted">{note}</p></div>)}
    </details>
  </section>;
}

/** 두 버전 또는 두 도구 구성을 같은 문항으로 비교한다. 시작하면 실행 화면으로 넘어간다. */
function Compare({ state }: { state: LocalAgentState }) {
  const version = state.version!, { versions, tool_slots: slots, compare } = state;
  const [kind, setKind] = useState<"version" | "tools">(versions.length > 1 ? "version" : "tools");
  const [base, setBase] = useState<number | null>(null);
  const [other, setOther] = useState<number | null>(null);
  const [slotId, setSlotId] = useState<number | null>(null);
  const [made, setMade] = useState<{ slot: number; candidates: { candidate_id: number; name: string }[]; skipped: string[] } | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [count, setCount] = useState(14);
  const { asked, busy, guarded, prepare, notice } = useStart((id) => window.location.assign(`/?experiment=${id}`));
  const pack = { pack_version_id: version.pack_version_id };
  const newer = other ?? versions[0]?.agent_version_id, older = base ?? versions[1]?.agent_version_id;
  const shown = made?.slot === slotId ? made : null;
  const ready = kind === "version" ? versions.length > 1 && newer !== older : Boolean(shown && picked);

  const pickSlot = (id: number) => { setSlotId(id); setPicked(null); void guarded(async () => {
    const found = await autoCandidates(id, version.pack_version_id);
    setMade({ slot: id, ...found }); setPicked(found.candidates[0]?.candidate_id ?? null);
  }); };
  const start = () => guarded(async () => {
    if (kind === "version") {
      const pair = await addVersionCandidate(state.agent_id, older, newer);
      await prepare({ ...pack, agent_version_id: older, slot_id: pair.slot_id }, [pair.baseline_candidate_id, pair.candidate_id], count);
    } else {
      const slot = slots.find((s) => s.slot_id === slotId)!;
      await prepare({ ...pack, agent_version_id: version.agent_version_id, slot_id: slot.slot_id }, [slot.candidate_id, picked!], count);
    }
  });
  const choose = (id: string, label: string, value: number, set: (n: number) => void) => <div className="field"><label htmlFor={id}>{label}</label>
    <select id={id} value={value} onChange={(e) => set(Number(e.target.value))}>{versions.map((v) => <option key={v.agent_version_id} value={v.agent_version_id}>{v.version_no}번째 · {v.agent.version}</option>)}</select></div>;

  return <section className="card" aria-labelledby="local-compare">
    <h2 id="local-compare">무엇이 더 나은지 비교하기</h2>
    <ul className="local-facts"><li>같은 문항을 두 구성으로 풀어 차이를 보여 줍니다. 모델 비용은 내 키의 계정에서 나갑니다.</li><li>내 PC에서 돌려 다른 도구를 썼는지 확인할 수 없습니다. 그래서 차이만 알려 주고, 바꾸라고 추천하지는 않습니다.</li></ul>
    {compare && <p className="small">{ENDED.includes(compare.status) ? "지난 비교가 있습니다." : "비교가 진행 중입니다. 터미널을 닫지 마십시오."} <a className="underline" href={`/?experiment=${compare.experiment_id}`}>비교 보기</a></p>}
    <div className="choices" role="group" aria-label="비교할 것">{([["version", "에이전트 버전"], ["tools", "도구 구성"]] as const).map(([id, label]) =>
      <button type="button" key={id} className={`tchip${kind === id ? " on" : ""}`} aria-pressed={kind === id} onClick={() => setKind(id)}>{label}</button>)}</div>
    {kind === "version" && (versions.length > 1
      ? <>{choose("local-base", "지금 버전", older, setBase)}{choose("local-new", "비교할 버전", newer, setOther)}
        {newer === older && <p className="small err">서로 다른 버전을 골라 주십시오.</p>}
        <p className="small muted">두 버전의 명령을 한 터미널에 함께 연결해 두어야 합니다. 하나만 연결했다면 위에서 다시 연결해 주십시오.</p></>
      : <p className="small muted">아직 연결한 버전이 하나입니다. 위의 &lsquo;다시 연결하기&rsquo;를 누르고 &lsquo;직접 설정하기&rsquo;에 두 버전의 명령을 함께 적어 주십시오.</p>)}
    {kind === "tools" && <><p className="small muted">에이전트는 고치지 않아도 됩니다. {version.version_no}번째 버전에 보여 주는 연습 도구만 바꿉니다. 어떤 도구를 바꾸시겠습니까?</p>
      <div className="choices" role="group" aria-label="바꿀 도구">{slots.map((s) => <button type="button" key={s.slot_id} disabled={busy} className={`tchip${slotId === s.slot_id ? " on" : ""}`} aria-pressed={slotId === s.slot_id} onClick={() => pickSlot(s.slot_id)}>{s.name} {s.tools}개</button>)}</div>
      {shown && <><div className="choices" role="group" aria-label="바꾸는 방법">{shown.candidates.map((c) => <button type="button" key={c.candidate_id} className={`tchip${picked === c.candidate_id ? " on" : ""}`} aria-pressed={picked === c.candidate_id} onClick={() => setPicked(c.candidate_id)}>{c.name}</button>)}</div>
        {shown.skipped.map((why) => <p key={why} className="small muted">{why}</p>)}</>}</>}
    {!asked && <><div className="choices" role="group" aria-label="비교할 문항 수">{[14, 28, 70].map((n) => <button type="button" key={n} className={`tchip${count === n ? " on" : ""}`} aria-pressed={count === n} onClick={() => setCount(n)}>{n}문항</button>)}</div>
      <p className="small muted">두 구성이 {count}문항씩, 모두 {count * 2}번 풉니다.</p>
      <Button disabled={busy || !ready || (compare !== null && !ENDED.includes(compare.status))} onClick={start}>{busy ? "준비하고 있습니다" : "비교 시작하기"}</Button></>}
    {notice}
  </section>;
}
