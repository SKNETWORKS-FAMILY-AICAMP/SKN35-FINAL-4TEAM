"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { withdraw } from "../auth";

/** 회원 탈퇴 버튼. 되돌릴 수 없어서 한 번 더 묻고, 탈퇴하면 홈을 새로 불러온다. 처음 초점은 '취소'. */
export function WithdrawConfirm({ subscribed }: { subscribed: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function close() { if (!busy) dialog.current?.close(); }
  async function leave() {
    setBusy(true); setError("");
    try { await withdraw(); window.location.assign("/"); }
    catch (err) { setError(err instanceof Error ? err.message : "탈퇴하지 못했습니다. 잠시 뒤 다시 해 주십시오."); setBusy(false); }
  }
  return <>
    <Button size="sm" variant="outline" className="delete-button" onClick={() => { setError(""); dialog.current?.showModal(); }}>탈퇴하기</Button>
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="withdraw-title" aria-describedby="withdraw-body"
      onCancel={(e) => { if (busy) e.preventDefault(); }}
      onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
      <h2 id="withdraw-title">SlotAgent에서 탈퇴하시겠습니까?</h2>
      <div id="withdraw-body">
        <p>계정 정보가 지워지고 모든 기기에서 로그아웃됩니다. 탈퇴한 뒤에는 되돌릴 수 없습니다.</p>
        {subscribed && <p><b>남은 Plus 이용 기간도 바로 끝납니다.</b></p>}
        <p>에이전트·비교 기록은 이름과 이메일을 지운 채 남습니다.</p>
        <p>다시 가입해도 무료 비교 횟수는 새로 드리지 않습니다.</p>
      </div>
      {error && <p role="alert" className="confirm-error">{error}</p>}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus disabled={busy} onClick={close}>취소</Button>
        <Button className="danger-button" disabled={busy} onClick={leave}>{busy ? "탈퇴하는 중…" : "탈퇴하기"}</Button>
      </div>
    </dialog>
  </>;
}
