"use client";

import { Download } from "lucide-react";
import { useState, type MouseEvent } from "react";
import { Button } from "@/components/ui/button";

export function ReportDownload({ reportId, experimentId }: { reportId: number; experimentId: number }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const href = `/api/reports/${reportId}/pdf`;
  async function download(event: MouseEvent<HTMLAnchorElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      // Fetch through the same authenticated endpoint and keep the result page open.
      const response = await fetch(href, { credentials: "same-origin", cache: "no-store" });
      if (!response.ok) {
        const data = await response.json().catch(() => null);
        throw new Error(data?.message || `PDF를 가져오지 못했어요. (${response.status})`);
      }
      if (!response.headers.get("Content-Type")?.toLowerCase().startsWith("application/pdf")) {
        throw new Error("PDF 응답을 받지 못했어요. 로그인 상태를 확인해 주세요.");
      }
      const pdf = await response.blob();
      if (pdf.size < 5 || await pdf.slice(0, 5).text() !== "%PDF-") {
        throw new Error("PDF 파일이 올바르지 않아요.");
      }
      const url = URL.createObjectURL(pdf);
      const link = document.createElement("a");
      link.href = url;
      link.download = `slotagent-report-${experimentId}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF를 내려받지 못했어요.");
    } finally {
      setBusy(false);
    }
  }
  return <div>
    <Button asChild>
      <a href={href} download={`slotagent-report-${experimentId}.pdf`} onClick={download} aria-busy={busy}>
        <Download size={16} /> {busy ? "PDF 준비 중…" : "리포트 PDF 다운로드"}
      </a>
    </Button>
    {error && <p role="alert">{error}</p>}
  </div>;
}
