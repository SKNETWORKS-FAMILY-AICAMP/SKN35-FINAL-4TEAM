import type { Metadata } from "next";
import { FaqPage } from "@/features/slotagent/components/faq-page";
import { PublicBot } from "@/features/slotagent/components/public-bot";

export const metadata: Metadata = { title: "자주 묻는 질문 · SlotAgent" };
export default function Faq() {
  return <div className="hm hm-auth"><FaqPage /><PublicBot /></div>;
}
