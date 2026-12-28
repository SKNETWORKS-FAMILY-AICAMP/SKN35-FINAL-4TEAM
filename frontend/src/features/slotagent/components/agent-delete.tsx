"use client";

import { useId, useRef, useState, type ReactNode } from "react";
import { Archive, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { deleteAgent, setAgentArchived } from "../api";

/** 삭제 버튼. 누르면 한 번 더 묻고, 확인하면 onDelete 를 부른다. 처음 초점은 '취소'라 실수로 지우지 않는다. */
export function DeleteConfirm({ label, title, children, onDelete }: { label: string; title: string; children: ReactNode; onDelete: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  return <>
    <Button variant="outline" size="sm" className="delete-button" aria-label={label} onClick={() => dialog.current?.showModal()}>
      <Trash2 size={15} aria-hidden="true" /> 삭제
    </Button>
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby={id}
      onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
      <h2 id={id}>{title}</h2>
      {children}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>취소</Button>
        <Button className="danger-button" onClick={() => { dialog.current?.close(); onDelete(); }}>삭제하기</Button>
      </div>
    </dialog>
  </>;
}

/** 이 브라우저에만 있는 에이전트의 삭제. 서버에 없으니 목록에서 지우면 끝난다. */
export function AgentDelete({ name, onDelete }: { name: string; onDelete: () => void }) {
  return <DeleteConfirm label={`${name} 삭제`} title={`‘${name}’ 에이전트를 삭제하시겠습니까?`} onDelete={onDelete}>
    <p>이 브라우저의 에이전트 목록에서 지웁니다. 지난 비교 기록은 그대로 남습니다.</p>
  </DeleteConfirm>;
}

/** 서버에 등록한 에이전트 삭제. 기록까지 지우지 않고 목록에서 없앤다(①, 12/27). 비교 기록을 지우면 Free 횟수가 살아나서 결과는 남긴다.
 *  진행 중인 비교가 있으면 서버가 422 로 거절하고, 그 문구를 창 안에 그대로 보여 준다. */
export function AgentServerDelete({ name, serverAgentId, onDeleted }: { name: string; serverAgentId: number; onDeleted: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function remove() {
    setBusy(true); setError("");
    try { await deleteAgent(serverAgentId); dialog.current?.close(); onDeleted(); }
    catch (err) { setError(err instanceof Error ? err.message : "삭제하지 못했습니다. 잠시 뒤 다시 해 주십시오."); }
    finally { setBusy(false); }
  }
  return <>
    <Button variant="outline" size="sm" className="delete-button" aria-label={`${name} 삭제`} onClick={() => { setError(""); dialog.current?.showModal(); }}>
      <Trash2 size={15} aria-hidden="true" /> 삭제
    </Button>
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby={id}
      onClick={(e) => { if (e.target === e.currentTarget && !busy) dialog.current?.close(); }}>
      <h2 id={id}>‘{name}’ 에이전트를 삭제하시겠습니까?</h2>
      <p><b>되돌릴 수 없습니다. 지난 비교 결과는 남습니다.</b></p>
      <ul className="withdraw-list">
        <li>내 에이전트 목록과 비교 상대 목록에서 사라집니다.</li>
        <li>러너 연결과 비교 상대 공개가 끊깁니다.</li>
        <li>지난 비교·결과·리포트는 지금 조회 기한까지 볼 수 있습니다.</li>
        <li>시작하지 않은 비교 초안은 남지만 시작할 수 없습니다.</li>
        <li>Free 요금제라면 에이전트 자리가 하나 빕니다.</li>
      </ul>
      <p className="small muted">진행 중인 비교가 있으면 끝나거나 멈춘 뒤에 삭제할 수 있습니다.</p>
      {error && <p className="err" role="alert">{error}</p>}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus disabled={busy} onClick={() => dialog.current?.close()}>취소</Button>
        <Button className="danger-button" disabled={busy} onClick={remove}>{busy ? "삭제하는 중…" : "삭제하기"}</Button>
      </div>
    </dialog>
  </>;
}

/** 서버에 등록한 에이전트를 보관한다(되돌릴 수 있음). 시작한 비교의 기록을 남겨야 해서 서버에 삭제 API 가 없다.
 *  보관하면 새 비교에 쓸 수 없고, 무료 요금제의 에이전트 개수에서도 빠진다. serverAgentId 가 없는 예전 등록은 계정 설정에서 보관하게 안내한다. */
export function AgentArchive({ name, serverAgentId, onArchived }: { name: string; serverAgentId?: number; onArchived: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function archive() {
    if (!serverAgentId) return;
    setBusy(true); setError("");
    try { await setAgentArchived(serverAgentId, true); dialog.current?.close(); onArchived(); }
    catch (err) { setError(err instanceof Error ? err.message : "보관하지 못했습니다. 잠시 뒤 다시 해 주십시오."); }
    finally { setBusy(false); }
  }
  return <>
    <Button variant="outline" size="sm" className="delete-button" aria-label={`${name} 보관하기`} onClick={() => { setError(""); dialog.current?.showModal(); }}>
      <Archive size={15} aria-hidden="true" /> 보관하기
    </Button>
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby={id}
      onClick={(e) => { if (e.target === e.currentTarget && !busy) dialog.current?.close(); }}>
      <h2 id={id}>‘{name}’ 에이전트를 보관하시겠습니까?</h2>
      <p>보관하면 새 비교에 쓸 수 없습니다. 이미 시작한 비교와 결과는 그대로 남고, 무료 요금제의 에이전트 개수에서도 빠집니다.</p>
      {serverAgentId ? <p>설정 → ‘내 계정 보기’의 에이전트 목록에서 언제든 되돌릴 수 있습니다.</p> : <p>이 브라우저에 서버 에이전트 번호가 없어서 여기서는 보관할 수 없습니다. 설정 → ‘내 계정 보기’의 에이전트 목록에서 보관해 주십시오.</p>}
      {error && <p className="err" role="alert">{error}</p>}
      <div className="confirm-actions">
        <Button variant="outline" autoFocus disabled={busy} onClick={() => dialog.current?.close()}>취소</Button>
        {serverAgentId && <Button disabled={busy} onClick={archive}>{busy ? "보관하는 중…" : "보관하기"}</Button>}
      </div>
    </dialog>
  </>;
}
