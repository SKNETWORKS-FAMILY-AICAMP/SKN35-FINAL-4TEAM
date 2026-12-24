"use client";

import { Download, KeyRound, ShieldCheck } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { getAccount, startLogin, type Me, type Provider } from "../auth";
import { LogoutConfirm } from "./logout-confirm";
import { ProviderLogo } from "./provider-logo";
import type { Me, Provider } from "../auth";
import { WithdrawConfirm } from "./withdraw-confirm";

const PROVIDER_NAMES: Record<Provider, string> = { google: "Google", naver: "NAVER", github: "GitHub" };
export const PREFERENCE_CHOICES = [["cost", "비용"], ["speed", "속도"], ["none", "성능"]] as const;
export type Preference = (typeof PREFERENCE_CHOICES)[number][0];

const SECTIONS = [["settings-account", "계정"], ["settings-display", "화면"], ["settings-defaults", "비교 기본값"], ["settings-connection", "연결"], ["settings-data", "데이터"]] as const;
type SectionId = (typeof SECTIONS)[number][0];

/** 설정 화면. 서버 API 가 있는 것(계정·요금제)은 서버 값을, 나머지는 이 브라우저에 저장된 값을 보여 준다.
 *  받쳐 줄 API 가 없는 설정(보관 기간, 비용 상한 등)은 눌러도 아무 일도 없는 칸이 되므로 넣지 않는다. */
export function AccountSettings({ me, theme, onTheme, detail, onDetail, dailyCalls, onDailyCalls, preference, onPreference, historyCount, onExport, onClearHistory, onRegister }: {
  me: Me;
  theme: "light" | "dark"; onTheme: (value: "light" | "dark") => void;
  detail: boolean; onDetail: (value: boolean) => void;
  dailyCalls: number; onDailyCalls: (value: number) => void;
  preference: Preference; onPreference: (value: Preference) => void;
  historyCount: number; onExport: () => void; onClearHistory: () => void; onRegister: () => void;
}) {
  // 왼쪽 메뉴는 탭: 누르면 그 항목만 보인다. 화살표·Home·End 로 옮겨 다닌다.
  const [tab, setTab] = useState<SectionId>("settings-account");
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  function move(e: KeyboardEvent, index: number) {
    const last = SECTIONS.length - 1;
    const next = { ArrowDown: index + 1, ArrowRight: index + 1, ArrowUp: index - 1, ArrowLeft: index - 1, Home: 0, End: last }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const to = (next + SECTIONS.length) % SECTIONS.length;
    setTab(SECTIONS[to][0]);
    tabs.current[to]?.focus();
  }
  const shown = (id: SectionId) => tab === id;
  return <div className="settings-layout">
    <div className="settings-nav" role="tablist" aria-label="설정 메뉴" aria-orientation="vertical">
      {SECTIONS.map(([id, label], i) => <button key={id} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`${id}-tab`}
        aria-selected={tab === id} aria-controls="settings-panel" tabIndex={tab === id ? 0 : -1}
        onClick={() => setTab(id)} onKeyDown={(e) => move(e, i)}>{label}</button>)}
    </div>
    <div className="settings-sections" id="settings-panel" role="tabpanel" aria-labelledby={`${tab}-tab`}>
      {shown("settings-account") && <AccountCard me={me} />}
      {shown("settings-account") && <Section id="settings-account" title="계정">
        <Row title="이름" note="비교 기록과 보고서에 작성자로 표시돼요."><span>{me.name}</span></Row>
        <Row title="이메일" note="로그인한 서비스에서 받아 온 주소예요."><span>{me.email ?? "받아 온 이메일이 없어요"}</span></Row>
        <Row title="연결된 로그인" note="로그인을 더 연결하거나 상태를 보려면 내 계정에서 관리해요.">
          <span>{me.providers.map((p) => PROVIDER_NAMES[p]).join(", ") || "없음"}</span>
          <Button asChild size="sm" variant="outline"><Link href="/login">내 계정 보기</Link></Button>
        </Row>
        <Row title="회원 탈퇴" note="진행 중인 비교가 있으면 멈추거나 끝난 뒤에 탈퇴할 수 있어요."><WithdrawConfirm subscribed={subscribed} /></Row>
      </Section>}

      {shown("settings-display") && <Section id="settings-display" title="화면" note="이 브라우저에만 적용돼요.">
        <Row title="테마"><Segmented label="테마" value={theme} options={[["light", "밝게"], ["dark", "어둡게"]]} onChange={onTheme} /></Row>
        <Row title="결과 보기 방식" note="쉽게 보기는 판정과 이유만, 자세히 보기는 범위와 문항별 결과까지 보여 줘요.">
          <Segmented label="결과 보기 방식" value={detail ? "detail" : "easy"} options={[["easy", "쉽게 보기"], ["detail", "자세히 보기"]]} onChange={(v) => onDetail(v === "detail")} />
        </Row>
      </Section>}

      {shown("settings-defaults") && <Section id="settings-defaults" title="비교 기본값" note="새 비교를 시작할 때 미리 채워져요. 비교마다 바꿀 수 있어요.">
        <Row title={<label htmlFor="daily-calls">하루 사용 횟수</label>} note="1~100,000회 · 새 비교 결과의 한 달 예상 비용을 이 값으로 계산해요. 기존 기록은 당시 기준을 유지해요.">
          <input id="daily-calls" className="settings-number" type="number" min={1} max={100000} value={dailyCalls}
            onChange={(e) => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 1 && n <= 100000) onDailyCalls(n); }} />
          <span className="muted">회 / 일</span>
        </Row>
        <Row title="가장 중요한 기준" note="정답률이 비슷할 때 어느 쪽을 더 낫다고 볼지 정해요.">
          <Segmented label="가장 중요한 기준" value={preference} options={PREFERENCE_CHOICES} onChange={onPreference} />
        </Row>
      </Section>}

      {shown("settings-connection") && <Section id="settings-connection" title="연결">
        <div className="settings-note"><KeyRound size={18} aria-hidden="true" /><p><b>API 키는 여기에 입력하지 않아요.</b> 내 도구에 쓰는 키와 Runner 개인키는 내 PC의 Runner에만 두세요. 명세 파일이나 챗봇에도 넣지 마세요.</p></div>
        <Row title="Runner 연결" note="내 PC에서 도구를 실행하려면 에이전트를 등록할 때 Runner 방식을 골라요.">
          <Button size="sm" variant="outline" onClick={onRegister}>에이전트 등록으로 가기</Button>
        </Row>
      </Section>}

      {shown("settings-data") && <Section id="settings-data" title="데이터" note="등록 정보와 비교 기록은 지금 이 브라우저에 저장돼요.">
        <Row title="내 데이터 내보내기" note="이 브라우저에 저장된 에이전트 정보와 비교 기록을 JSON 파일로 받아요.">
          <Button size="sm" variant="outline" onClick={onExport}><Download size={15} aria-hidden="true" /> JSON 받기</Button>
        </Row>
        <Row title="비교 기록 모두 지우기" note={`이 브라우저의 비교 기록 ${historyCount}건을 지워요. 등록한 에이전트는 남아요.`}>
          <ClearHistory disabled={historyCount === 0} count={historyCount} onConfirm={onClearHistory} />
        </Row>
        <div className="settings-note quiet"><ShieldCheck size={18} aria-hidden="true" /><p>실제 API 연결·도구 실행·결제·공유 링크 발급은 아직 연결되지 않은 체험 모드예요.</p></div>
      </Section>}
    </div>
  </div>;
}

/** 계정 탭: 로그인 페이지의 '내 계정' 카드와 같은 모양. 계정 정보 → 연결된 로그인 → 로그아웃 순서. */
function AccountCard({ me }: { me: Me }) {
  const [offered, setOffered] = useState<Provider[]>([]); // 이 서버에서 켜 둔 로그인 서비스
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { getAccount().then(({ options }) => setOffered(options.providers)).catch(() => undefined); }, []);
  async function link(name: Provider) {
    setBusy(true); setError("");
    try { await startLogin(name, { link: true }); } catch (err) { setError(err instanceof Error ? err.message : "연결하지 못했어요. 잠시 뒤 다시 시도해 주세요."); setBusy(false); }
  }
  const expires = me.plan_expires_at ? ` (${new Date(me.plan_expires_at).toLocaleDateString("ko-KR")}까지)` : "";
  return <section className="card settings-card account-card" id="settings-account" aria-labelledby="settings-account-title">
    <h2 id="settings-account-title">계정 정보</h2>
    <dl className="friendly-facts">
      <dt>이름</dt><dd>{me.name}</dd>
      <dt>이메일</dt><dd>{me.email ?? "로그인 서비스가 알려 주지 않았어요"}</dd>
      <dt>요금제</dt><dd>{me.plan === "subscription" ? `Plus${expires}` : "Free"}</dd>
      <dt>남은 비교</dt><dd>{me.comparisons_left === null ? "제한 없음" : `${me.comparisons_left}회`}</dd>
    </dl>
    {me.plan === "subscription" && <p className="small muted account-plan-note">자동으로 다시 결제되지 않아서 해지할 필요가 없어요.{"\n"}{me.plan_expires_at ? "이 날짜가 지나면" : "이용 기간이 끝나면"} Free로 돌아가요.</p>}
    <h2>연결된 로그인</h2>
    {me.plan === "free" && <p className="small muted">로그인 서비스를 연결할 때마다 무료 비교가 1회 늘어나요(최대 3회).</p>}
    <ul className="account-links">
      {[...new Set([...me.providers, ...offered])].map((name) => <li key={name}>
        <span className="hm-linked"><ProviderLogo name={name} />{PROVIDER_NAMES[name]}</span>
        {me.providers.includes(name)
          ? <span className="small muted">연결됨</span>
          : <Button size="sm" variant="outline" disabled={busy} aria-label={`${PROVIDER_NAMES[name]} 연결하기`} onClick={() => link(name)}>연결하기</Button>}
      </li>)}
    </ul>
    {error && <p role="alert" className="small confirm-error">{error}</p>}
    <div className="account-foot"><LogoutConfirm next="/login" /></div>
    <Withdraw />
  </section>;
}

// 회원 탈퇴. 서버에 계정을 지우는 API 가 아직 없어 버튼을 '준비 중'으로 잠가 둔다(① 에 요청할 목록에 있음).
// API 가 생기면 READY 를 true 로 바꾸고 leave() 에서 그 API 를 부른 뒤 / 로 보낸다. 확인 창 문구는 데이터 처리 안내(policy-dialogs.tsx)와 맞춘다.
const WITHDRAW_READY = false;
function Withdraw() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [agreed, setAgreed] = useState(false);
  function open() { setAgreed(false); dialog.current?.showModal(); }
  return <div className="account-withdraw">
    <div><b>회원 탈퇴</b><p className="small muted">탈퇴하면 계정과 계정에 저장한 에이전트, 비교 기록이 지워지고 되돌릴 수 없어요.</p></div>
    <Button variant="outline" size="sm" disabled={!WITHDRAW_READY} aria-describedby="withdraw-soon" onClick={open}>회원 탈퇴</Button>
    {!WITHDRAW_READY && <span id="withdraw-soon" className="account-soon">준비 중</span>}
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby="withdraw-title" onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
      <h2 id="withdraw-title">정말 탈퇴할까요?</h2>
      <p>탈퇴하면 아래 내용이 모두 지워지고 되돌릴 수 없어요.</p>
      <ul className="withdraw-list"><li>계정과 연결된 로그인</li><li>등록한 에이전트와 비교 기록</li><li>남은 Plus 이용 기간</li></ul>
      <label className="withdraw-agree"><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> 위 내용을 확인했어요.</label>
      <div className="confirm-actions">
        <Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>취소</Button>
        <Button className="danger-button" disabled={!agreed}>탈퇴하기</Button>
      </div>
    </dialog>
  </div>;
}

function Section({ id, title, note, children }: { id: string; title: string; note?: string; children: ReactNode }) {
  return <section className="card settings-card" id={id} aria-labelledby={`${id}-title`}>
    <header><h2 id={`${id}-title`}>{title}</h2>{note && <p className="small muted">{note}</p>}</header>
    {children}
  </section>;
}

/** note 안의 줄바꿈(\n)은 그대로 줄을 바꿔 보여 준다 (settings-row p 의 white-space: pre-line) */
function Row({ title, note, children }: { title: ReactNode; note?: string; children: ReactNode }) {
  return <div className="settings-row">
    <div><b>{title}</b>{note && <p className="small muted">{note}</p>}</div>
    <div className="settings-control">{children}</div>
  </div>;
}

function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: readonly (readonly [T, string])[]; onChange: (value: T) => void }) {
  return <div className="settings-seg" role="group" aria-label={label}>
    {options.map(([id, text]) => <button key={id} type="button" aria-pressed={value === id} onClick={() => onChange(id)}>{text}</button>)}
  </div>;
}

/** 기록 지우기는 되돌릴 수 없어서 한 번 더 묻는다. 처음 초점은 '취소'. */
function ClearHistory({ disabled, count, onConfirm }: { disabled: boolean; count: number; onConfirm: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  return <>
    <Button size="sm" variant="outline" className="delete-button" disabled={disabled} onClick={() => dialog.current?.showModal()}>기록 지우기</Button>
    <dialog ref={dialog} className="confirm-dialog" aria-labelledby={id} onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
      <h2 id={id}>비교 기록을 모두 지울까요?</h2>
      <p>이 브라우저의 비교 기록 {count}건이 지워지고 되돌릴 수 없어요. 등록한 에이전트는 남아요.</p>
      <div className="confirm-actions">
        <Button variant="outline" autoFocus onClick={() => dialog.current?.close()}>취소</Button>
        <Button className="danger-button" onClick={() => { dialog.current?.close(); onConfirm(); }}>지우기</Button>
      </div>
    </dialog>
  </>;
}
