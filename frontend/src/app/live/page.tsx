import { AccountLink } from "@/features/slotagent/components/account-link";
import { LiveSetup } from "@/features/slotagent/components/live-setup";
export default function LivePage() {
  return <main className="live-page mx-auto max-w-6xl p-6">
    <div className="mb-4 flex items-center justify-between gap-3"><nav aria-label="현재 위치" className="live-crumb"><a href="/">SlotAgent</a><span aria-hidden="true">›</span><a href="/?view=agents">내 에이전트</a><span aria-hidden="true">›</span><span aria-current="page">비교 만들기</span></nav><AccountLink /></div>
    <LiveSetup />
  </main>;
}
