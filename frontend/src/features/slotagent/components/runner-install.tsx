"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { getRunnerInstall } from "../api";

// pip 로는 uv 만 깐다. 러너를 pip 로 바로 깔면 사용자 에이전트의 라이브러리 버전이 바뀔 수 있고, 파이썬 3.12 가 꼭 있어야 한다
const COMMANDS = {
  python: { label: "파이썬이 있어요", line: (url: string) => `python -m pip install uv; python -m uv tool install --python 3.12 --reinstall ${url}; python -m uv tool update-shell` },
  uv: { label: "uv가 있어요", line: (url: string) => `uv tool install --python 3.12 --reinstall ${url}; uv tool update-shell` },
};

/** 러너 설치 명령. 서버가 Plus 인지 보고 10분 동안 쓰는 받기 주소를 준다. 이미 설치한 사람은 누를 필요가 없다. */
export function RunnerInstall() {
  const [by, setBy] = useState<keyof typeof COMMANDS>("python");
  const [url, setUrl] = useState("");
  const line = url && COMMANDS[by].line(url);
  const [minutes, setMinutes] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("복사");
  async function get() {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const made = await getRunnerInstall();
      setUrl(`${window.location.origin}${made.path}`); setMinutes(made.minutes);
    } catch (e) { setUrl(""); setError(e instanceof Error ? e.message : "설치 명령을 받지 못했습니다."); }
    finally { setBusy(false); }
  }
  async function copy() {
    try { await navigator.clipboard.writeText(line); setCopied("복사했습니다"); } catch { setCopied("직접 복사해 주십시오"); }
    window.setTimeout(() => setCopied("복사"), 2000);
  }
  return <div>
    <p className="small muted">러너는 내 PC에서 에이전트를 돌려 문제를 푸는 작은 프로그램입니다. 윈도우 키를 누르고 <b>PowerShell</b>을 입력해 연 다음, 설치 명령을 붙여 넣고 Enter를 누르십시오. 마지막에 <code>Installed 1 executable: slotagent-runner</code>가 나오면 설치된 것입니다. 그다음 <b>PowerShell 창을 새로 여십시오.</b> 이미 설치했다면 넘어가십시오.</p>
    <div className="flex flex-wrap gap-2 my-2" role="group" aria-label="설치 방법">{(Object.keys(COMMANDS) as (keyof typeof COMMANDS)[]).map((key) =>
      <Button key={key} size="sm" variant={by === key ? "default" : "outline"} aria-pressed={by === key} onClick={() => setBy(key)}>{COMMANDS[key].label}</Button>)}</div>
    {by === "python" && <details className="small muted"><summary>설치가 안 될 때</summary><p>파이썬 버전은 상관없습니다. <b><code>Python</code>이라는 글자만 나오고 끝나면 이 PC에는 파이썬이 없는 것입니다.</b> 그때는 <a className="underline" href="https://www.python.org/downloads/" target="_blank" rel="noreferrer">파이썬</a>을 먼저 설치하거나, <code>winget install astral-sh.uv</code>를 실행하고 창을 새로 연 뒤 &apos;uv가 있어요&apos;를 고르십시오.</p></details>}
    {line && <><div className="local-cmd"><code tabIndex={0} aria-label="설치할 명령">{line}</code><Button size="sm" variant="outline" aria-label={`설치 명령 ${copied}`} onClick={copy}>{copied}</Button></div>
      <p className="small muted" role="status">{minutes}분 동안 쓸 수 있는 내 전용 명령입니다. 다른 사람에게 보내지 마십시오.</p></>}
    {error && <p role="alert" className="err">{error}</p>}
    <Button className="my-2" size="sm" variant="outline" disabled={busy} onClick={get}>{busy ? "받고 있습니다" : line ? "설치 명령 다시 받기" : "설치 명령 받기"}</Button>
  </div>;
}
