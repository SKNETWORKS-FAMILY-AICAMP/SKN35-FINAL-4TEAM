import type { Metadata } from "next";
import { Suspense } from "react";
import { GlobalSlotBot } from "@/features/slotagent/components/global-slotbot";
import { SlotBotSetupProvider } from "@/features/slotagent/components/slotbot-setup-context";
import { Noto_Sans_KR } from "next/font/google";
import "@/styles/globals.css";

// 빌드할 때 내려받아 우리 서버에서 제공한다. PC에 깔린 글꼴에 따라 화면이 달라지지 않게 한다.
const font = Noto_Sans_KR({ variable: "--font-kr", display: "swap", preload: false });
// 저장한 테마를 화면이 그려지기 전에 적용한다. 열쇠 이름은 storage.ts 와 같다.
const applyTheme = `try{if(JSON.parse(localStorage.getItem("slotagent-ui-v1")).theme==="dark")document.documentElement.dataset.theme="dark"}catch{}`;
// 첫 진입 인트로를 틀지 화면이 그려지기 전에 정한다(home-intro.tsx). 세션당 한 번, 주소가 / 일 때만.
// 움직임 줄이기를 켰거나 자동화 브라우저(테스트)면 틀지 않는다. 열쇠 이름은 home-intro.tsx 의 INTRO_SEEN_KEY 와 같다.
const decideIntro = `try{if(location.pathname==="/"&&!location.search&&!navigator.webdriver&&!matchMedia("(prefers-reduced-motion: reduce)").matches&&!sessionStorage.getItem("slotagent-intro-seen"))document.documentElement.dataset.intro="1"}catch{}`;

export const metadata: Metadata = {
  title: "SlotAgent · 바꾸기 전, 시험해 보세요",
  description: "같은 문제로 에이전트 도구를 비교하고, 팀에 더 나은 선택을 확인하세요.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ko" data-theme="light" className={font.variable} suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: applyTheme + decideIntro }} /></head><body><SlotBotSetupProvider>{children}<Suspense fallback={null}><GlobalSlotBot /></Suspense></SlotBotSetupProvider></body></html>;
}
