"use client";

import { useEffect, useRef, useState, type RefObject } from "react";
import { Button } from "@/components/ui/button";
import { logout } from "../auth";

/** 로그아웃 버튼. 누르면 한 번 더 묻고, 확인하면 로그아웃한 뒤 next 로 이동합니다.
 *  askRef 를 주면 버튼을 그리지 않고, 그 ref 로 확인 창을 연다(예: 프로필 메뉴의 항목). */
export function LogoutConfirm({ next = "/", className, askRef }: { next?: string; className?: string; askRef?: RefObject<(() => void) | null> }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  function open() { setFailed(false); dialog.current?.showModal(); }
  useEffect(() => { if (askRef) askRef.current = open; });
  function close() { if (!busy) dialog.current?.close(); }
  async function leave() {
    setBusy(true);
    setFailed(false);
    try { await logout(); window.location.assign(next); } catch { setFailed(true); setBusy(false); }
  }

  return <>
    {!askRef && <Button variant="outline" size="sm" className={className} onClick={open}>로그아웃</Button>}
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="logout-title" aria-describedby="logout-body"
      onCancel={(e) => { if (busy) e.preventDefault(); }}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <h2 id="logout-title">로그아웃하시겠습니까?</h2>
      <p id="logout-body">계정에 저장한 에이전트와 비교는 그대로 남습니다.<br />다시 로그인하면 이어서 볼 수 있습니다.</p>
      {failed && <p role="alert" className="confirm-error">로그아웃하지 못했습니다. 다시 눌러 주십시오.</p>}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus disabled={busy} onClick={close}>취소</Button>
        <Button disabled={busy} onClick={leave}>{busy ? "로그아웃하는 중…" : "로그아웃하기"}</Button>
      </div>
    </dialog>
  </>;
}
