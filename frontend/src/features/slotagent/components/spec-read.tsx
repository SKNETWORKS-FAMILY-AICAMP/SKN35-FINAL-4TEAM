"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, FileJson } from "lucide-react";

/*
 * 홈 1단계 오른쪽 그림: 설정 파일을 올리면 이름·모델·지시·도구를 읽어 오는 장면.
 * 파일이 올라오고 → 읽기 띠가 해당 줄로 미끄러지며 → 아래 칸이 하나씩 채워진다.
 * 서버·JS 없는 화면·움직임 줄이기에서는 다 읽은 모습만 보여 준다. 화면 밖이나 숨은 탭에서는 쉰다.
 * 예시는 실제 연습용 명세의 일부 항목과 대표 도구만 보여 준다.
 */
const SPEC = `{
  "name": "IT 운영 도우미 (연습용)",
  "purpose": "IT 운영 연습 질문 처리",
  "model": "gpt-4.1-mini",
  "instructions": "운영 규칙에 따라 처리…",
  "tools": [
    { "name": "list_releases", "access": "read" }
  ]
}`;
/* 읽는 순서: [시작 줄(0부터), 줄 수, 칸 이름, 읽어 온 값] */
const READS: [number, number, string, string][] = [
  [1, 1, "이름", "IT 운영 도우미 (연습용)"],
  [3, 1, "모델", "gpt-4.1-mini"],
  [4, 1, "지시", "운영 규칙에 따라 처리…"],
  [5, 3, "도구", "59개 · 모의 쓰기 포함"],
];
type Phase = "upload" | "reading" | "done";

/* VS Code(Dark+)처럼 키·문자열·숫자·괄호 깊이별로 색칠하고 줄 번호를 붙인다 */
function jsonLines(code: string) {
  let depth = 0;
  return code.split("\n").map((line, n) => {
    const parts: ReactNode[] = [];
    const re = /("(?:[^"\\]|\\.)*")(\s*:)?|(-?\d+(?:\.\d+)?)|(true|false|null)|([{}[\]])|([,:])|(\s+)|(.)/g;
    let m: RegExpExecArray | null, k = 0;
    while ((m = re.exec(line))) {
      const [all, str, colon, num, lit, br, punct] = m;
      if (str) { parts.push(<span key={k++} className={colon ? "tk-key" : "tk-str"}>{str}</span>); if (colon) parts.push(<span key={k++} className="tk-p">{colon}</span>); }
      else if (num) parts.push(<span key={k++} className="tk-num">{num}</span>);
      else if (lit) parts.push(<span key={k++} className="tk-lit">{lit}</span>);
      else if (br) { const open = br === "{" || br === "["; if (!open) depth--; parts.push(<span key={k++} className={`tk-b${((depth % 3) + 3) % 3 + 1}`}>{br}</span>); if (open) depth++; }
      else if (punct) parts.push(<span key={k++} className="tk-p">{punct}</span>);
      else parts.push(all);
    }
    return <span key={n} className="code-line" data-line={n}><span className="code-no" aria-hidden="true">{n + 1}</span>{parts}{"\n"}</span>;
  });
}

export function SpecRead() {
  const box = useRef<HTMLElement>(null);
  const band = useRef<HTMLSpanElement>(null);
  const [phase, setPhase] = useState<Phase>("done");
  const [got, setGot] = useState(READS.length);

  useEffect(() => {
    const node = box.current, bar = band.current;
    if (!node || !bar || window.matchMedia("(prefers-reduced-motion: reduce)").matches || !("IntersectionObserver" in window)) return;
    let alive = true, seen = false;
    const io = new IntersectionObserver(([e]) => { seen = e.isIntersecting; }, { threshold: 0.35 });
    io.observe(node);
    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const until = async () => { while (alive && (!seen || document.hidden)) await sleep(300); };
    const aim = (from: number, count: number) => {
      const a = node.querySelector<HTMLElement>(`[data-line="${from}"]`), b = node.querySelector<HTMLElement>(`[data-line="${from + count - 1}"]`);
      if (!a || !b) return;
      bar.style.transform = `translateY(${a.offsetTop}px)`;
      bar.style.height = `${b.offsetTop + b.offsetHeight - a.offsetTop}px`;
    };
    (async () => {
      while (alive) {
        await until(); if (!alive) return;
        setGot(0); setPhase("upload"); node.classList.remove("band-on");
        await sleep(1500); if (!alive) return;
        setPhase("reading"); await sleep(450);
        for (let i = 0; i < READS.length; i++) {
          aim(READS[i][0], READS[i][1]); node.classList.add("band-on");
          await sleep(520); if (!alive) return;
          setGot(i + 1); await sleep(560);
        }
        node.classList.remove("band-on"); setPhase("done");
        await sleep(3400);
      }
    })();
    return () => { alive = false; io.disconnect(); };
  }, []);

  return (
    <figure ref={box} className={`hm-chapter-visual hm-spec sr-${phase}`}>
      <figcaption>
        <span>설정 파일 올리기</span>
        <span className="hm-sr-status" aria-hidden="true">{phase === "upload" ? "올리는 중" : phase === "reading" ? `읽는 중 · ${got}/${READS.length}` : `${READS.length}가지 읽었습니다`}</span>
      </figcaption>
      <p className="sr-only">agent-spec.json을 올리면 이름(IT 운영 도우미), 모델(gpt-4.1-mini), 지시(운영 규칙에 따라 처리), 읽기 53개와 모의 쓰기 6개 도구를 읽어 옵니다. (예시)</p>
      <div aria-hidden="true">
        <div className="hm-sr-file">
          <span className="hm-sr-icon"><FileJson size={18} /></span>
          <span className="hm-sr-name"><b>agent-spec.json</b><small>예시 파일</small></span>
          <span className="hm-sr-done"><Check size={14} strokeWidth={3} /></span>
          <span className="hm-sr-progress"><i /></span>
        </div>
        <pre className="code-json"><span ref={band} className="hm-sr-band" /><code>{jsonLines(SPEC)}</code></pre>
        <dl className="hm-sr-got">
          {READS.map(([, , label, value], i) => (
            <div key={label} className={i < got ? "on" : ""}>
              <dt><Check size={12} strokeWidth={3} />{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </figure>
  );
}
