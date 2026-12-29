import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";
import { LoginPanel } from "@/features/slotagent/components/login-panel";

export const metadata: Metadata = { title: "로그인 · SlotAgent" };
// 결제창을 다녀오면 서버(eng_payments._back)가 /login?payment=<결과> 로 보낸다. 결과는 결제 페이지에서 보여 준다
export default async function LoginPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { payment } = await searchParams;
  if (typeof payment === "string") redirect(`/checkout?payment=${encodeURIComponent(payment)}`);
  return <div className="hm hm-auth"><Suspense><LoginPanel /></Suspense></div>;
}
