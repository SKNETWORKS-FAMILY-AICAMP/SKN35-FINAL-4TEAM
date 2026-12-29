"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowDown, BarChart3, Bot, ChartLine, ChevronRight, Ellipsis, History, ListChecks, LoaderCircle, Pencil, Plus, Send, Trash2, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ReportDownload } from "./report-download";
import { ApiError, askSlotBot, deleteSlotBotConversation, renameSlotBotConversation, getSlotBotHistory, getSlotBotSummary, listSlotBotConversations, type SlotBotAnswer, type SlotBotConversation, type SlotBotHistoryMessage, type SlotBotSummary } from "../api";
import { PilotChat } from "./pilot-chat";
import { ImproveDrafts } from "./improve-drafts";
import { displayWon, formatWonText } from "../slotbot-presentation";
import { clearSlotBotDraft, saveSlotBotDraft, validateSlotBotDraft } from "../slotbot-draft";

type Turn = { question: string; answer: SlotBotAnswer; restored?: boolean };
// Keep the full localized timestamp available while showing a compact one-line label.
function conversationDate(value: string) {
  const date = new Date(value);
  const full = date.toLocaleString("ko-KR", { year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit" });
  const pad = (n: number) => String(n).padStart(2, "0");
  const compact = `${date.getMonth() + 1}/${date.getDate()} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  return { full, compact };
}
const GENERAL_QUESTIONS = ["에이전트는 어떻게 등록하나요?", "최근 비교 결과를 보여주세요.", "평가 결과는 어떻게 해석하나요?"];
const GENERAL_QUESTION_ICONS = [Bot, BarChart3, ChartLine];
const RESULT_QUESTION_ICONS = [BarChart3, ListChecks, BarChart3, TrendingUp];
const RESULT_QUESTIONS = ["이 실험의 결과를 설명해 줘", "후보별 성공률을 비교해 줘", "이 실험의 문제점을 분석해 줘", "다음 실험은 어떻게 설계하면 좋을까?"];

// React escapes all text. Render only supported inline markers, never raw HTML or untrusted links.
// Normalize legacy assistant branding at presentation time, not in stored history or code spans.
const displaySlotBotName = (text: string) => text.replace(/\b(?:ChatBot|Chatbot)\b/g, "SlotBot");
const displayAnswerText = (text: string) => formatWonText(displaySlotBotName(text));
// Format display values only. Keep the original API and history data intact.
function displayDecimal(value: string, digits: number): string {
  const numeric = Number(value);
  return value.trim() && Number.isFinite(numeric) ? numeric.toFixed(digits) : value;
}
function InlineAnswer({ text }: { text: string }) {
  return <>{text.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4
      ? <strong key={i}>{displayAnswerText(part.slice(2, -2))}</strong>
      : part.startsWith("`") && part.endsWith("`") && part.length > 2
        ? <code key={i}>{part.slice(1, -1)}</code>
        : displayAnswerText(part)
  )}</>;
}

type AnswerTableData = { headers: string[]; rows: string[][]; note?: string };

function AnswerTable({ table }: { table: AnswerTableData }) {
  const label = table.headers[0] === "판정" ? "판정 개념 비교"
    : table.headers[0] === "항목" && table.headers.some(header => header.includes("무료")) ? "회원 정책 비교" : "답변 표";
  return <div className="slotbot-policy-scroll">
    <table className={`slotbot-policy-table border-collapse text-left text-xs${label === "회원 정책 비교" ? "" : " slotbot-answer-table"}`} aria-label={label}>
      <thead><tr>{table.headers.map((header, i) => <th key={i} scope="col" className="border p-1.5 align-top"><InlineAnswer text={header} /></th>)}</tr></thead>
      <tbody>{table.rows.map((cells, i) => <tr key={i}>{cells.map((cell, j) =>
        j === 0 ? <th key={j} scope="row" className="border p-1.5 align-top font-medium"><InlineAnswer text={cell} /></th>
          : <td key={j} className="border p-1.5 align-top"><InlineAnswer text={cell} /></td>
      )}</tr>)}</tbody>
    </table>
    {table.note && <p className="mt-2 text-xs"><InlineAnswer text={table.note} /></p>}
  </div>;
}

function tableCells(line: string): string[] | null {
  const trimmed = line.trim();
  if (!trimmed.startsWith("|") || !trimmed.endsWith("|")) return null;
  const cells = trimmed.slice(1, -1).split(/(?<!\\)\|/).map(cell => cell.trim().replace(/\\\|/g, "|"));
  return cells.length >= 2 ? cells : null;
}

function ReadableAnswer({ text }: { text: string }) {
  // Structured tables are preferred, but previously saved Markdown answers and
  // other valid guide tables must remain readable without changing stored data.
  const lines = text.split(/\r?\n/);
  const blocks: (string | AnswerTableData)[] = [];
  let pending: string[] = [];
  let fenced = false;
  const flush = () => {
    if (pending.length) blocks.push(pending.join("\n"));
    pending = [];
  };
  for (let i = 0; i < lines.length; i++) {
    if (/^\s*```/.test(lines[i])) fenced = !fenced;
    const headers = !fenced ? tableCells(lines[i]) : null;
    const separator = headers && i + 1 < lines.length ? tableCells(lines[i + 1]) : null;
    if (headers && separator?.length === headers.length && separator.every(cell => /^:?-{3,}:?$/.test(cell))) {
      const rows: string[][] = [];
      let next = i + 2;
      for (; next < lines.length; next++) {
        const row = tableCells(lines[next]);
        if (!row || row.length !== headers.length) break;
        rows.push(row);
      }
      if (rows.length) {
        flush();
        blocks.push({ headers, rows });
        i = next - 1;
        continue;
      }
    }
    pending.push(lines[i]);
  }
  flush();
  return <>{blocks.map((block, index) => typeof block === "string"
    ? <p key={index} className="slotbot-readable-text"><InlineAnswer text={block.replace(/\n[ \t]*(?=\d+[.)][ \t]+)/g, "\n\n").replace(/\n{3,}/g, "\n\n")} /></p>
    : <AnswerTable key={index} table={block} />)}</>;
}

function ResultLine({ text, omitVerdict }: { text: string; omitVerdict?: string | null }) {
  const parts = text.split(" · ");
  if (parts.length < 2) return <InlineAnswer text={text} />;
  const difference = text.match(/성공률 차이 ([+-]?\d+(?:\.\d+)?)%p/);
  const differenceValue = difference ? Number(difference[1]) : null;
  const explanation = differenceValue === null ? null : differenceValue === 0
    ? "이번 실험에서 관측된 성공률은 같습니다."
    : differenceValue > 0 ? "이번 실험에서는 후보의 성공률이 더 높았습니다."
      : "이번 실험에서는 기준 에이전트의 성공률이 더 높았습니다.";
  return <><strong className="slotbot-result-label">{parts[0]}</strong>
    {parts.slice(1).filter(part => part !== omitVerdict).map((part, i) => <span className="slotbot-result-detail" key={i}><InlineAnswer text={part} /></span>)}
    {explanation && <span className="slotbot-result-detail">{explanation}</span>}
  </>;
}

function restoreTurns(messages: SlotBotHistoryMessage[], threadId: string): Turn[] {
  const turns: Turn[] = [];
  let question = "";
  for (const row of messages) {
    if (row.role === "user") { question = row.content ?? ""; continue; }
    if (row.role !== "assistant") continue;
    // Never reconstruct server-redacted content or replay previous approval controls.
    let answer: SlotBotAnswer = { thread_id: threadId, message: row.content ?? "", sections: [], next_action: null };
    if (!row.redacted && row.content) {
      try {
        const parsed = JSON.parse(row.content);
        if (parsed && typeof parsed.message === "string" && Array.isArray(parsed.sections)) {
          answer = { ...parsed, thread_id: threadId };
        } else {
          answer.message = "저장된 답변을 표시할 수 없습니다.";
        }
      } catch { /* Older plain-text replies can still be shown. */ }
    }
    turns.push({ question, answer, restored: true });
    question = "";
  }
  return turns;
}

function OpeningSummary({ experimentId }: { experimentId: number }) {
  const [summary, setSummary] = useState<SlotBotSummary | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    setSummary(null);
    setError("");
    void getSlotBotSummary(experimentId).then((data) => {
      if (current) setSummary(data);
    }).catch((err: unknown) => {
      if (current) setError(err instanceof ApiError && err.code === "subscription_required"
        ? err.message : "결과 요약을 불러오지 못했습니다.");
    });
    return () => { current = false; };
  }, [experimentId, attempt]);
  return <article className="m b global-slotbot-answer" aria-label="실험 결과 자동 요약">
    <h3>실험 결과 자동 요약</h3>
    {error ? <><p role="alert">{error}</p><Button type="button" variant="outline" onClick={() => setAttempt(n => n + 1)}>요약 다시 불러오기</Button></>
      : !summary ? <p role="status">결과를 확인하고 있습니다…</p>
      : <><p>{displayAnswerText(summary.message)}</p>
        {summary.status === "ready" && <>
          <ul className="slotbot-result-list">{summary.lines.slice(0, 4).map((line, i) => <li key={i}><InlineAnswer text={line} /></li>)}</ul>
          {(summary.lines.length > 4 || summary.notes.length > 0) && <details><summary>나머지 비교 수치 및 해석 유의사항</summary>
            <ul>{summary.lines.slice(4).map((line, i) => <li key={i}><InlineAnswer text={line} /></li>)}</ul>
            {summary.notes.map((note, i) => <p key={i}><InlineAnswer text={note} /></p>)}
          </details>}
          <p>비교 결과에 대해 이어서 질문할 수 있습니다.</p>
        </>}
      </>}
  </article>;
}

export function ChatPanel({ experimentId, children, storageOwner, floating = false, active = true, authorize }: { experimentId?: number; children?: ReactNode; storageOwner?: string; floating?: boolean; active?: boolean; authorize?: () => Promise<boolean> }) {
  const id = useId();
  const storageKey = `slotbot.thread.${storageOwner ?? "legacy"}.${experimentId ?? "general"}`;
  const [threadId, setThreadId] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [historyError, setHistoryError] = useState("");
  const [draftError, setDraftError] = useState("");
  const [historyAttempt, setHistoryAttempt] = useState(0);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [listScope, setListScope] = useState(storageKey);
  const [conversations, setConversations] = useState<SlotBotConversation[]>([]);
  const [listBefore, setListBefore] = useState<number | null>(null);
  const [listBusy, setListBusy] = useState(false);
  const [manageId, setManageId] = useState<string | null>(null);
  const [manageMode, setManageMode] = useState<"menu" | "rename" | "delete">("menu");
  const [manageTitle, setManageTitle] = useState("");
  const [manageBusy, setManageBusy] = useState(false);
  const [manageError, setManageError] = useState("");
  const manageInFlight = useRef(false);
  const manageTrigger = useRef<HTMLButtonElement>(null);
  const manageMenu = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!historyOpen || !manageId || manageMode !== "menu") return;
    const trigger = manageTrigger.current;
    const menu = manageMenu.current;
    if (!trigger || !menu) return;
    // Top-layer popover avoids clipping at the scrollable list edges.
    menu.showPopover();
    const anchor = trigger.getBoundingClientRect();
    const list = trigger.closest(".slotbot-history-list");
    const bounds = list?.getBoundingClientRect();
    const width = menu.offsetWidth;
    const height = menu.offsetHeight;
    const bottom = Math.min(bounds?.bottom ?? window.innerHeight, window.innerHeight) - 4;
    const top = Math.max(bounds?.top ?? 0, 4);
    const below = anchor.bottom + 4;
    const preferredTop = below + height <= bottom ? below : anchor.top - height - 4;
    menu.style.left = Math.max(4, Math.min(anchor.right - width, window.innerWidth - width - 4)) + "px";
    menu.style.top = Math.max(top, Math.min(preferredTop, bottom - height)) + "px";
    const close = () => setManageId(null);
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !menu.contains(event.target) && !trigger.contains(event.target)) close();
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(); trigger.focus({ preventScroll: true }); }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape, true);
    // Ignore a queued scroll event from bringing the clicked row into view.
    const openedScrollTop = list?.scrollTop;
    const onScroll = () => { if (list?.scrollTop !== openedScrollTop) close(); };
    list?.addEventListener("scroll", onScroll);
    window.addEventListener("resize", close);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape, true);
      list?.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", close);
      if (menu.isConnected && menu.matches(":popover-open")) menu.hidePopover();
    };
  }, [historyOpen, manageId, manageMode]);

  const [listError, setListError] = useState("");
  const [listAttempt, setListAttempt] = useState(0);
  const [resumed, setResumed] = useState(false);
  const [historyRows, setHistoryRows] = useState<SlotBotHistoryMessage[]>([]);
  const [hasOlder, setHasOlder] = useState(false);
  const [olderBusy, setOlderBusy] = useState(false);
  const [olderError, setOlderError] = useState("");
  const prependScroll = useRef<{ height: number; top: number } | null>(null);
  const listGeneration = useRef(0);
  const log = useRef<HTMLDivElement>(null);
  const scrollRequest = useRef<"question" | "bottom" | null>("bottom");
  const [showScrollDown, setShowScrollDown] = useState(false);

  function updateScrollDown() {
    const el = log.current;
    if (el && el.clientHeight > 0) setShowScrollDown(el.scrollHeight - el.scrollTop - el.clientHeight > 24);
  }

  function scrollToBottom() {
    const el = log.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    el.scrollTo({ top: el.scrollHeight, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }
  const input = useRef<HTMLInputElement>(null);
  const restoreFocus = useRef(false);
  useEffect(() => {
    if (!busy && ready && restoreFocus.current) {
      restoreFocus.current = false;
      if (document.activeElement === document.body) input.current?.focus({ preventScroll: true });
    }
  }, [busy, ready]);
  const [error, setError] = useState("");
  const retry = useRef<{ scope: string; id: string } | null>(null);
  const inFlight = useRef(false);
  const generation = useRef(0);

  useEffect(() => {
    const current = ++generation.current;
    let saved: string | null = null;
    setReady(false);
    setTurns([]);
    setHistoryRows([]);
    setHasOlder(false);
    setOlderBusy(false);
    setOlderError("");
    prependScroll.current = null;
    scrollRequest.current = "bottom";
    setPending(null);
    setError("");
    setHistoryError("");
    setDraftError("");
    setText("");
    setBusy(false);
    inFlight.current = false;
    restoreFocus.current = false;
    retry.current = null;
    let restoredSelection = false;
    try {
      saved = sessionStorage.getItem(storageKey);
      restoredSelection = sessionStorage.getItem(`${storageKey}.resumed`) === saved && saved !== null;
    } catch { /* Storage may be disabled. */ }
    setResumed(restoredSelection);
    setThreadId(saved);
    if (!saved) setReady(true);
    else {
      const storedThread = saved;
      void getSlotBotHistory(storedThread).then((history) => {
        if (current !== generation.current) return;
        setHistoryRows(history.messages);
        setHasOlder(history.messages.length === 200);
        setTurns(restoreTurns(history.messages, storedThread));
        setReady(true);
      }).catch(() => {
        if (current !== generation.current) return;
        setHistoryError("이전 대화를 불러오지 못했습니다. 다시 시도하거나 새 대화를 시작해 주십시오.");
      });
    }
    return () => { ++generation.current; };
  }, [storageKey, historyAttempt]);
  useLayoutEffect(() => {
    const el = log.current;
    if (!el || !floating || !active || historyOpen) return;
    const syncScroll = () => {
      if (!el.clientHeight) return;
      const style = getComputedStyle(el);
      const paddingTop = parseFloat(style.paddingTop) || 0;
      const paddingBottom = parseFloat(style.paddingBottom) || 0;
      // Reserve enough room for the new turn to start at the top even while
      // waiting for an answer. The space is released when another turn starts.
      el.style.setProperty("--slotbot-turn-height", `${Math.max(0, el.clientHeight - paddingTop - paddingBottom)}px`);
      const previous = prependScroll.current;
      if (previous) {
        el.scrollTop = previous.top + el.scrollHeight - previous.height;
        prependScroll.current = null;
      } else if (scrollRequest.current === "question") {
        const latest = el.querySelector<HTMLElement>(".slotbot-current-turn");
        if (latest) {
          el.scrollTop += latest.getBoundingClientRect().top - el.getBoundingClientRect().top - paddingTop;
          scrollRequest.current = null;
        }
      } else if (scrollRequest.current === "bottom" && ready) {
        el.scrollTop = el.scrollHeight;
        scrollRequest.current = null;
      }
      // A completed answer (or an expanded detail) must never move a reader.
      setShowScrollDown(el.scrollHeight - el.scrollTop - el.clientHeight > 24);
    };
    syncScroll();
    const observer = new ResizeObserver(syncScroll);
    observer.observe(el);
    for (const child of el.children) observer.observe(child);
    return () => observer.disconnect();
  }, [turns, busy, error, pending, ready, historyError, active, historyOpen, floating, hasOlder, olderError]);

  useEffect(() => {
    // Keep the last page only within this account/context, never across identities.
    setHistoryOpen(false);
    setListScope(storageKey);
    setConversations([]);
    setListBefore(null);
    setListError("");
    setListBusy(false);
  }, [storageKey]);

  useEffect(() => {
    setManageId(null);
    setManageError("");
    if (!historyOpen || listScope !== storageKey) return;
    const current = ++listGeneration.current;
    setListBusy(true);
    setListError("");
    void listSlotBotConversations().then((page) => {
      if (current !== listGeneration.current) return;
      setConversations(page.conversations);
      setListBefore(page.next_before);
    }).catch(() => {
      if (current === listGeneration.current) setListError("대화 목록을 불러오지 못했습니다.");
    }).finally(() => {
      if (current === listGeneration.current) setListBusy(false);
    });
    return () => { ++listGeneration.current; };
  }, [historyOpen, listAttempt, storageKey, listScope]);

  async function moreConversations() {
    if (listBusy || !listBefore) return;
    const current = listGeneration.current;
    setListBusy(true);
    setListError("");
    try {
      const page = await listSlotBotConversations(listBefore);
      if (current !== listGeneration.current) return;
      setConversations(previous => [...previous, ...page.conversations.filter(
        item => !previous.some(old => old.conversation_id === item.conversation_id))]);
      setListBefore(page.next_before);
    } catch {
      if (current === listGeneration.current) setListError("이전 대화 목록을 불러오지 못했습니다.");
    } finally {
      if (current === listGeneration.current) setListBusy(false);
    }
  }

  async function saveConversation(item: SlotBotConversation, remove: boolean) {
    if (manageInFlight.current || (!remove && !manageTitle.trim())) return;
    manageInFlight.current = true;
    setManageBusy(true);
    setManageError("");
    const current = listGeneration.current;
    try {
      if (remove) {
        await deleteSlotBotConversation(item.conversation_id);
        if (current !== listGeneration.current) return;
        setConversations(previous => previous.filter(row => row.conversation_id !== item.conversation_id));
        if (item.conversation_id === threadId) newConversation();
      } else {
        const renamed = await renameSlotBotConversation(item.conversation_id, manageTitle.trim());
        if (current !== listGeneration.current) return;
        setConversations(previous => previous.map(row => row.conversation_id === item.conversation_id ? { ...row, title: renamed.title } : row));
      }
      setManageId(null);
    } catch {
      if (current === listGeneration.current) setManageError(remove ? "대화를 삭제하지 못했습니다. 다시 시도해 주십시오." : "제목을 변경하지 못했습니다. 다시 시도해 주십시오.");
    } finally {
      manageInFlight.current = false;
      setManageBusy(false);
    }
  }

  function selectConversation(item: SlotBotConversation) {
    if (inFlight.current) return;
    setHistoryOpen(false);
    if (item.conversation_id === threadId && ready) return;
    scrollRequest.current = "bottom";
    ++generation.current;
    try {
      sessionStorage.setItem(storageKey, item.conversation_id);
      sessionStorage.setItem(`${storageKey}.resumed`, item.conversation_id);
    } catch { /* Restore directly even when browser storage is unavailable. */ }
    setResumed(true);
    setThreadId(item.conversation_id);
    setTurns([]);
    setHistoryRows([]);
    setHasOlder(false);
    setOlderBusy(false);
    setOlderError("");
    setReady(false);
    setText("");
    setPending(null);
    setError("");
    setDraftError("");
    setHistoryError("");
    retry.current = null;
    const current = generation.current;
    void getSlotBotHistory(item.conversation_id).then(history => {
      if (current !== generation.current) return;
      setHistoryRows(history.messages);
      setHasOlder(history.messages.length === 200);
      setTurns(restoreTurns(history.messages, item.conversation_id));
      setReady(true);
    }).catch(() => {
      if (current === generation.current) setHistoryError("이전 대화를 불러오지 못했습니다. 다시 시도하거나 새 대화를 시작해 주십시오.");
    });
  }

  async function loadOlder() {
    if (!threadId || olderBusy || !historyRows.length || inFlight.current) return;
    const current = generation.current;
    setOlderBusy(true);
    setOlderError("");
    try {
      const page = await getSlotBotHistory(threadId, historyRows[0].chat_message_id);
      if (current !== generation.current) return;
      const merged = [...page.messages, ...historyRows];
      setHistoryRows(merged);
      setHasOlder(page.messages.length === 200);
      if (log.current) prependScroll.current = { height: log.current.scrollHeight, top: log.current.scrollTop };
      setTurns(previous => [...restoreTurns(merged, threadId), ...previous.filter(turn => !turn.restored)]);
    } catch {
      if (current === generation.current) setOlderError("이전 메시지를 불러오지 못했습니다. 다시 시도해 주십시오.");
    } finally {
      if (current === generation.current) setOlderBusy(false);
    }
  }

  function newConversation() {
    if (inFlight.current) return;
    scrollRequest.current = "bottom";
    ++generation.current;
    try {
      sessionStorage.removeItem(storageKey);
      sessionStorage.removeItem(`${storageKey}.resumed`);
    } catch { /* Continue in memory. */ }
    setHistoryOpen(false);
    setResumed(false);
    setHistoryRows([]);
    setHasOlder(false);
    setOlderBusy(false);
    setOlderError("");
    if (storageOwner && experimentId === undefined) clearSlotBotDraft(storageOwner);
    retry.current = null;
    setThreadId(null);
    setTurns([]);
    setPending(null);
    setError("");
    setHistoryError("");
    setDraftError("");
    setText("");
    setReady(true);
  }

  async function openDraft(value: unknown) {
    const current = generation.current;
    setDraftError("");
    try {
      if (!storageOwner || !authorize || !await authorize() || current !== generation.current) return;
      if (!saveSlotBotDraft(storageOwner, value)) throw new Error("초안 조건을 전달하지 못했습니다. 브라우저 저장소 설정을 확인해 주십시오.");
      window.location.assign("/live?slotbot-draft=1");
    } catch (err) {
      if (current === generation.current) setDraftError((err as Error).message);
    }
  }

  async function sendQuestion(raw: string) {
    const question = raw.trim();
    if (!question || inFlight.current || !ready || historyOpen || olderBusy) return;
    const current = generation.current;
    // A reopened thread owns its previous experiment context; the surrounding
    // page must not silently replace it with a different experiment.
    const effectiveExperiment = resumed ? undefined : experimentId;
    const scope = JSON.stringify([threadId, effectiveExperiment, question]);
    if (retry.current?.scope !== scope) retry.current = { scope, id: crypto.randomUUID().replaceAll("-", "") };
    const requestId = retry.current.id;
    inFlight.current = true;
    // Retries stay at the reader's current position instead of jumping again.
    if (!pending) scrollRequest.current = "question";
    setPending(question);
    setText("");
    setBusy(true);
    setError("");
    try {
      if (authorize && !await authorize()) throw new Error("로그인 상태가 변경되었습니다. 다시 로그인해 주십시오.");
      if (current !== generation.current) return;
      const answer = await askSlotBot(question, threadId, effectiveExperiment, requestId);
      if (current !== generation.current) return;
      retry.current = null;
      setThreadId(answer.thread_id);
      try { sessionStorage.setItem(storageKey, answer.thread_id); } catch { /* Continue in memory. */ }
      setTurns((previous) => [...previous, { question, answer }]);
      setPending(null);
    } catch (error) {
      if (current === generation.current) {
        if (error instanceof ApiError && error.code === "secret_detected") {
          retry.current = null;
          setPending(null);
          setError("API 키나 비밀키로 보이는 값이 있어 질문이 차단되었습니다. 키 없이 다시 질문해 주십시오.");
        } else {
          setError(`${(error as Error).message} 같은 요청으로 다시 시도해 주십시오. 계속 실패하면 담당자에게 문의해 주십시오.`);
        }
      }
    } finally {
      if (current === generation.current) {
        inFlight.current = false;
        restoreFocus.current = true;
        setBusy(false);
      }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sendQuestion(text);
  }

  const showSuggestions = floating && ready && !threadId && !turns.length && !pending;

  return <section className={floating ? "global-slotbot-panel" : "card mt-4"} aria-labelledby={`${id}-title`}>
    <h2 className={floating ? "sr-only" : undefined} id={`${id}-title`}>SlotBot</h2>
    <div className="global-slotbot-toolbar">
      <Button type="button" variant="outline" size="sm" aria-expanded={historyOpen} disabled={busy || olderBusy || manageBusy}
        onClick={() => {
          if (!historyOpen) { setListBusy(true); setListError(""); }
          setHistoryOpen(!historyOpen);
        }}><History size={14} aria-hidden="true" />대화 기록</Button>
      <Button type="button" variant="outline" size="sm" disabled={busy || manageBusy || (!historyOpen && !threadId && !pending && !turns.length)} onClick={newConversation}><Plus size={14} aria-hidden="true" />새 대화</Button>
    </div>
    {historyOpen && listScope === storageKey && <div className="slotbot-history-list" aria-label="이전 대화 목록">
      {listBusy && conversations.length === 0 && <div className="slotbot-history-skeleton" aria-hidden="true">
        {[72, 92, 65, 84, 53, 78, 61].map((width, index) => <div className="slotbot-history-skeleton-row" key={index}>
          <span className="slotbot-history-skeleton-name"><i style={{ width: `${width}%` }} /></span>
          <i className="slotbot-history-skeleton-date" />
          <span className="slotbot-history-skeleton-more"><i /><i /><i /></span>
        </div>)}
      </div>}
      {listError && <div className="slotbot-history-state slotbot-history-error">
        <span className="slotbot-history-state-icon"><History size={20} aria-hidden="true" /></span>
        <p role="alert">{listError}</p>
        <Button type="button" variant="outline" onClick={() => { setListBusy(true); setListError(""); setListAttempt(n => n + 1); }}>다시 시도</Button>
      </div>}
      {!listBusy && !listError && conversations.length === 0 && <div className="slotbot-history-state">
        <span className="slotbot-history-state-icon"><History size={20} aria-hidden="true" /></span>
        <p>저장된 대화가 없습니다.</p>
        <small>새 대화를 시작하면 여기에 표시됩니다.</small>
      </div>}
      {conversations.map(item => {
        const date = conversationDate(item.last_message_at);
        return <div className={"slotbot-history-row" + (item.conversation_id === threadId ? " is-current" : "")} key={item.conversation_id}>
        <div className="slotbot-history-row-main">
          <button type="button" className="slotbot-history-item" disabled={manageBusy}
            aria-current={item.conversation_id === threadId ? "true" : undefined}
            onClick={() => selectConversation(item)}>
            <strong className="slotbot-history-name" title={item.title}>{item.title}</strong><time className="slotbot-history-date" dateTime={item.last_message_at} title={date.full} aria-label={date.full}>{date.compact}</time>
          </button>
          <button type="button" className="slotbot-history-more" aria-label={`${item.title} 대화 관리`} disabled={manageBusy || listBusy}
            aria-expanded={manageId === item.conversation_id}
            onClick={event => {
              manageTrigger.current = event.currentTarget;
              setManageId(manageId === item.conversation_id ? null : item.conversation_id);
              setManageMode("menu"); setManageError("");
            }}><Ellipsis size={19} aria-hidden="true" /></button>
        </div>
        {manageId === item.conversation_id && manageMode === "menu" && <div ref={manageMenu} popover="manual" className="slotbot-history-menu" aria-label="대화 관리">
          <button type="button" onClick={() => { setManageTitle(item.title); setManageMode("rename"); }}><Pencil size={15} aria-hidden="true" />제목 변경</button>
          <button type="button" className="slotbot-history-danger" onClick={() => setManageMode("delete")}><Trash2 size={15} aria-hidden="true" />대화 삭제</button>
        </div>}
        {manageId === item.conversation_id && manageMode !== "menu" && <div className={"slotbot-history-actions" + (manageMode === "delete" ? " slotbot-history-delete-actions" : "")}>
          {manageMode === "rename" && <>
            <input className="slotbot-history-title" aria-label="대화 제목" autoFocus value={manageTitle} maxLength={70}
              disabled={manageBusy} onChange={event => setManageTitle(event.target.value)}
              onKeyDown={event => { if (event.key === "Enter" && !event.nativeEvent.isComposing) { event.preventDefault(); void saveConversation(item, false); } }} />
            <Button type="button" className="slotbot-history-action-primary" disabled={manageBusy || !manageTitle.trim()} onClick={() => void saveConversation(item, false)}>저장</Button>
          </>}
          {manageMode === "delete" && <>
            <p className="slotbot-history-delete-message">이 대화를 삭제하시겠습니까?<span>삭제한 대화는 다시 열 수 없습니다.</span></p>
            <Button type="button" className="slotbot-history-action-primary" disabled={manageBusy} onClick={() => void saveConversation(item, true)}>삭제</Button>
          </>}
          <Button type="button" variant="outline" disabled={manageBusy} onClick={() => { setManageId(null); setManageError(""); manageTrigger.current?.focus({ preventScroll: true }); }}>취소</Button>
          {manageError && <p role="alert">{manageError}</p>}
        </div>}
      </div>; })}
      {listBusy && <p role="status" className="slotbot-history-loading"><LoaderCircle size={13} aria-hidden="true" />{conversations.length ? "대화 목록을 업데이트하는 중…" : "대화 목록을 불러오는 중…"}</p>}
      {listBefore && <Button type="button" variant="outline" disabled={listBusy || manageBusy} onClick={() => void moreConversations()}>이전 대화 더 보기</Button>}
    </div>}
    <div className={floating ? "slotbot-log-frame" : undefined} hidden={historyOpen}>
    <div ref={log} className={floating ? "log" : undefined} role="log" aria-label="SlotBot 대화" aria-live="polite" tabIndex={floating ? 0 : undefined} onScroll={updateScrollDown}>
      {hasOlder && <Button type="button" variant="outline" disabled={olderBusy || busy} onClick={() => void loadOlder()}>
        {olderBusy ? "불러오는 중…" : "이전 메시지 더 보기"}
      </Button>}
      {olderError && <p role="alert">{olderError}</p>}
      {!ready && !historyError && <p role="status" className="global-slotbot-loading"><LoaderCircle aria-hidden="true" size={17} />이전 대화를 확인하고 있습니다…</p>}
      {historyError && <div className="global-slotbot-status"><p role="alert">{historyError}</p><Button type="button" variant="outline" onClick={() => setHistoryAttempt((n) => n + 1)}>대화 이력 다시 불러오기</Button></div>}
      {active && !resumed && experimentId !== undefined && <OpeningSummary key={experimentId} experimentId={experimentId} />}
      {showSuggestions && <div className="global-slotbot-greeting-row"><span className="slotbot-avatar" aria-hidden="true"><Bot size={14} /></span><p className="m b global-slotbot-greeting"><b>안녕하세요, SlotBot입니다!</b><br />에이전트 등록부터 평가 결과 분석까지 도와드릴게요. 무엇이 궁금하신가요?</p></div>}
      {turns.map(({ question, answer, restored }, index) => <article key={index} className={"mt-4" + (!restored && index === turns.length - 1 && !pending ? " slotbot-current-turn" : "")}>
        {question && <p className={floating ? "m u" : undefined}><strong>{question}</strong></p>}
        <div className={floating ? "m b global-slotbot-answer" : undefined}>
        {answer.message && <ReadableAnswer text={answer.message} />}
        {answer.sections.map((section) => {
          if (section.kind === "experiments" && section.data) {
            const { experiments, limit, locked_count = 0 } = section.data;
            const labels: Record<string, string> = { draft: "초안", locked: "확정", running: "실행 중", stopped: "중단", done: "완료", failed: "실패" };
            return <div key="experiments">
              <p>내 최근 실험 (최대 {limit}개)</p>
              {experiments.length ? <ul>{experiments.map((item) => <li key={item.experiment_id}>
                <a href={`/?experiment=${item.experiment_id}`}>실험 #{item.experiment_id}</a> · {labels[item.status] ?? item.status} · {new Date(item.created_at).toLocaleString("ko-KR")}
              </li>)}</ul> : <p>{locked_count ? "조회 가능한 실험이 없습니다." : "등록된 실험이 없습니다."}</p>}
                {locked_count > 0 && <p>조회 기간이 지난 실험 {locked_count}건은 Plus 구독 후 확인할 수 있습니다.</p>}
            </div>;
          }
          if (section.kind === "status" && section.data) {
            const status = section.data;
            const processed = status.trials.finished + status.trials.error + status.trials.cancelled;
            return <p key="status">실험 상태 {status.status} · 처리 {processed} / {status.trials_total}회
              {status.stop_reason && ` · 중단 사유 ${status.stop_reason}`}</p>;
          }
          if (section.kind === "prep" && restored) return answer.message ? null : <p key="prep">이전 실험 준비 요청입니다. 현재 대화에서 조건을 이어서 정할 수 있습니다.</p>;
          if (section.kind === "prep") return section.handoff
            ? <PilotChat key={section.handoff.id} handoff={section.handoff} sourceThreadId={answer.thread_id} />
            : answer.message ? null : <p key="prep">실험 준비에서 비교 목표와 계획을 정할 수 있습니다.</p>;
          if (section.kind === "guide") {
            const guide = section.data;
            if (!guide?.found) return <p key="guide">{displayAnswerText(guide?.lines?.[0] ?? "질문에 맞는 사용법을 찾지 못했습니다.")}</p>;
            return <div key="guide">
              {guide.table ? <AnswerTable table={guide.table} /> : guide.answer ? <ReadableAnswer text={guide.answer} />
                : guide.lines.slice(0, /전체|정리|단계별|비교|절차|순서|자세|상세/.test(question) ? 3 : 1).map((line, i) => <div key={i} className="mt-2">
                  <ReadableAnswer text={line} />
                </div>)}
            </div>;
          }
          if (section.kind !== "result" || !section.data) return null;
          const result = section.data;
          if ("message" in result) return <p key="result">{displayAnswerText(result.message)}</p>;
          const download = result.report_ids?.[0] && <div className="slotbot-answer-actions"><ReportDownload reportId={result.report_ids[0]} experimentId={result.experiment_id} /></div>;
          if (result.report_only) return <div key="result">
            <p>실험 #{result.experiment_id}의 기존 PDF 리포트가 준비되었습니다.</p>
            {download}
          </div>;
          const metrics = result.summary ? result.metrics.slice(0, 5) : result.metrics;
          const notes = result.summary ? result.notes.slice(0, 1) : result.notes;
          // A request for the latest overall result should lead with the decision and
          // comparisons. Preserve all stored evidence in a disclosure, not a second result.
          const latestOverview = !result.focused && !result.diagnostic_only &&
            /(?:최근|마지막)(?:에)?\s*(?:완료한\s*)?실험(?:의)?\s*결과/.test(question) &&
            !/상세|전체|실행\s*기록|실패\s*(?:문항|시행)/.test(question);
          const comparisonMetrics = result.metrics.filter(line =>
            /^후보 .+ − 기준 .+ · (?:성공률 차이|성공 1건당 (?:풀이 )?비용 차이|응답 시간 차이)/.test(line));
          const overviewMetrics = comparisonMetrics.slice(0, 6);
          const singlePair = new Set(comparisonMetrics.map(line => line.split(" · ")[0])).size === 1;
          const oneType = result.notes.some(note => /템플릿\s*1개|평가 유형(?:이)?\s*1개/.test(note));
          const missingInterval = comparisonMetrics.some(line => line.includes("신뢰구간 산출 불가"));
          const trialDetails = result.trials.map((trial) => <details key={trial.trial_id}>
            <summary>{trial.cited ? "리포트 근거" : "실행 사례"} · 과제 #{trial.task_id} · 시행 #{trial.trial_id} · 후보 {trial.label} · {trial.success ? "성공" : "실패"}</summary>
            {trial.first_fail_type && <p>첫 실패 유형 {trial.first_fail_type}</p>}
            {trial.outcome_reason === "agent_max_steps" && <p>종료 사유: 최대 실행 단계 초과</p>}
            {trial.cost_krw != null && <p>기록된 시행 비용 {displayWon(trial.cost_krw)}원</p>}
            {trial.tool_sec != null && <p>기록된 도구 사용 시간 {displayDecimal(trial.tool_sec, 3)}초</p>}
            {trial.steps.length ? <ol>{trial.steps.map((step) => <li key={step.seq}>
              단계 {step.seq} · {step.kind} · {step.name ?? "이름 없음"} · {displayDecimal(step.seconds, 3)}초{step.failed && <> · 오류 {step.error_code ?? "기록 있음"}</>}
            </li>)}</ol> : <p>저장된 실행 단계가 없습니다.</p>}
          </details>);
          if (latestOverview) return <div key="result">
            <h3>실험 #{result.experiment_id} 핵심 결과</h3>
            <p><strong>종합 판정</strong> {result.verdict ?? "리포트에 종합 판정이 없습니다."}</p>
            {overviewMetrics.length ? <ul className="slotbot-result-list">{overviewMetrics.map((line, i) =>
              <li key={i}><ResultLine text={line.replace(/ \(신뢰구간 산출 불가\)/g, "")} omitVerdict={singlePair ? result.verdict : null} /></li>)}</ul>
              : <p>저장된 비교 근거는 아래 상세 보기에서 확인할 수 있습니다.</p>}
            {oneType && missingInterval && <p>평가 유형이 1개뿐이라 결과가 다른 유형에서도 같을지 판단하기 어렵습니다.</p>}
            {missingInterval && <p>결과 차이의 불확실성 범위(신뢰구간)를 계산할 수 없습니다.</p>}
            {download}
            <details><summary>상세 수치 및 해석 유의사항</summary>
              <ul className="slotbot-result-list">{result.metrics.map((line, i) => <li key={i}><ResultLine text={line} /></li>)}</ul>
              {result.notes.map((note) => <p key={note}>{displayAnswerText(note)}</p>)}
            </details>
            <details><summary>실행 기록 ({result.trials.length}건)</summary>
              {trialDetails.length ? trialDetails : <p>확인할 수 있는 채점 기록이 없습니다.</p>}
            </details>
          </div>;
          return <div key="result">
            {!result.diagnostic_only && <p><strong>판정</strong> {result.verdict ?? "리포트에 종합 판정이 없습니다."}</p>}
            <h3>{result.practice_insight ? "연습 문항 문제점 분석" : result.diagnostic_only ? "결과 해석" : "근거 수치"}</h3>
            {result.practice_insight && result.notes.map((note, i) => <p key={i}>{displayAnswerText(note)}</p>)}
            {metrics.length ? <ul className="slotbot-result-list">{metrics.map((line, i) => <li key={i}><ResultLine text={line} /></li>)}</ul>
              : <p>해당 질문의 비교 수치가 저장되어 있지 않습니다.</p>}
            {!result.practice_insight && !result.focused && notes.map((note) => <p key={note}>{displayAnswerText(note)}</p>)}
            {!result.practice_insight && result.focused && notes.length > 0 && <details>
              <summary>결과 해석 시 유의사항</summary>
              {notes.map((note) => <p key={note}>{displayAnswerText(note)}</p>)}
            </details>}
            {result.improvement_offer && !restored && index === turns.length - 1 &&
              <ImproveDrafts key={`${answer.thread_id}:${result.experiment_id}:${index}`} experimentId={result.experiment_id} chatMode authorize={authorize} />}
            {result.summary && result.trials.filter((trial) => !trial.success && trial.outcome_reason === "agent_max_steps")
              .map((trial) => <p key={trial.trial_id}>후보 {trial.label} · 최대 실행 단계 초과로 실패했습니다.</p>)}
            {!result.focused && download}
            {result.summary && (result.metrics.length > metrics.length || result.notes.length > notes.length) &&
              <details><summary>상세 수치 및 해석 유의사항</summary>
                {result.metrics.slice(metrics.length).map((line, i) => <p key={i}>{displayAnswerText(line)}</p>)}
                {result.notes.slice(notes.length).map((note) => <p key={note}>{displayAnswerText(note)}</p>)}
              </details>}
            {!result.diagnostic_only && <h3>실행 기록</h3>}
            {!result.diagnostic_only && result.trials.length === 0 && <p>확인할 수 있는 채점 기록이 없습니다.</p>}
            {trialDetails}
          </div>;
        })}
        {answer.next_action && (() => {
          const draft = answer.sections.find(section => section.kind === "prep" && section.draft);
          const preferences = draft?.kind === "prep" ? validateSlotBotDraft(draft.draft) : null;
          if (preferences && storageOwner && authorize) return index === turns.length - 1 && !pending && !busy &&
            <div className="slotbot-answer-actions"><Button type="button" variant="outline" onClick={() => void openDraft(preferences)}>실험 준비 화면</Button></div>;
          return <div className="slotbot-answer-actions"><Button variant="outline" asChild><a href={answer.next_action.href}>{answer.next_action.label}</a></Button></div>;
        })()}
        </div>
      </article>)}
      {draftError && <p role="alert">{draftError}</p>}
      {pending && <article className="mt-4 slotbot-current-turn">
        <p className={floating ? "m u" : undefined}><strong>{pending}</strong></p>
        <div className={floating ? "m b global-slotbot-answer" : undefined}>
          {busy && <p role="status" className="global-slotbot-loading"><LoaderCircle aria-hidden="true" size={17} />답변을 준비하고 있습니다…</p>}
          {error && <><p role="alert">{error}</p><div className="slotbot-answer-actions"><Button type="button" variant="outline" onClick={() => void sendQuestion(pending)}>다시 시도</Button></div></>}
        </div>
      </article>}
      {!pending && error && <p role="alert" className="err">{error}</p>}
      {showSuggestions && <div className="global-slotbot-suggestions" role="group" aria-label="추천 질문">
        <p className="global-slotbot-suggestions-label" aria-hidden="true">추천 질문</p>
        {(experimentId ? RESULT_QUESTIONS : GENERAL_QUESTIONS).map((question, index) => {
          const QuestionIcon = (experimentId ? RESULT_QUESTION_ICONS : GENERAL_QUESTION_ICONS)[index];
          return <button type="button" key={question} onClick={() => void sendQuestion(question)}>
            <QuestionIcon size={14} aria-hidden="true" /><span>{question}</span><ChevronRight size={13} aria-hidden="true" />
          </button>;
        })}
      </div>}
    </div>
      {floating && showScrollDown && <button type="button" className="slotbot-scroll-down" aria-label="맨 아래로 이동" title="맨 아래로 이동" onClick={scrollToBottom}><ArrowDown size={18} aria-hidden="true" /></button>}
    </div>
    <form className={floating ? "cin" : undefined} onSubmit={submit}>
      <label className={floating ? "sr-only" : undefined} htmlFor={`${id}-question`}>SlotBot에게 질문</label>
      <input ref={input} id={`${id}-question`} value={text} maxLength={500} disabled={busy || !ready || historyOpen || olderBusy} placeholder="SlotBot에게 질문해 보세요." onChange={(event) => setText(event.target.value)} />
      <Button type="submit" aria-label={busy ? "조회 중" : "질문 보내기"} disabled={busy || !ready || historyOpen || olderBusy || !text.trim()}>{floating ? <Send size={17} /> : busy ? "조회 중…" : "질문 보내기"}</Button>
    </form>
    {children}
  </section>;
}
