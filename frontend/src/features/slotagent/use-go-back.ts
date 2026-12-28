"use client";

import { useRouter } from "next/navigation";

/**
 * 이전 페이지로 돌아간다. 이 주소로 바로 들어와 돌아갈 곳이 없으면 홈으로 보낸다.
 * history.length는 새 탭 페이지·다른 사이트도 세므로, 같은 사이트 기록만 보는 Navigation API를 먼저 쓴다.
 */
export function useGoBack(fallback = "/") {
  const router = useRouter();
  return () => {
    const navigation = (window as Window & { navigation?: { canGoBack?: boolean } }).navigation;
    const canGoBack = typeof navigation?.canGoBack === "boolean"
      ? navigation.canGoBack
      : window.history.length > 1 && document.referrer.startsWith(window.location.origin);
    if (canGoBack) router.back();
    else router.push(fallback);
  };
}
