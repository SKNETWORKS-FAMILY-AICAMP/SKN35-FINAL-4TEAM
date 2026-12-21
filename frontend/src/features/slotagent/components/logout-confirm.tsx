"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { logout } from "../auth";

/** 로그아웃 버튼. 누르면 한 번 더 묻고, 확인하면 로그아웃한 뒤 next 로 이동합니다. */
export function LogoutConfirm({ next = "/", className }: { next?: string; className?: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  function close() { if (!busy) dialog.current?.close(); }
  async function leave() {
    setBusy(true);
    setFailed(false);
    try { await logout(); window.location.assign(next); } catch { setFailed(true); setBusy(false); }
  }

  return <>
    <Button variant="outline" size="sm" className={className} onClick={() => { setFailed(false); dialog.current?.showModal(); }}>로그아웃</Button>
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="logout-title" aria-describedby="logout-body"
      onCancel={(e) => { if (busy) e.preventDefault(); }}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <h2 id="logout-title">로그아웃할까요?</h2>
      <p id="logout-body">계정에 저장한 에이전트와 실험은 그대로 남아요. 다시 로그인하면 이어서 볼 수 있어요.</p>
      {failed && <p role="alert" className="confirm-error">로그아웃하지 못했어요. 다시 눌러 주세요.</p>}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus disabled={busy} onClick={close}>취소</Button>
        <Button disabled={busy} onClick={leave}>{busy ? "로그아웃하는 중…" : "로그아웃하기"}</Button>
      </div>
    </dialog>
  </>;
}
