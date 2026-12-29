// Monetary formatting is a view-only concern; keep API values, history and other metrics intact.
export function displayWon(value: string, explicitPlus = false): string {
  const numeric = Number(value.replaceAll(",", ""));
  if (!Number.isFinite(numeric)) return value;
  const rounded = Math.round(Math.abs(numeric));
  const sign = rounded === 0 ? "" : numeric < 0 ? "-" : explicitPlus ? "+" : "";
  return sign + rounded.toLocaleString("ko-KR");
}
export function formatWonText(text: string): string {
  const round = (amount: string) => displayWon(amount.replace("−", "-"), amount.startsWith("+"));
  return text
    // Both bounds have a won unit even when it is only written after the second.
    .replace(/([+−-]?[\d,]+\.\d+)(\s*[~～]\s*)([+−-]?[\d,]+(?:\.\d+)?)(\s*원)/g,
      (_, low: string, separator: string, high: string, unit: string) => round(low) + separator + round(high) + unit)
    .replace(/([+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d+)(\s*원)/g,
      (_, amount: string, unit: string) => round(amount) + unit);
}
