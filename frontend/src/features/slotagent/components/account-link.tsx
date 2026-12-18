"use client";

import Link from "next/link";
import { UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { getAccount } from "../auth";

/** 로그인한 이름 또는 로그인 버튼. 로그인을 켜지 않은 서버나 API 가 없는 데모에서는 아무것도 안 보입니다. */
export function AccountLink() {
  const [label, setLabel] = useState("");
  useEffect(() => {
    let active = true;
    getAccount().then(({ options, me }) => {
      if (active && options.providers.length) setLabel(me?.name ?? "로그인");
    }).catch(() => {});
    return () => { active = false; };
  }, []);
  if (!label) return null;
  return (
    <Button asChild variant="outline" size="sm">
      <Link href="/login"><UserRound size={16} aria-hidden="true" /> <span className="max-w-32 truncate">{label}</span></Link>
    </Button>
  );
}
