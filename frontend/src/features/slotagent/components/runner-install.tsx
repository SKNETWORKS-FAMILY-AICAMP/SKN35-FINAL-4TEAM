"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { getRunnerInstall } from "../api";

/** 러너 설치 명령. 서버가 Plus 인지 보고 10분 동안 쓰는 받기 주소를 준다. 이미 설치한 사람은 누를 필요가 없다. */
export function RunnerInstall() {
  const [line, setLine] = useState("");
  const [minutes, setMinutes] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("복사");
  async function get() {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const made = await getRunnerInstall();
      setLine(`uv tool install --python 3.12 --reinstall ${window.location.origin}${made.path}`); setMinutes(made.minutes);
    } catch (e) { setLine(""); setError(e instanceof Error ? e.message : "설치 명령을 받지 못했어요."); }
    finally { setBusy(false); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(line); setCopied("복사했어요"); } catch { setCopied("직접 복사해 주세요"); }
    window.setTimeout(() => setCopied("복사"), 2000);
  }
  return <div>
    <p className="small muted">러너는 처음 한 번만 설치해요. 이미 설치했다면 넘어가세요. <a className="underline" href="https://docs.astral.sh/uv/getting-started/installation/" target="_blank" rel="noreferrer">uv</a>가 먼저 있어야 하고, <code>slotagent-runner</code>를 찾을 수 없다고 나오면 <code>uv tool update-shell</code>을 실행한 뒤 터미널을 새로 열어 주세요.</p>
    {line && <><div className="local-cmd"><code tabIndex={0} aria-label="설치할 명령">{line}</code><Button size="sm" variant="outline" aria-label={`설치 명령 ${copied}`} onClick={copy}>{copied}</Button></div>
      <p className="small muted" role="status">{minutes}분 동안 쓸 수 있는 내 전용 명령이에요. 다른 사람에게 보내지 마세요.</p></>}
    {error && <p role="alert" className="err">{error}</p>}
    <Button className="my-2" size="sm" variant="outline" disabled={busy} onClick={get}>{busy ? "받고 있어요" : line ? "설치 명령 다시 받기" : "설치 명령 받기"}</Button>
  </div>;
}
