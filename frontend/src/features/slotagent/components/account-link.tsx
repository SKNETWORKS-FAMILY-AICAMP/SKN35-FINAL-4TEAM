"use client";

import Link from "next/link";
import { Settings, UserRound } from "lucide-react";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { LogoutConfirm } from "./logout-confirm";
import { getAccount, type Me } from "../auth";

/** checking: 확인 중, off: 로그인을 켜지 않은 서버, out: 로그인 전(서버에 연결할 수 없을 때 포함), in: 로그인함 */
export type AccountState = { status: "checking" | "off" | "out" } | { status: "in"; me: Me };

/** 작업 메뉴(새 비교·내 에이전트·비교 기록)를 보여 줄지. 로그인을 켜지 않은 서버는 로그인할 방법이 없어 그대로 보여 줍니다. */
export const showsMenu = (account: AccountState) => account.status === "in" || account.status === "off";

export function useAccount() {
  const [account, setAccount] = useState<AccountState>({ status: "checking" });
  useEffect(() => {
    let active = true;
    let generation = 0;
    const refresh = () => {
      const current = ++generation;
      getAccount()
        .then(({ options, me }): AccountState => me ? { status: "in", me } : { status: options.providers.length ? "out" : "off" })
        .catch((): AccountState => ({ status: "out" }))
        .then((next) => { if (active && generation === current) setAccount(next); });
    };
    refresh();
    window.addEventListener("focus", refresh);
    return () => { active = false; window.removeEventListener("focus", refresh); };
  }, []);
  return account;
}

/** 로그인 전이면 로그인 버튼, 로그인했으면 설정과 로그아웃. 확인 중이거나 로그인을 켜지 않은 서버에서는 아무것도 안 보입니다. */
export function AccountButton({ account }: { account: AccountState }) {
  if (account.status !== "in") return account.status === "out" ? <Button asChild size="sm"><Link href="/login"><UserRound size={16} aria-hidden="true" /> 로그인</Link></Button> : null;
  return (
    <div className="account-actions">
      <Button asChild variant="outline" size="sm">
        <a href="/?view=account"><Settings size={16} aria-hidden="true" /> <span className="account-name">설정</span></a>{/* 홈과 같은 주소라 Link 로는 화면이 안 바뀐다. 새로 연다 */}
      </Button>
      <LogoutConfirm />
    </div>
  );
}

export function AccountLink() {
  return <AccountButton account={useAccount()} />;
}
