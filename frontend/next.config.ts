import type { NextConfig } from "next";
import path from "node:path";

// /api 요청과 러너(/runner/v1) 요청은 FastAPI 로 넘깁니다 (같은 출처라 CORS 설정이 필요 없음).
const api = process.env.SLOTAGENT_API ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  devIndicators: false,
  turbopack: { root: path.resolve(__dirname, "..") }, // Diagnostic examples live in the shared contracts directory.
  rewrites: async () => [
    { source: "/api/:path*", destination: `${api}/api/:path*` },
    { source: "/runner/v1/:path*", destination: `${api}/runner/v1/:path*` },
  ],
};
export default nextConfig;
