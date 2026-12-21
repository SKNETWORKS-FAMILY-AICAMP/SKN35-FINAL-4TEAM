import type { Metadata } from "next";
import { Noto_Sans_KR } from "next/font/google";
import "@/styles/globals.css";

// 빌드할 때 내려받아 우리 서버에서 제공한다. PC에 깔린 글꼴에 따라 화면이 달라지지 않게 한다.
const font = Noto_Sans_KR({ variable: "--font-kr", display: "swap", preload: false });
// 저장한 테마를 화면이 그려지기 전에 적용한다. 열쇠 이름은 storage.ts 와 같다.
const applyTheme = `try{if(JSON.parse(localStorage.getItem("slotagent-ui-v1")).theme==="dark")document.documentElement.dataset.theme="dark"}catch{}`;

export const metadata: Metadata = {
  title: "SlotAgent · 도구를 바꾸기 전, 먼저 시험해 봐요",
  description: "같은 문제로 에이전트 도구를 비교하고, 팀에 더 나은 선택을 확인하세요.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ko" data-theme="light" className={font.variable} suppressHydrationWarning><head><script dangerouslySetInnerHTML={{ __html: applyTheme }} /></head><body>{children}</body></html>;
}
