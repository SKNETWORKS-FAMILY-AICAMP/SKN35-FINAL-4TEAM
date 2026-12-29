import type { Metadata } from "next";
import { Suspense } from "react";
import { CheckoutPage } from "@/features/slotagent/components/checkout-page";

export const metadata: Metadata = { title: "Plus 결제 · SlotAgent" };
export default function Checkout() {
  return <div className="hm hm-auth"><Suspense><CheckoutPage /></Suspense></div>;
}
