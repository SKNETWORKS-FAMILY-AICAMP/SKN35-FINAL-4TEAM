"use client";

import { useEffect, useId, useRef, useState } from "react";
import { Check, Copy, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatSpec, parseSpecText, specProblem, type SpecFormat } from "../spec-upload";

export type SpecGuideKind = "file" | "runner";

// 방식마다 보여 줄 가장 짧은 예시. YAML 원본(줄마다 설명이 달린 것)을 받아 JSON은 브라우저에서 바꿔 보여 준다.
const examples: Record<SpecGuideKind, { label: string; path: string; connection: "spec_upload" | "runner"; fields: [string, string][] }> = {
  file: {
    label: "설정 파일로 등록",
    path: "/examples/agent-minimal.yaml",
    connection: "spec_upload",
    fields: [
      ["version.connection_type", "spec_upload 그대로 두십시오."],
      ["version.model_provider · model", "내 에이전트가 쓰는 모델 회사와 모델 이름."],
      ["version.instructions", "내 에이전트의 기본 지시(시스템 프롬프트)."],
      ["spec.tools[].origin", "MCP 서버 도구는 mcp:서버이름, 직접 만든 도구는 custom. custom 도구는 이 방식에서 비교할 수 없습니다."],
      ["spec.tools[].access", "조회만 하면 read, 실제로 바꾸면 write."],
    ],
  },
  runner: {
    label: "내 PC에서 실행해 연결 (Runner)",
    path: "/examples/runner-spec.yaml",
    connection: "runner",
    fields: [
      ["version.connection_type", "runner로 적어야 합니다."],
      ["version.model_provider · model", "내 PC에서 실제로 돌리는 모델과 같게 적어 주십시오."],
      ["spec.tools[]", "내 에이전트가 쓰는 도구를 모두 적습니다. 직접 만든 도구(custom)도 비교할 수 있고, 도구 서버는 Runner를 실행할 PC에 설정합니다."],
      ["API 키", "파일에 넣지 말고 Runner를 실행할 PC에만 보관하십시오."],
    ],
  },
};

const fileName = (kind: SpecGuideKind, format: SpecFormat) => `${kind === "runner" ? "runner-spec" : "agent-spec"}.${format === "json" ? "json" : "yaml"}`;

function save(text: string, name: string) {
  const url = URL.createObjectURL(new Blob([text], { type: name.endsWith(".json") ? "application/json" : "application/yaml" }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  URL.revokeObjectURL(url);
}

/** 연결 형식 안내. 방식별 예시를 YAML·JSON으로 보여 주고, 붙여 넣은 내 설정을 다른 형식으로 바꾸고 형식을 검사한다.
 * 모든 변환은 브라우저 안에서만 하며 서버로 보내지 않는다. onUse 가 있으면(파일 올리기 단계) 바꾼 내용을 바로 올릴 수 있다. */
export function SpecGuideDialog({ open, kind: initialKind, onClose, onUse }: {
  open: boolean; kind: SpecGuideKind; onClose: () => void; onUse?: (file: File) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  const [kind, setKind] = useState<SpecGuideKind>(initialKind);
  const [format, setFormat] = useState<SpecFormat>("yaml");
  const [sources, setSources] = useState<Partial<Record<SpecGuideKind, string>>>({});
  const [loadError, setLoadError] = useState("");
  const [input, setInput] = useState("");
  const [output, setOutput] = useState<{ text: string; format: SpecFormat } | null>(null);
  const [check, setCheck] = useState<{ ok: boolean; text: string } | null>(null);
  const [copied, setCopied] = useState("");

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) { setKind(initialKind); d.showModal(); }
    if (!open && d.open) d.close();
  }, [open, initialKind]);

  useEffect(() => {
    if (!open || sources[kind] !== undefined) return;
    let live = true;
    setLoadError("");
    fetch(examples[kind].path).then((r) => { if (!r.ok) throw new Error(); return r.text(); })
      .then((text) => { if (live) setSources((prev) => ({ ...prev, [kind]: text })); })
      .catch(() => { if (live) setLoadError("예시 파일을 불러오지 못했습니다. 잠시 뒤 다시 열어 주십시오."); });
    return () => { live = false; };
  }, [open, kind, sources]);

  const source = sources[kind];
  let shown = "";
  if (source !== undefined) {
    try { shown = format === "yaml" ? source : formatSpec(parseSpecText(source, "yaml"), "json"); } catch { shown = source; }
  }

  async function copy(text: string, what: string) {
    try { await navigator.clipboard.writeText(text); setCopied(what); setTimeout(() => setCopied(""), 1500); } catch { setCopied(""); }
  }

  /** 붙여 넣은 글이 { 나 [ 로 시작하면 JSON, 아니면 YAML로 읽는다. */
  function convert(to: SpecFormat) {
    setOutput(null); setCheck(null);
    const text = input.trim();
    if (!text) { setCheck({ ok: false, text: "바꿀 내용을 먼저 붙여 넣어 주십시오." }); return; }
    const from: SpecFormat = /^[[{]/.test(text) ? "json" : "yaml";
    try {
      const value = parseSpecText(text, from);
      setOutput({ text: formatSpec(value, to), format: to });
      const problem = specProblem(value, examples[kind].connection);
      setCheck(problem ? { ok: false, text: `${examples[kind].label} 형식과 다른 곳이 있습니다. ${problem}` } : { ok: true, text: `${examples[kind].label} 형식에 맞습니다. 등록 화면에서 한 번 더 확인합니다.` });
    } catch (e) {
      setCheck({ ok: false, text: e instanceof Error ? e.message : "내용을 읽지 못했습니다." });
    }
  }

  const tab = (value: string, on: boolean, label: string, pick: () => void) =>
    <button type="button" key={value} className={`spec-guide-seg${on ? " on" : ""}`} aria-pressed={on} onClick={pick}>{label}</button>;

  return <dialog ref={dialog} className="confirm-dialog spec-guide-dialog" aria-labelledby={id} onClose={onClose}
    onClick={(e) => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
    <h2 id={id}>설정 파일 형식 안내</h2>
    <p>SlotAgent 형식으로 적은 파일만 올릴 수 있습니다. JSON과 YAML은 담는 내용이 같고 적는 모양만 다릅니다. 편한 쪽으로 적거나, 아래에서 서로 바꿔 쓰십시오.</p>

    <div className="spec-guide-row" role="group" aria-label="연결 방식">
      {tab("file", kind === "file", "설정 파일로 등록", () => { setKind("file"); setCheck(null); setOutput(null); })}
      {tab("runner", kind === "runner", "Runner로 연결", () => { setKind("runner"); setCheck(null); setOutput(null); })}
    </div>

    <section aria-labelledby={`${id}-ex`} className="spec-guide-block">
      <div className="spec-guide-head">
        <h3 id={`${id}-ex`}>가장 짧은 예시</h3>
        <div className="spec-guide-row" role="group" aria-label="예시 형식">
          {tab("yaml", format === "yaml", "YAML", () => setFormat("yaml"))}
          {tab("json", format === "json", "JSON", () => setFormat("json"))}
        </div>
      </div>
      {loadError ? <p className="confirm-error" role="alert">{loadError}</p>
        : <pre className="spec-guide-code" tabIndex={0} aria-label={`${examples[kind].label} ${format.toUpperCase()} 예시`}>{source === undefined ? "불러오는 중…" : shown}</pre>}
      <div className="spec-guide-row">
        <Button size="sm" variant="outline" type="button" disabled={!shown} onClick={() => void copy(shown, "example")}>{copied === "example" ? <Check size={14} /> : <Copy size={14} />} {copied === "example" ? "복사했습니다" : "복사"}</Button>
        <Button size="sm" variant="outline" type="button" disabled={!shown} onClick={() => save(shown, fileName(kind, format))}><Download size={14} /> {fileName(kind, format)} 받기</Button>
      </div>
      {format === "json" && <p className="small muted">YAML의 # 설명 줄은 JSON에 담을 수 없어 빠집니다. 칸 설명은 YAML 예시에서 보십시오.</p>}
      <h3 className="mt-4">꼭 바꿔야 하는 칸</h3>
      <dl className="spec-guide-fields">{examples[kind].fields.map(([field, copy]) => <div key={field}><dt><code>{field}</code></dt><dd>{copy}</dd></div>)}</dl>
    </section>

    <section aria-labelledby={`${id}-cv`} className="spec-guide-block">
      <h3 id={`${id}-cv`}>내 설정을 JSON ↔ YAML로 바꾸기</h3>
      <p className="small muted">붙여 넣은 내용은 이 브라우저 안에서만 바꾸고 어디에도 보내지 않습니다. API 키나 비밀번호는 넣지 마십시오.</p>
      <label htmlFor={`${id}-in`} className="sr-only">바꿀 설정 (JSON 또는 YAML)</label>
      <textarea id={`${id}-in`} className="spec-guide-input" value={input} spellCheck={false} maxLength={1024 * 1024}
        onChange={(e) => { setInput(e.target.value); setOutput(null); setCheck(null); }} placeholder={"name: 배포 도우미\nversion:\n  connection_type: " + examples[kind].connection + "\n  ..."} />
      <div className="spec-guide-row">
        <Button size="sm" type="button" onClick={() => convert("json")}>JSON으로 바꾸기</Button>
        <Button size="sm" type="button" onClick={() => convert("yaml")}>YAML로 바꾸기</Button>
      </div>
      {check && <p className={check.ok ? "spec-guide-ok" : "confirm-error"} role={check.ok ? "status" : "alert"}>{check.text}</p>}
      {output && <>
        <pre className="spec-guide-code" tabIndex={0} aria-label={`바꾼 ${output.format.toUpperCase()}`}>{output.text}</pre>
        <div className="spec-guide-row">
          <Button size="sm" variant="outline" type="button" onClick={() => void copy(output.text, "output")}>{copied === "output" ? <Check size={14} /> : <Copy size={14} />} {copied === "output" ? "복사했습니다" : "복사"}</Button>
          <Button size="sm" variant="outline" type="button" onClick={() => save(output.text, fileName(kind, output.format))}><Download size={14} /> 파일로 받기</Button>
          {onUse && kind === initialKind && check?.ok && <Button size="sm" type="button" onClick={() => { onUse(new File([output.text], fileName(kind, output.format))); dialog.current?.close(); }}>이 내용으로 올리기</Button>}
        </div>
      </>}
    </section>

    <div className="confirm-actions">
      <Button variant="outline" autoFocus type="button" onClick={() => dialog.current?.close()}>닫기</Button>
    </div>
  </dialog>;
}
