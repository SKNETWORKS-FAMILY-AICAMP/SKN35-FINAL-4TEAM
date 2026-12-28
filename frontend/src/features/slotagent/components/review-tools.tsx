"use client";

import { useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ToolAccess } from "@/features/slotagent/mocks/demo";

const PAGE = 10;

/** 긴 기본 지시는 두 줄만 보여 주고 펼칠 수 있게 한다. */
export function ReviewPrompt({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const long = text.length > 90 || text.includes("\n");
  return <>
    <p className={`review-prompt ${open || !long ? "open" : ""}`}>{text}</p>
    {long && <button type="button" className="review-more" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "접기" : "전체 보기"}</button>}
  </>;
}

/** 등록 마지막 확인의 도구 목록. 실제로 바꾸는 도구를 먼저, 10개씩 나눠 보여 준다. */
export function ReviewTools({ tools, access }: { tools: string[]; access: ToolAccess[] }) {
  const [page, setPage] = useState(0);
  const kind = (name: string) => access.find((t) => t.name === name)?.access;
  const rank = (name: string) => (kind(name) === "write" ? 0 : kind(name) === "unknown" ? 1 : 2);
  const sorted = tools.map((name, i) => ({ name, i })).sort((a, b) => rank(a.name) - rank(b.name) || a.i - b.i).map((t) => t.name);
  const writes = sorted.filter((n) => kind(n) === "write").length;
  const unknown = sorted.filter((n) => kind(n) === "unknown").length;
  const reads = sorted.length - writes - unknown;
  const pages = Math.max(1, Math.ceil(sorted.length / PAGE));
  const current = Math.min(page, pages - 1);
  const start = current * PAGE;
  const shown = sorted.slice(start, start + PAGE);
  return <div className="review-tools">
    <div className="review-tools-sum">
      <span><b>{sorted.length}개</b>{writes ? <span className="muted"> · 바꾸는 도구 {writes}개 먼저</span> : null}</span>
      <span className="review-tools-pill">조회 {reads}{writes ? ` · 바꿈 ${writes}` : ""}{unknown ? ` · 확인 필요 ${unknown}` : ""}</span>
    </div>
    <ul className="review-tools-grid" aria-label={`도구 ${sorted.length}개 중 ${start + 1}~${start + shown.length}번째`}>
      {shown.map((name) => <li key={name} className={kind(name) ?? ""}><code title={name}>{name}</code>{kind(name) === "write" ? <small>바꿈</small> : kind(name) === "unknown" ? <small>확인 필요</small> : null}</li>)}
    </ul>
    {pages > 1 && <nav className="review-tools-pager" aria-label="도구 목록 페이지">
      <button type="button" aria-label="이전 도구 10개" disabled={current === 0} onClick={() => setPage(current - 1)}><ChevronLeft size={16} aria-hidden="true" /></button>
      <span className="review-tools-dots" aria-hidden="true">{Array.from({ length: pages }, (_, i) => <i key={i} className={i === current ? "on" : ""} />)}</span>
      <span aria-live="polite">{current + 1} / {pages}</span>
      <button type="button" aria-label="다음 도구 10개" disabled={current === pages - 1} onClick={() => setPage(current + 1)}><ChevronRight size={16} aria-hidden="true" /></button>
    </nav>}
  </div>;
}
