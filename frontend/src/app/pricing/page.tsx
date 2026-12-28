import type { Metadata } from "next";
import { PricingPage } from "@/features/slotagent/components/pricing-page";

export const metadata: Metadata = { title: "요금제 · SlotAgent" };
export default function Pricing() {
  return <div className="hm hm-auth"><PricingPage /></div>;
}
