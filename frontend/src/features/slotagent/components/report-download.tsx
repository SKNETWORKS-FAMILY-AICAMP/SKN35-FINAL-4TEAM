"use client";

import { Download } from "lucide-react";
import { useState, type MouseEvent } from "react";
import { Button } from "@/components/ui/button";
import { examplePdfHref } from "../example-backend";

export function ReportDownload({ reportId, experimentId, variant, label, monthlyCalls }: { reportId: number; experimentId: number; variant?: "default" | "outline"; label?: string; monthlyCalls?: number | null }) {
  const query = monthlyCalls != null && Number.isSafeInteger(monthlyCalls) && monthlyCalls > 0 ? `?monthly_calls=${monthlyCalls}` : "";
  return <PdfDownload href={examplePdfHref(reportId) ?? `/api/reports/${reportId}/pdf${query}`} filename={`slotagent-report-${experimentId}.pdf`} variant={variant} label={label} />;
}

export function PdfDownload({ href, filename, label = "리포트 PDF 다운로드", variant = "default" }: { href: string; filename: string; label?: string; variant?: "default" | "outline" }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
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
        throw new Error(data?.message || `PDF를 가져오지 못했습니다. (${response.status})`);
      }
      if (!response.headers.get("Content-Type")?.toLowerCase().startsWith("application/pdf")) {
        throw new Error("PDF 응답을 받지 못했습니다. 로그인 상태를 확인해 주십시오.");
      }
      const pdf = await response.blob();
      if (pdf.size < 5 || await pdf.slice(0, 5).text() !== "%PDF-") {
        throw new Error("PDF 파일이 올바르지 않습니다.");
      }
      const url = URL.createObjectURL(pdf);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF를 내려받지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }
  return <div>
    <Button asChild variant={variant}>
      <a href={href} download={filename} onClick={download} aria-busy={busy}>
        <Download size={16} /> {busy ? "PDF 준비 중…" : label}
      </a>
    </Button>
    {error && <p role="alert">{error}</p>}
  </div>;
}
