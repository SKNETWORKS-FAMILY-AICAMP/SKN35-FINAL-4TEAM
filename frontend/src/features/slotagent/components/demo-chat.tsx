"use client";
import { useEffect, useRef, useState } from "react";
import { Send, X } from "lucide-react";
import { SlotBotLauncher } from "./slotbot-launcher";
import { candidates, percent, won, type DemoComparison } from "@/features/slotagent/mocks/demo";
import { explainVerdict, quoted, rangeText, slowAnswers } from "@/features/slotagent/mocks/example-verdict";

const QUESTIONS = ["판정 4가지가 뭐야?", "진짜로 메시지가 가?", "결과 쉽게 설명해 줘"];
const RESULT_QUESTIONS = ["왜 이런 판정이야?", "어디까지 믿을 수 있어?", "다음에 뭘 하면 돼?"];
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
  const close = () => { setOpen(false); opener.current?.focus(); };
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState([{ role: "bot", text: "반갑습니다, SlotBot입니다.\n에이전트의 한 자리를 바꾸면 더 나아지는지 같이 확인해 보겠습니다. 궁금한 내용을 골라 보십시오." }]);
  const log = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => { if (open) field.current?.focus(); }, [open]);
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight; }, [messages, open]);
  function ask(question: string) {
    if (!question.trim()) return;
    const comparison = getComparison();
    const shown = comparison && explainVerdict(comparison);
    const asksSpeed = /속도|빨라|빠르|빠른|느려|느린|답변 시간/.test(question);
    const asksCost = /비용|가격|돈/.test(question) || (/얼마/.test(question) && !asksSpeed);
    let answer = "SlotBot은 예시 답변으로 이용 방법과 비교 결과를 설명합니다. ‘판정’, ‘비용’, ‘안전’, ‘결과 설명’에 대해 물어봐 주십시오.";
    if (/판정|채택|보류|기각|결론/.test(question)) answer = "채택: 더 나은 성능을 확인했습니다.\n조건부 채택: 성능이 크게 나빠지지 않고, 미리 정한 비용·속도 기준이 좋아졌습니다.\n판단 보류: 아직 차이를 확신하기 어렵습니다.\n기각: 금지 행동이나 성능 저하 등 교체하기 어려운 이유가 있습니다.";
    if (/안전|진짜|보내|연결/.test(question)) answer = "현재는 모의 데이터로 화면을 체험합니다. 외부 API를 호출하거나 메시지를 보내지 않으며, 에이전트 설정도 바뀌지 않습니다.";
    if (/도구|8개|적은/.test(question)) answer = "필요한 도구만 남기면 고를 도구와 도구 설명이 줄어듭니다. 예시에서는 비용이 줄고 15번 더 맞혔지만, 실제 효과는 에이전트에 맞는 문제로 다시 확인해야 합니다.";
    const cost = comparison && shown ? `하루 ${comparison.dailyCalls.toLocaleString("ko-KR")}회 기준, 지금 구성은 한 달 ${won(candidates.B.perRun * comparison.dailyCalls * 30)}, ${quoted(shown.after.name, "은", "는")} ${won(shown.after.perRun * comparison.dailyCalls * 30)}입니다. 예시 기록에 따른 추정이며 실제 과금은 없습니다.` : "모의 비교는 실제 비용이 0원입니다. 결과의 월 예상 비용은 예시 응답 단가와 하루 사용량을 곱해 계산합니다.";
    const speed = shown ? `예시에서 보통 걸리는 답변 시간(중앙값)은 ${candidates.B.seconds} → ${shown.after.seconds}초입니다. ${slowAnswers(shown.best)}.` : "비교를 끝내면 답변 시간의 중앙값과 느린 답변(p90)을 함께 설명해 드리겠습니다.";
    if (asksCost || asksSpeed) answer = [asksSpeed && speed, asksCost && cost].filter(Boolean).join("\n");
    if (/결과|설명|요약/.test(question)) answer = shown ? `예시에서 지금 구성의 정답률은 ${percent("B")}, ${quoted(shown.after.name, "은", "는")} ${percent(shown.best)}입니다.\n고른 기준은 ‘${shown.criterion}’, 결론은 ${quoted(shown.verdict, "입니다", "입니다")}. ${shown.reason}\n조심할 점: ${shown.caution.title}. 실제 서비스 성능을 보장하는 결과는 아닙니다.` : "비교를 끝내거나 홈 아래 ‘예시로 비교해 보기’로 비교를 끝내면 결과를 설명해 드리겠습니다.";
    if (/흔들|범위|확실/.test(question)) answer = `${shown ? `‘${shown.after.name}’의 정답률 차이는 ${rangeText(shown.range)} 사이에서 흔들립니다.\n` : ""}흔들리는 범위는 시험 문제에 따라 성능 차이가 어느 정도 달라질 수 있는지 보여줍니다. 범위가 0을 걸치면 확실히 좋아졌다고 단정하기 어렵습니다. 더 다양한 새 문제로 확인할 수 있습니다.`;
    if (/믿|신뢰|어디까지|정확해/.test(question)) answer = "이 결과는 연습용 GitHub 데이터에서 GPT-4.1 mini 하나로 46문제를 2번씩 푼 기존 기록입니다. 채점 검증을 마치기 전이고, 범위는 예시 기록에 있던 값입니다. 방향을 가늠하는 데는 쓸 수 있지만, 실제 서비스 성능을 보장하지는 않습니다.";
    if (/다음|뭘 해|무엇을 해|이제/.test(question)) answer = "우리 팀 에이전트로 확인하려면 ‘내 에이전트 등록하기’를 눌러 등록한 뒤 같은 방식으로 시험해 보십시오. 결과 화면 아래 버튼으로 예시 PDF를 저장할 수도 있습니다.";
    if (/p90|정답률이 뭐|새로 틀린|새로 틀림/.test(question)) answer = "정답률은 전체 풀이 중 맞힌 비율입니다. p90은 10번 중 9번이 이 시간 안에 답했다는 뜻입니다. ‘새로 틀림’은 지금 도구가 2번 모두 맞힌 문제 가운데 새 도구가 한 번이라도 틀린 문제입니다.";
    if (/로그인|가입/.test(question)) answer = "예시 결과는 로그인 없이 바로 볼 수 있습니다. 직접 비교해 보거나 에이전트를 등록하려면 로그인이 필요할 수 있습니다. 로그인하면 등록한 에이전트와 비교를 내 계정에 보관합니다.";
    if (/왜.*(조건부|보류|판정|따져|지켜|결론)/.test(question)) answer = shown ? `이번 결론은 ${quoted(shown.verdict, "입니다", "입니다")}. 고른 기준은 ${quoted(shown.criterion, "입니다", "입니다")}.\n${quoted(shown.after.name, "은", "는")} ${shown.reason}${shown.need ? ` ${shown.need}` : ""}${shown.best === "C" && comparison?.candidates.includes("A") ? "\n‘직접 만든 도구’는 5%p 넘게 나빠질 수도 있어 판단을 보류했습니다." : ""}` : "비교를 끝내면 판정의 이유를 설명해 드리겠습니다. 홈 아래 ‘예시로 비교해 보기’로 예시를 볼 수도 있습니다.";
    setMessages((prev) => [...prev, { role: "user", text: question.trim() }, { role: "bot", text: answer }]); setInput("");
    // The selected suggestion disappears after the first question; keep focus in the dialog.
    field.current?.focus();
  }
  return <><SlotBotLauncher buttonRef={opener} className={`${small ? "small" : ""} ${moving && !open ? "moving" : ""}`} open={open} controls={open ? "demo-chat" : undefined} onClick={() => setOpen(!open)} />{open && <aside id="demo-chat" className="chat open" aria-label="SlotBot 채팅" onKeyDown={(e) => { if (e.key === "Escape") close(); }}><header><div><b>SlotBot</b><p className="small muted">예시 답변</p></div><button aria-label="SlotBot 닫기" onClick={close}><X size={20} /></button></header><div ref={log} className="log" role="log" aria-live="polite">{messages.map((m, i) => <div key={i} className={`m ${m.role === "user" ? "u" : "b"}`}>{m.text}</div>)}{messages.length === 1 && <div className="qr" aria-label="추천 질문">{(home ? HOME_QUESTIONS : getComparison() ? RESULT_QUESTIONS : QUESTIONS).map((q) => <button key={q} onClick={() => ask(q)}>{q}</button>)}</div>}</div><form className="cin" onSubmit={(e) => { e.preventDefault(); ask(input); }}><label className="sr-only" htmlFor="chat-question">SlotBot에게 질문</label><input ref={field} id="chat-question" value={input} maxLength={500} onChange={(e) => setInput(e.target.value)} placeholder="궁금한 점을 물어보십시오" /><button aria-label="질문 보내기" disabled={!input.trim()}><Send size={17} /></button></form></aside>}</>;
}


