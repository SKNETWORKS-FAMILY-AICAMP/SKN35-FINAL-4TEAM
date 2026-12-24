import type { Metadata } from "next";
import { MethodPage } from "@/features/slotagent/components/method-page";
import { PublicBot } from "@/features/slotagent/components/public-bot";

export const metadata: Metadata = { title: "평가 방법 · SlotAgent" };
export default function Method() {
  return <div className="hm hm-auth"><MethodPage /><PublicBot /></div>;
}
