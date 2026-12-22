import type { ReportResponse } from "@/types/contracts";

export function ReportInterpretation({ interpretation }: {
  interpretation: NonNullable<ReportResponse["interpretation"]>;
}) {
  return (
    <section className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-700 dark:bg-slate-900"
      aria-labelledby="report-interpretation-title">
      <h2 id="report-interpretation-title">종합 결과 해석</h2>
      <p className="font-semibold">{interpretation.summary}</p>
      {interpretation.decision_reason && <p>판정 근거: {interpretation.decision_reason}</p>}
      {interpretation.pairs.map((pair) => (
        <div key={JSON.stringify([pair.baseline_label, pair.candidate_label])}
          className="mt-3 rounded-md border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-800">
          <h3>{pair.baseline_label} → {pair.candidate_label} · {pair.decision}</h3>
          <p>{pair.guidance}</p>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {pair.observations.map((observation, index) => <li key={index}>{observation}</li>)}
          </ul>
          <p className="text-sm">{pair.uncertainty}</p>
          {pair.hold_reason && <p className="text-sm">보류 사유: {pair.hold_reason}</p>}
          {pair.followup.length > 0 && <>
            <h4 className="mt-3 font-semibold">후속 확인 사항</h4>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {pair.followup.map((followup, index) => <li key={index}>{followup}</li>)}
            </ul>
          </>}
          {pair.comparison_ids.length > 0 && <p className="text-sm text-slate-600 dark:text-slate-300">
            비교 근거: {pair.comparison_ids.map((id) => `#${id}`).join(" · ")}
          </p>}
        </div>
      ))}
      {interpretation.cautions.length > 0 && <div className="mt-3">
        <h3 className="font-semibold">결과 해석 시 유의사항</h3>
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {interpretation.cautions.map((caution, index) => <li key={index}>{caution}</li>)}
        </ul>
      </div>}
    </section>
  );
}
