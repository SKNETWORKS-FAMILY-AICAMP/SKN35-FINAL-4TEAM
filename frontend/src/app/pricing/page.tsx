import type { Metadata } from "next";
import { PricingPage } from "@/features/slotagent/components/pricing-page";
import { PublicBot } from "@/features/slotagent/components/public-bot";

export const metadata: Metadata = { title: "요금제 · SlotAgent" };
export default function Pricing() {
  return <div className="hm hm-auth"><PricingPage /><PublicBot /></div>;
}
