"use client";

import { useId, type Ref } from "react";

export function SlotBotLauncher({ open, controls, onClick, className = "", buttonRef }: {
  open: boolean; controls?: string; onClick: () => void; className?: string; buttonRef?: Ref<HTMLButtonElement>;
}) {
  const hintId = useId();
  return <button type="button" ref={buttonRef} className={`chatfab slotbot-launcher ${className}`}
    aria-label="SlotBot에게 묻기" aria-expanded={open} aria-controls={controls} aria-describedby={open ? undefined : hintId} onClick={onClick}>
    <svg className="slotbot-face" width="48" height="48" viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 16V9" stroke="#fff" strokeWidth="3.5" strokeLinecap="round"/><circle cx="32" cy="7.5" r="3.5" fill="#fff"/>
      <rect x="4" y="26" width="8" height="19" rx="4" fill="#bfdbfe"/><rect x="52" y="26" width="8" height="19" rx="4" fill="#bfdbfe"/>
      <rect x="10" y="15" width="44" height="40" rx="13" fill="#fff"/>
      <rect className="slotbot-eye" x="19" y="27" width="8" height="11" rx="4" fill="#315fdf"/>
      <rect className="slotbot-eye" x="37" y="27" width="8" height="11" rx="4" fill="#315fdf"/>
      <path d="M27 43Q32 48 37 43" fill="none" stroke="#315fdf" strokeWidth="2.8" strokeLinecap="round"/>
    </svg>
    {!open && <span id={hintId} className="slotbot-tooltip" role="tooltip">반갑습니다, SlotBot입니다.<br/>궁금한 점을 물어보십시오.</span>}
  </button>;
}
