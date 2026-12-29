import type { NextConfig } from "next";
import { readFileSync } from "node:fs";
import path from "node:path";

// /api 요청과 러너(/runner/v1) 요청은 FastAPI 로 넘깁니다 (같은 출처라 CORS 설정이 필요 없음).
const api = process.env.SLOTAGENT_API ?? "http://127.0.0.1:8000";

// 로그인은 SLOTAGENT_PUBLIC_URL(화면 주소)에서 온 요청만 받습니다. 내 PC 에서 그 주소가 localhost 면
// 127.0.0.1 로 연 화면은 다른 사이트가 되어 로그인이 거절되므로, 같은 경로의 localhost 로 옮깁니다.
function publicUrl(): string {
  if (process.env.SLOTAGENT_PUBLIC_URL !== undefined) return process.env.SLOTAGENT_PUBLIC_URL.trim();
  try { // API 와 같은 저장소 루트 .env 에서 이 값만 읽습니다.
    const line = readFileSync(path.resolve(__dirname, "../.env"), "utf8").split(/\r?\n/).findLast((l) => l.startsWith("SLOTAGENT_PUBLIC_URL="));
    return line?.slice("SLOTAGENT_PUBLIC_URL=".length).trim().replace(/^["']|["']$/g, "") ?? "";
  } catch { return ""; }
}
const loginSite = /^http:\/\/localhost:\d+$/.test(publicUrl()) ? publicUrl() : null;

const nextConfig: NextConfig = {
  devIndicators: false,
  ...(process.env.SLOTAGENT_E2E_DIST_DIR ? { distDir: process.env.SLOTAGENT_E2E_DIST_DIR } : {}),
  turbopack: { root: path.resolve(__dirname, "..") }, // Diagnostic examples live in the shared contracts directory.
  redirects: async () => [
    ...(loginSite ? [{ source: "/:path*", has: [{ type: "host" as const, value: "127.0.0.1" }], destination: `${loginSite}/:path*`, permanent: false }] : []),
    { source: "/api-diagnostics", destination: "/api-diagnostics/compare", permanent: false },
  ],
  rewrites: async () => [
    { source: "/api/:path*", destination: `${api}/api/:path*` },
    // 내 PC 에서 도는 에이전트의 풀이는 원격 관문이 받는다. 로컬에서 관문을 띄웠을 때만 (배포에서는 Caddy 가 나눔)
    ...(process.env.SLOTAGENT_GATEWAY ? [{ source: "/runner/v1/cli/:path(start|heartbeat|finish)", destination: `${process.env.SLOTAGENT_GATEWAY}/runner/v1/cli/:path` }] : []),
    { source: "/runner/v1/:path*", destination: `${api}/runner/v1/:path*` },
  ],
};
export default nextConfig;
