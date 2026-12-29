"use client";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ArrowDown, Send, X } from "lucide-react";
import { SlotBotLauncher } from "./slotbot-launcher";
import type { DemoComparison } from "@/features/slotagent/mocks/demo";
import { formatWonText } from "../slotbot-presentation";
import { answerDemoQuestion } from "@/features/slotagent/mocks/demo-answer";

const QUESTIONS = ["판정 4가지가 뭐야?", "진짜로 메시지가 가?", "결과 쉽게 설명해 줘"];
const RESULT_QUESTIONS = ["이 실험의 결과를 요약해 줘", "최근 실험 결과의 최종판정을 어떤 근거로 내렸어?", "어디까지 믿을 수 있어?", "다음에 뭘 하면 돼?"];
const HOME_QUESTIONS = ["왜 따져 보고 바꾸라고 해?", "로그인해야 해?", "결과 쉽게 설명해 줘"];

/** 홈에서는 홈에 보이는 예시를 기준으로 답한다. */
/** roomy: 첫 화면처럼 버튼 이름을 펼쳐 보여도 되는 화면(홈, 결과). 스크롤하면 동그랗게 줄인다. */
export function DemoChat({ home, roomy = home, getComparison }: { home: boolean; roomy?: boolean; getComparison: () => DemoComparison | null }) {
  const [small, setSmall] = useState(false);
  const [moving, setMoving] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!roomy) { setSmall(true); return; } // 진행 버튼이 있는 비교 화면에서는 가리지 않게 작게 둔다
    const onScroll = () => setSmall(window.scrollY > 320);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [roomy]);
  useEffect(() => { // 휴대폰에서는 스크롤하는 동안 버튼을 비켜, 본문 오른쪽 끝 글자를 가리지 않는다.
    let still: number | undefined;
    const onScroll = () => { setMoving(true); window.clearTimeout(still); still = window.setTimeout(() => setMoving(false), 700); };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => { window.removeEventListener("scroll", onScroll); window.clearTimeout(still); };
  }, []);
  const close = () => { setOpen(false); setMessages(prev => prev.slice(0, 1)); setInput(""); position.current = 0; scrollRequest.current = false; opener.current?.focus(); };
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([{ role: "bot", text: "반갑습니다, SlotBot입니다.\n에이전트의 한 자리를 바꾸면 더 나아지는지 같이 확인해 보겠습니다. 궁금한 내용을 골라 보십시오." }]);
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const scrollRequest = useRef(false);
  const position = useRef(0);
  const [showScrollDown, setShowScrollDown] = useState(false);
  useEffect(() => { if (open) field.current?.focus({ preventScroll: true }); }, [open]);
  useLayoutEffect(() => {
    const el = log.current;
    if (!open || !el) return;
    const syncScroll = () => {
      const style = getComputedStyle(el);
      const top = parseFloat(style.paddingTop) || 0;
      const bottom = parseFloat(style.paddingBottom) || 0;
      el.style.setProperty("--slotbot-turn-height", `${Math.max(0, el.clientHeight - top - bottom)}px`);
      if (scrollRequest.current) {
        const latest = el.querySelector<HTMLElement>(".slotbot-current-turn");
        if (latest) {
          el.scrollTop += latest.getBoundingClientRect().top - el.getBoundingClientRect().top - top;
          scrollRequest.current = false;
        }
      }
      position.current = el.scrollTop;
      setShowScrollDown(el.scrollHeight - el.scrollTop - el.clientHeight > 24);
    };
    if (!scrollRequest.current) el.scrollTop = position.current;
    syncScroll();
    const observer = new ResizeObserver(syncScroll);
    observer.observe(el);
    for (const child of el.children) observer.observe(child);
    return () => observer.disconnect();
  }, [messages, open]);
  function scrollToBottom() {
    const el = log.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    el.scrollTo({ top: el.scrollHeight, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }
  function ask(question: string) {
    if (!question.trim()) return;
    const answer = answerDemoQuestion(question, getComparison());
    scrollRequest.current = true;
    setMessages((prev) => [...prev, { role: "user", text: question.trim() }, { role: "bot", text: answer }]); setInput("");
    // The selected suggestion disappears after the first question; keep focus in the dialog.
    field.current?.focus({ preventScroll: true });
  }
  return <><SlotBotLauncher buttonRef={opener} className={`${small ? "small" : ""} ${moving && !open ? "moving" : ""}`} open={open} controls={open ? "demo-chat" : undefined} onClick={() => open ? close() : setOpen(true)} />{open && <aside id="demo-chat" className="chat open" aria-label="SlotBot 채팅" onKeyDown={(e) => { if (e.key === "Escape") close(); }}><header><div><b>SlotBot</b><p className="small muted">예시 답변</p></div><button aria-label="SlotBot 닫기" onClick={close}><X size={20} /></button></header><div className="slotbot-log-frame"><div ref={log} className="log" role="log" aria-live="polite" tabIndex={0} onScroll={event => {
    const el = event.currentTarget;
    position.current = el.scrollTop;
    setShowScrollDown(el.scrollHeight - el.scrollTop - el.clientHeight > 24);
  }}><div className="m b">{messages[0].text}</div>{messages.slice(1).map((m, i) => i % 2 === 0 ? <article key={i} className={i + 3 === messages.length ? "slotbot-current-turn" : undefined}>
    <div className="m u">{m.text}</div>
    <div className="m b">{formatWonText(messages[i + 2].text)}</div>
  </article> : null)}{messages.length === 1 && <div className="qr" aria-label="추천 질문">{(home ? HOME_QUESTIONS : getComparison() ? RESULT_QUESTIONS : QUESTIONS).map((q) => <button key={q} onClick={() => ask(q)}>{q}</button>)}</div>}</div>{showScrollDown && <button type="button" className="slotbot-scroll-down" aria-label="맨 아래로 이동" title="맨 아래로 이동" onClick={scrollToBottom}><ArrowDown size={18} aria-hidden="true" /></button>}</div><form className="cin" onSubmit={(e) => { e.preventDefault(); ask(input); }}><label className="sr-only" htmlFor="chat-question">SlotBot에게 질문</label><input ref={field} id="chat-question" value={input} maxLength={500} onChange={(e) => setInput(e.target.value)} placeholder="궁금한 점을 물어보십시오" /><button aria-label="질문 보내기" disabled={!input.trim()}><Send size={17} /></button></form></aside>}</>;
}


