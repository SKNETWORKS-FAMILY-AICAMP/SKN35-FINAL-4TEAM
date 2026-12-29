"use client";

import Link from "next/link";
import { useEffect, useId, useRef } from "react";
import { Button } from "@/components/ui/button";

/** Free 사용자 에이전트 한도. 서버(eng_limits.FREE_AGENTS)와 같게 둔다. 바뀌면 같이 고친다. */
export const FREE_AGENT_LIMIT = 3;

/** Free 요금제에서 보관하지 않은 에이전트가 한도만큼 있을 때 '에이전트 등록'을 누르면 여는 업그레이드 안내. 처음 초점은 '닫기'. */
export function AgentLimitDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return <dialog ref={dialog} className="confirm-dialog limit-dialog" aria-labelledby={id} aria-describedby={`${id}-body`}
    onClose={onClose} onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
    <h2 id={id}>에이전트를 더 등록하려면 Plus로 업그레이드해 주십시오</h2>
    <div id={`${id}-body`}>
      <p>Free 요금제는 에이전트를 {FREE_AGENT_LIMIT}개까지 등록할 수 있습니다.<br />Plus는 개수 제한 없이 등록할 수 있습니다.</p>
      <p className="small muted">쓰지 않는 에이전트를 삭제해도 자리가 생깁니다.</p>
    </div>
    <div className="confirm-actions">
      <Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>닫기</Button>
      <Button asChild><Link href="/checkout">Plus로 업그레이드</Link></Button>
    </div>
  </dialog>;
}

/** Free 사용자가 '다른 에이전트와 비교하기'를 누르면 여는 Plus 안내. 에이전트끼리 비교는 Plus 전용(①, 12/27). 처음 초점은 '닫기'. */
export function PlusCompareDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return <dialog ref={dialog} className="confirm-dialog limit-dialog" aria-labelledby={id} aria-describedby={`${id}-body`}
    onClose={onClose} onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
    <h2 id={id}>다른 에이전트와 비교하려면 Plus로 업그레이드해 주십시오</h2>
    <div id={`${id}-body`}>
      <p>Free 요금제는 내 에이전트의 도구를 바꿔 평가할 수 있습니다.<br />Plus는 내 다른 에이전트, 다른 사용자의 에이전트, 외부 CLI 에이전트와도 비교할 수 있습니다.</p>
    </div>
    <div className="confirm-actions">
      <Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>닫기</Button>
      <Button asChild><Link href="/checkout">Plus로 업그레이드</Link></Button>
    </div>
  </dialog>;
}
