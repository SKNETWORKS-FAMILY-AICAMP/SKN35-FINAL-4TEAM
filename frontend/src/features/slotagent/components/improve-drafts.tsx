"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { getSlotBotSummary, makeDrafts, registerCandidate, type Draft } from "../api";
import { compareHref } from "../compare-href";

const METHOD = { promote: "검색으로 못 찾은 도구를 처음부터 보이기", describe: "도구 설명 고치기" } as const;
const NONE: Record<string, string> = {
  no_cause: "개선에 활용할 만한 도구 사용 차이를 찾지 못했습니다.",
  prompt_side: "도구보다 답을 쓰는 방식에서 틀린 문항이 많아, 도구를 고쳐서는 나아지기 어렵습니다.",
  empty_proposal: "쓸 만한 새 설명을 만들지 못했습니다.",
  all_loaded: "모든 도구를 처음부터 보이게 되어 지금 구성과 같아집니다.",
};

// 연습 문항에서 틀린 기록으로 고친 후보를 만들고, 사람이 확인한 것만 등록합니다.
export function ImproveDrafts({ experimentId, chatMode = false, authorize }: { experimentId: number; chatMode?: boolean; authorize?: () => Promise<boolean> }) {
  const titleId = useId();
  const [result, setResult] = useState<Awaited<ReturnType<typeof makeDrafts>> | null>(null);
  const [added, setAdded] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const alive = useRef(true);
  const inFlight = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);

  async function act(work: () => Promise<void>) {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true); setError("");
    try {
      if (authorize && !await authorize()) throw new Error("로그인 상태가 변경되었습니다. 다시 로그인해 주십시오.");
      if (alive.current) await work();
    } catch (e) { if (alive.current) setError((e as Error).message); }
    finally { inFlight.current = false; if (alive.current) setBusy(false); }
  }
  const make = () => act(async () => {
    let next = await makeDrafts(experimentId);
    while (next.status === "running" && alive.current) {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      if (!alive.current) return;
      next = await makeDrafts(experimentId);
    }
    if (next.status === "failed") throw new Error("고친 후보를 만들지 못했습니다. 잠시 뒤 다시 시도해 주십시오.");
    if (alive.current) setResult(next);
  });
  const add = (register: NonNullable<Draft["register"]>) => act(async () => {
    if (!result) return;
    if (chatMode && (await getSlotBotSummary(experimentId)).status !== "ready") throw new Error("최종 결과를 다시 확인해 주십시오.");
    if (!alive.current) return;
    await registerCandidate(result.slot_id, register);
    setAdded((prev) => [...prev, register.label]);
  });

  return <section className={`${chatMode ? "mt-4" : "card mt-4"} improve-drafts`} aria-labelledby={titleId}>
    <h2 id={titleId}>고친 후보 만들기</h2>
    <p className="small muted">연습 문항에서 틀린 기록을 보고 후보의 도구 설정을 고칩니다. 확인하고 등록한 것만 다음 비교에 쓸 수 있습니다.</p>
    {chatMode && !result && <p>모델 호출 비용이 발생합니다. 이 실험의 지원 대상 후보 전체에 대한 초안을 만들며, 등록은 별도로 확인해야 합니다.</p>}
    {!result && <Button variant="outline" disabled={busy} onClick={make}>{busy ? "만드는 중입니다" : chatMode ? "비용에 동의하고 개선 초안 생성" : "틀린 문항으로 고친 후보 만들기"}</Button>}
    {busy && !result && <p role="status" className="small muted mt-2">1~2분 걸릴 수 있습니다.</p>}
    {error && <p role="alert" className="err">{error}</p>}
    {result?.drafts.map((draft) => <div key={`${draft.label}-${draft.method}`} className="improve-draft">
      <h3>후보 {draft.label} · {METHOD[draft.method]}</h3>
      {!draft.register ? <p>{NONE[draft.status] ?? "고친 후보를 만들지 못했습니다."}</p> : <>
        {draft.shown.length > 0 && <p>처음부터 보일 도구: {draft.shown.join(", ")}</p>}
        {draft.changes.map(({ tool, before, after }) => <div key={tool} className="improve-change">
          <h4>{tool}</h4>
          <dl className="improve-diff">
            <div><dt>지금 설명</dt><dd>{before}</dd></div>
            <div className="after"><dt>고친 설명</dt><dd>{after}</dd></div>
          </dl>
        </div>)}
        {draft.check.length > 0 && <p className="banner">{draft.check.join(", ")}의 새 설명에 채점에 쓰는 낱말이 들어 있습니다. 문항에만 맞춘 설명이 아닌지 확인해 주십시오.</p>}
        {added.includes(draft.register.label) ? <p role="status">후보로 등록했습니다.</p>
          : <Button disabled={busy} onClick={() => add(draft.register!)}>확인했고 후보로 등록</Button>}
      </>}
    </div>)}
    {result && added.length > 0 && <p className="mt-4">
      <a href={compareHref(result.agent_version_id, result.slot_id)}>고친 후보로 다시 비교하기</a>
    </p>}
  </section>;
}
