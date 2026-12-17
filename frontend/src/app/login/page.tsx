import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginPanel } from "@/features/slotagent/components/login-panel";

export const metadata: Metadata = { title: "로그인 · SlotAgent" };
export default function LoginPage() {
  return <main className="mx-auto max-w-md px-5 py-10"><Suspense><LoginPanel /></Suspense></main>;
}
