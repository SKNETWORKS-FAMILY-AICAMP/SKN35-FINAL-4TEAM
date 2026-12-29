"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { compareOwnTasks, draftOwnTasks, getOwnTasksJob, getOwnTools, type OwnCompare, type OwnTask, type OwnTools } from "../api";

// 문제와 결과는 이 브라우저에만 둔다. 접속 키는 어디에도 저장하지 않는다.
const storeKey = (slotId: number) => `slotagent-own-tasks-${slotId}`;
type Item = OwnTask & { ok: boolean };
const show = (value: unknown) => Array.isArray(value) ? value.join(", ") : typeof value === "number" ? value.toLocaleString("ko-KR", { maximumFractionDigits: 10 }) : String(value);
const guideMark = "\n\n답은 아래 칸으로 냅니다.";
type Rule = { field?: string; cmp?: string; value?: unknown };
type Source = { description?: string; tool?: string; arguments?: Record<string, unknown>; path?: string; op?: string; where?: Rule[]; field?: string };
const opNames: Record<string, string> = { value: "값 읽기", count: "개수", sum: "합계", min: "가장 작은 값", max: "가장 큰 값", list: "목록" };
const cmpNames: Record<string, string> = { eq: "=", ne: "≠", gt: ">", gte: "≥", lt: "<", lte: "≤" };

export function OwnTools({ slotId, candidateIds }: { slotId: number; candidateIds: number[] }) {
  const [about, setAbout] = useState<OwnTools | null>(null);
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [tokens, setTokens] = useState<Record<string, string>>({});
  const [purpose, setPurpose] = useState("");
  const [count, setCount] = useState(5);
  const [reps, setReps] = useState(1);
  const [items, setItems] = useState<Item[]>([]);
  const [rejected, setRejected] = useState<string[]>([]);
  const [result, setResult] = useState<OwnCompare | null>(null);
  const [spent, setSpent] = useState<number | null>(null);
  const [busy, setBusy] = useState<"" | "draft" | "compare">("");
  const [error, setError] = useState("");
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  useEffect(() => {
    let current = true;
    getOwnTools(slotId).then((found) => {
      if (!current) return;
      setAbout(found); setPurpose(found.purpose);
      try {
        const saved = JSON.parse(localStorage.getItem(storeKey(slotId)) ?? "null");
        if (saved && Array.isArray(saved.items)) { setItems(saved.items); setUrls(saved.urls ?? {}); }
      } catch { /* 저장한 것이 깨졌으면 새로 시작 */ }
    }, (reason: Error) => { if (current) setError(reason.message); });
    return () => { current = false; };
  }, [slotId]);
  useEffect(() => { setResult(null); }, [candidateIds.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  const keep = (next: Item[]) => {
    setItems(next); setResult(null);
    try { localStorage.setItem(storeKey(slotId), JSON.stringify({ items: next, urls })); } catch { /* 저장 못 해도 지금 화면에서는 쓸 수 있음 */ }
  };
  const servers = () => Object.fromEntries((about?.servers ?? []).map((name) =>
    [name, { url: (urls[name] ?? "").trim(), ...(tokens[name]?.trim() ? { token: tokens[name].trim() } : {}) }]));
  async function run<T>(kind: "draft" | "compare", start: () => Promise<{ job_id: string }>, done: (value: T) => void) {
    setBusy(kind); setError(""); setSpent(null);
    try {
      const { job_id } = await start();
      let job = await getOwnTasksJob<T>(job_id);
      while (job.status === "running" && alive.current) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        if (!alive.current) return;
        job = await getOwnTasksJob<T>(job_id);
      }
      if (!alive.current) return;
      setSpent(job.spent_krw ?? null);
      if (job.status === "failed" || !job.result) throw new Error(job.message ?? "처리하지 못했습니다. 잠시 뒤 다시 시도해 주십시오.");
      done(job.result);
    } catch (e) { if (alive.current) setError((e as Error).message); }
    finally { if (alive.current) setBusy(""); }
  }
  const draft = () => {
    if (items.length && !window.confirm("지금 있는 문제를 지우고 새로 만드시겠습니까?")) return;
    return run<{ tasks: OwnTask[]; rejected: string[] }>("draft", () => draftOwnTasks(slotId, { servers: servers(), purpose: purpose.trim(), count }),
      (made) => { keep(made.tasks.map((task) => ({ ...task, ok: false }))); setRejected(made.rejected); });
  };
  const chosen = items.filter((item) => item.ok);
  const compare = () => run<OwnCompare>("compare", () => compareOwnTasks(slotId, { servers: servers(), candidate_ids: candidateIds, reps,
    tasks: chosen.map(({ code, prompt, expected, evidence }) => ({ code, prompt, expected, evidence })) }), setResult);

  if (!about) return error ? <p role="alert" className="err">{error}</p> : <p role="status" className="small muted">내 도구를 확인하고 있습니다.</p>;
  const ready = about.servers.every((name) => urls[name]?.trim());
  return <div className="own-tools" aria-busy={!!busy}>
    <p className="small muted">내 도구 서버의 실제 자료로 문제를 만듭니다. 정답은 AI가 쓰지 않고 프로그램이 서버에서 읽어 계산합니다. 내가 맞다고 표시한 문제만 비교에 씁니다.</p>
    <fieldset disabled={!!busy} className="mt-4">
      <legend className="mb-2"><b>도구 서버 주소</b></legend>
      {about.servers.map((name) => <div key={name} className="field">
        <label htmlFor={`own-url-${name}`}>{name} 주소</label>
        <input id={`own-url-${name}`} type="url" autoComplete="off" value={urls[name] ?? ""} placeholder="https://tools.example.com/mcp" onChange={(e) => setUrls({ ...urls, [name]: e.target.value })} />
        <label htmlFor={`own-key-${name}`} className="mt-2">{name} 접속 키 (필요할 때만)</label>
        <input id={`own-key-${name}`} type="password" autoComplete="off" value={tokens[name] ?? ""} onChange={(e) => setTokens({ ...tokens, [name]: e.target.value })} />
      </div>)}
      <p className="small muted">{about.public_only ? "인터넷에서 열리는 https 주소만 쓸 수 있습니다. " : ""}접속 키는 저장하지 않습니다. 도구의 응답은 AI 모델 회사로 전달되니 개인정보를 뺀 시험용 자료를 연결해 주십시오. 내용을 바꾸는 도구는 실제로 실행하지 않습니다.</p>
      <div className="field mt-4"><label htmlFor="own-purpose">에이전트가 하는 일</label>
        <input id="own-purpose" value={purpose} maxLength={500} onChange={(e) => setPurpose(e.target.value)} /></div>
      <div className="field"><label htmlFor="own-count">만들 문제 수</label>
        <select id="own-count" value={count} onChange={(e) => setCount(Number(e.target.value))}>{[3, 5, 10].map((n) => <option key={n} value={n}>{n}개</option>)}</select></div>
      <Button variant={items.length ? "outline" : "default"} disabled={!!busy || !ready || !purpose.trim()} onClick={draft}>{busy === "draft" ? "문제를 만들고 있습니다" : items.length ? "문제 새로 만들기" : "내 도구로 문제 만들기"}</Button>
      <p className="small muted mt-1">한 번에 약 {about.draft_limit_krw.toLocaleString("ko-KR")}원에서 멈춥니다.</p>
    </fieldset>
    {busy && <p role="status" className="small muted mt-2">1~5분 걸릴 수 있습니다. 이 화면을 닫으면 결과를 받을 수 없습니다.</p>}
    {error && <p role="alert" className="err mt-2">{error}</p>}
    {items.length > 0 && <fieldset disabled={!!busy} className="mt-4">
      <legend className="mb-2"><b>문제와 정답 확인</b> <span className="small muted">{chosen.length}/{items.length}개 확인</span></legend>
      <p className="small muted">질문이 자연스럽고 정답이 맞는 것만 골라 주십시오.</p>
      {items.map((item) => <div key={item.code} className="mt-2">
        <label className="opt"><input type="checkbox" checked={item.ok} onChange={(e) => keep(items.map((other) => other.code === item.code ? { ...other, ok: e.target.checked } : other))} />
          <span><b>{item.code}</b> {item.prompt.split(guideMark)[0]}
            {Object.entries(item.expected).map(([key, value]) => <span key={key} className="small" style={{ display: "block" }}><b>정답</b> {show(value)} <span className="muted">{(item.evidence[key] as Source)?.description ?? key}</span></span>)}</span></label>
        {Object.values(item.evidence as Record<string, Source>).some((from) => /\[\d+\]/.test(from.path ?? "")) && <p className="small muted">목록에서 몇 번째 값을 골라 읽은 정답입니다. 질문이 묻는 것이 맞는지 직접 확인해 주십시오.</p>}
        <details className="small"><summary>정답을 찾은 방법</summary>
          <ul className="list-disc pl-5">{Object.entries(item.evidence as Record<string, Source>).map(([key, from]) => <li key={key}>
            <code>{from.tool}</code> {JSON.stringify(from.arguments ?? {})} → {from.path || "응답 전체"}{from.where?.length ? ` 중 ${from.where.map((r) => `${r.field} ${cmpNames[r.cmp ?? "eq"] ?? r.cmp} ${show(r.value)}`).join(", ")}` : ""} → {from.field ? `${from.field} ` : ""}{opNames[from.op ?? "value"] ?? from.op}</li>)}</ul></details>
      </div>)}
      {rejected.length > 0 && <details className="small mt-2"><summary>쓸 수 없어서 뺀 문제 {rejected.length}개</summary><ul className="list-disc pl-5">{rejected.map((reason, i) => <li key={i}>{reason}</li>)}</ul></details>}
      <div className="field mt-4"><label htmlFor="own-reps">문제마다 푸는 횟수</label>
        <select id="own-reps" value={reps} onChange={(e) => setReps(Number(e.target.value))}>{[1, 2, 3].map((n) => <option key={n} value={n}>{n}번</option>)}</select></div>
      <Button disabled={!!busy || !ready || !chosen.length || !candidateIds.length} onClick={compare}>{busy === "compare" ? "비교하고 있습니다" : `확인한 ${chosen.length}문제로 비교하기`}</Button>
      <p className="small muted mt-1">{candidateIds.length ? `구성 ${candidateIds.length + 1}개로 모두 ${(candidateIds.length + 1) * chosen.length * reps}번 풉니다. 약 ${about.compare_limit_krw.toLocaleString("ko-KR")}원에서 멈춥니다.` : "위에서 비교할 후보를 골라 주십시오."}</p>
    </fieldset>}
    {result && <div role="region" aria-label="내 도구로 비교한 결과" className="mt-4">
      <h3>비교 결과</h3>
      {result.tasks_compared === 0 ? <p>끝까지 비교한 문제가 없습니다.</p> : <div style={{ overflowX: "auto" }}><table>
        <thead><tr><th scope="col">구성</th><th scope="col">정답과 같음</th><th scope="col">1번 평균 비용</th></tr></thead>
        <tbody>{result.setups.map((setup, i) => <tr key={setup.candidate_id}><th scope="row">{setup.name}{i === 0 && <span className="small muted"> · 지금 구성</span>}</th>
          <td>{setup.passed}/{setup.tried}</td><td>{setup.avg_cost_krw === null ? "-" : `${setup.avg_cost_krw.toLocaleString("ko-KR")}원`}</td></tr>)}</tbody></table></div>}
      {result.setups.slice(1).filter((s) => s.better_than_first.length || s.worse_than_first.length).map((s) => <p key={s.candidate_id} className="small mt-1">
        {s.name}: {s.better_than_first.length > 0 && `지금보다 더 맞힌 문제 ${s.better_than_first.join(", ")}`}{s.better_than_first.length > 0 && s.worse_than_first.length > 0 && " · "}{s.worse_than_first.length > 0 && `덜 맞힌 문제 ${s.worse_than_first.join(", ")}`}</p>)}
      {result.tasks_left_out.length > 0 && <p className="small mt-1">비교에서 뺀 문제: {result.tasks_left_out.join(", ")}{result.data_changed.length > 0 ? ` (도중에 자료가 바뀐 문제: ${result.data_changed.join(", ")})` : " (오류나 비용 상한으로 다 풀지 못했습니다)"}</p>}
      <p className="banner mt-2">참고용 결과입니다. 문제 수가 적고 자료가 고정되지 않아 후보를 채택할지는 판정하지 않습니다.</p>
    </div>}
    {spent !== null && <p className="small muted mt-2">방금 쓴 비용 {spent.toLocaleString("ko-KR", { maximumFractionDigits: 0 })}원</p>}
  </div>;
}
