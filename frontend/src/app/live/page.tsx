import { redirect } from "next/navigation";
import { AccountLink } from "@/features/slotagent/components/account-link";
import { LiveSetup } from "@/features/slotagent/components/live-setup";
import { ScrollTopButton } from "@/features/slotagent/components/scroll-top";
import { compareHref } from "@/features/slotagent/compare-href";

// 등록한 에이전트의 비교 만들기는 앱 안 '시험하기' 흐름으로 옮겼다. 예전 주소(/live?version=&slot=)는 그쪽으로 넘긴다.
// 주소 없이 열면 JSON 으로 에이전트를 등록하고 비교를 만드는 개발용 화면을 그대로 보여 준다.
export default async function LivePage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const query = await searchParams;
  const version = Number(query.version), slot = Number(query.slot);
  if (Number.isSafeInteger(version) && version > 0 && Number.isSafeInteger(slot) && slot > 0) redirect(compareHref(version, slot));
  return <main className="live-page mx-auto max-w-6xl p-6">
    <div className="mb-4 flex items-center justify-between gap-3"><nav aria-label="현재 위치" className="live-crumb"><a href="/">SlotAgent</a><span aria-hidden="true">›</span><a href="/?view=agents">내 에이전트</a><span aria-hidden="true">›</span><span aria-current="page">비교 만들기</span></nav><AccountLink /></div>
    <LiveSetup />
    <ScrollTopButton guest />
  </main>;
}
