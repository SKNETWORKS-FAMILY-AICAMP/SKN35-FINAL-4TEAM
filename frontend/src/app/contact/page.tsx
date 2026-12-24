import type { Metadata } from "next";
import { ContactPage } from "@/features/slotagent/components/contact-page";

export const metadata: Metadata = { title: "문의 · 오류 제보 · SlotAgent" };
export default function Contact() {
  return <div className="hm hm-auth"><ContactPage /></div>;
}
