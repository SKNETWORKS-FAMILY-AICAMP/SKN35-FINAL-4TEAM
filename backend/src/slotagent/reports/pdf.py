"""Presentation-only PDF export of an already validated, saved report."""
import math
import re
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import KeepInFrame, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from slotagent.reports import FOLLOWUP_PREFIX
from slotagent.reports.presentation import VERDICT_DESCRIPTION, failure_label, metric_interpretation, trial_description

_FONT = "NotoSansKR"
_BOLD = "NotoSansKR-Bold"
_FONTS = Path(__file__).with_name("fonts")
pdfmetrics.registerFont(TTFont(_FONT, str(_FONTS / "NotoSansKR-Regular.ttf")))
pdfmetrics.registerFont(TTFont(_BOLD, str(_FONTS / "NotoSansKR-Bold.ttf")))
_VERDICT = {"adopt": "채택", "conditional": "조건부 채택", "hold": "판단 보류", "reject": "기각"}
_NAVY = colors.HexColor("#142A49")
_BLUE = colors.HexColor("#2563EB")
_GRAY = colors.HexColor("#64748B")
_MUTED = colors.HexColor("#52647A")
_BORDER = colors.HexColor("#DCE5EF")
_PALE = colors.HexColor("#F5F8FC")
_STATUS = {
    "adopt": ("#176D43", "#EAF6EF"), "conditional": ("#2563A9", "#EAF2FC"),
    "hold": ("#A26108", "#FFF4DC"), "reject": ("#B12632", "#FCEDEF"),
}
_MISSING = "산출 불가"


def _short(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _ratio(k, n):
    return k / n if k is not None and n is not None and n > 0 else None


def _percent(value):
    return _MISSING if value is None else f"{value:.1%}"


def _money(value):
    return _MISSING if value is None else f"{value:,.2f}원"


def _pp(text):
    match = re.fullmatch(r"([+-]?\d+(?:\.\d+)?)%p", str(text).replace("−", "-").strip())
    return float(match[1]) if match else None


def _ci_values(row):
    """Draw the same rounded values exposed by the existing web comparison projection."""
    if not row:
        return None
    match = re.fullmatch(r"(\d+(?:\.\d+)?%) \[([+-]?\d+(?:\.\d+)?)%p, ([+-]?\d+(?:\.\d+)?)%p\]",
                         row["interval"].replace("−", "-"))
    delta = _pp(row["change"])
    if not match or delta is None:
        return None
    lo, hi = float(match[2]), float(match[3])
    if not all(math.isfinite(x) for x in (lo, hi, delta)) or lo > hi:
        return None
    return match[1], lo, hi, delta


def _interval_chart(values, width):
    _, lo, hi, delta = values
    minimum = min(lo, delta, 0)
    maximum = max(hi, delta, 0)
    span = max(maximum - minimum, 1)
    minimum -= span * .08
    maximum += span * .08
    left, right = 36, width - 36

    def x(value):
        return left + (right - left) * (value - minimum) / (maximum - minimum)

    drawing = Drawing(width, 48)
    drawing.add(Rect(left, 16, right - left, 28, fillColor=colors.HexColor("#F0F3F8"), strokeColor=None))
    drawing.add(Rect(x(0), 16, right - x(0), 28, fillColor=colors.HexColor("#EAF1FE"), strokeColor=None))
    drawing.add(Line(x(lo), 30, x(hi), 30, strokeColor=_BLUE, strokeWidth=3))
    drawing.add(Line(x(0), 12, x(0), 47, strokeColor=_GRAY, strokeWidth=.7))
    for value in (lo, hi):
        drawing.add(Line(x(value), 24, x(value), 36, strokeColor=_BLUE, strokeWidth=1.5))
    labels = sorted(set((lo, delta, hi)))
    if all(x(b) - x(a) >= 52 for a, b in zip(labels, labels[1:], strict=False)):
        for value in labels:
            drawing.add(String(x(value), 2, f"{value:+.1f}%p", fontName=_FONT, fontSize=9,
                               fillColor=_MUTED, textAnchor="middle"))
    drawing.add(Circle(x(delta), 30, 4.5, fillColor=_BLUE, strokeColor=colors.white, strokeWidth=1))
    return drawing


def _bar(value, maximum, width, color):
    drawing = Drawing(width, 12)
    if value is not None and maximum and maximum > 0:
        drawing.add(Rect(0, 1, width, 10, rx=3, ry=3, fillColor=colors.HexColor("#E8EDF4"), strokeColor=None))
        if value > 0:
            drawing.add(Rect(0, 1, width * min(value / maximum, 1), 10, rx=3, ry=3, fillColor=color, strokeColor=None))
    return drawing


def render_report_pdf(report: dict, *, demo: bool = False, hide_unavailable_monthly: bool = False) -> bytes:
    content = report["content"]
    candidates = content.get("candidates", [])
    by_label = {c["label"]: c for c in candidates}
    pairs = content.get("comparison_table") or []
    if hide_unavailable_monthly:
        pairs = [{**pair, "rows": [row for row in pair["rows"]
                 if row["metric"] != "예상 월 비용" or row["change"] != _MISSING]} for pair in pairs]
    premises = content.get("premises") or []
    evidence = content["evidence"]
    risks = content.get("risks") or ["저장된 위험 요인이 없습니다. 안전성을 보증하지 않습니다."]
    detail = content.get("detail") or {}
    scope = detail.get("in_scope", {})
    counts = scope.get("by_candidate", {})
    sensitive = (any("HTTP MCP 포함" in p or "고객 실행 환경" in p for p in premises)
                 or any("격리 기록 미확인" in e["text"] for e in evidence))
    followups = [e for e in evidence if e["text"].startswith(FOLLOWUP_PREFIX)]
    caveats = content["caveats"]
    notes = ["채점 검증 완료" if caveats["grader_validated"] else "채점 검증 전"]
    if caveats["exploratory"]:
        notes.append("탐색적 결과")
    if caveats.get("cause_identifiable") is False:
        notes.append("원인 특정 불가")

    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title="SlotAgent 예시 결과" if demo else f"SlotAgent 실험 #{report['experiment_id']} 결과",
                            author="SlotAgent", invariant=1, leftMargin=36, rightMargin=36,
                            topMargin=60, bottomMargin=47)
    width = doc.width - 12
    body = ParagraphStyle("Body", fontName=_FONT, fontSize=10, leading=15, spaceAfter=3,
                          textColor=_NAVY, wordWrap="CJK")
    small = ParagraphStyle("Small", parent=body, fontSize=9, leading=13, textColor=_MUTED)
    heading = ParagraphStyle("Heading", parent=body, fontName=_BOLD, fontSize=14, leading=19, spaceBefore=8,
                             spaceAfter=4, keepWithNext=True)
    title = ParagraphStyle("Title", parent=body, fontName=_BOLD, fontSize=23, leading=32, spaceAfter=2)
    big = ParagraphStyle("KPI", parent=body, fontName=_BOLD, fontSize=21, leading=28, textColor=_BLUE)
    label_style = ParagraphStyle("Label", parent=small, fontName=_BOLD)
    white_style = ParagraphStyle("White", parent=label_style, textColor=colors.white)
    value_style = ParagraphStyle("Value", parent=body, fontName=_BOLD, alignment=2)
    warning_big = ParagraphStyle("WarningKPI", parent=big, textColor=colors.HexColor("#A26108"))
    story = []

    def p(value, style=body):
        return Paragraph(escape(str(value).replace("−", "-")), style)

    def add(value, style=body):
        story.append(p(value, style))

    def section(value):
        add(value, heading)

    def table(rows, fractions, *, header=False, fill=None, padding=6, border=True, rounded=False):
        t = Table(rows, colWidths=[width * f for f in fractions], repeatRows=int(header),
                  splitInRow=1, hAlign="LEFT", spaceAfter=6, cornerRadii=[6] * 4 if rounded else None)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("LEFTPADDING", (0, 0), (-1, -1), padding),
                 ("RIGHTPADDING", (0, 0), (-1, -1), padding),
                 ("TOPPADDING", (0, 0), (-1, -1), padding),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), padding)]
        if border and not header:
            style.append(("BOX", (0, 0), (-1, -1), .75, _BORDER))
        if header:
            style.append(("LINEBELOW", (0, 0), (-1, -1), .5, _BORDER))
        if header:
            style.extend([("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                          ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE])])
        elif fill:
            style.append(("BACKGROUND", (0, 0), (-1, -1), fill))
        t.setStyle(TableStyle(style))
        return t

    def panel(items, panel_width, *, fill=_PALE, border_color=_BORDER, padding=13, height=0, accent=None, vertical=None):
        result = Table([[items]], colWidths=[panel_width], minRowHeights=[height],
                       cornerRadii=[6] * 4, hAlign="LEFT", splitInRow=1)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"),
                 ("BACKGROUND", (0, 0), (-1, -1), fill), ("BOX", (0, 0), (-1, -1), .75, border_color),
                 ("LEFTPADDING", (0, 0), (-1, -1), padding), ("RIGHTPADDING", (0, 0), (-1, -1), padding),
                 ("TOPPADDING", (0, 0), (-1, -1), padding if vertical is None else vertical),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), padding if vertical is None else vertical)]
        if accent:
            style.append(("LINEBEFORE", (0, 0), (-1, -1), 4, accent))
        result.setStyle(TableStyle(style))
        return result

    def panel_grid(rows, *, height=71):
        gap = 13
        cell_width = (width - gap) / 2
        cells = [[panel(row[0], width if len(row) == 1 else cell_width, height=height, padding=13, vertical=7), "",
                  panel(row[1], cell_width, height=height, padding=13, vertical=7) if len(row) > 1 else ""] for row in rows]
        result = Table(cells, colWidths=[cell_width, gap, cell_width], hAlign="LEFT", spaceAfter=4)
        result.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                                    ("BOTTOMPADDING", (0, 0), (-1, -1), 9)]))
        for index, row in enumerate(rows):
            if len(row) == 1:
                result.setStyle(TableStyle([("SPAN", (0, index), (2, index))]))
        return result

    def card(label, value, detail_text, *, warning=False):
        return [p(label, label_style), p(value, warning_big if warning else big), p(_short(detail_text, 100), small)]

    def role_color(label):
        return _GRAY if by_label.get(label, {}).get("role") == "baseline" else _BLUE

    def role_style(label):
        return ParagraphStyle("RoleLabel", parent=label_style, textColor=role_color(label))

    def scope_rates(label):
        c = counts.get(label, {})
        return _ratio(c.get("k_common"), c.get("n_common")), _ratio(c.get("out_of_scope"), c.get("n_all"))

    def scope_text(label):
        c = counts.get(label, {})
        common, outside = scope_rates(label)
        common_text = "표시 제한" if sensitive else (
            f"{c['k_common']}/{c['n_common']} ({_percent(common)})" if common is not None else _MISSING)
        outside_text = f"{c['out_of_scope']}/{c['n_all']} ({_percent(outside)})" if outside is not None else _MISSING
        return f"범위 밖 {outside_text} · 공통 범위 {common_text}"

    def metric_row(pair, metric):
        return next((r for r in pair.get("rows", []) if r["metric"] == metric), None)

    # PAGE 1: one bounded executive summary. For multiple comparisons the card
    # explicitly identifies the first saved pair; every pair appears in detail.
    pair = pairs[0] if pairs else {}
    base = pair.get("baseline_label")
    challenger = pair.get("candidate_label")
    if not pairs and len(candidates) == 2:
        base = next((c["label"] for c in candidates if c["role"] == "baseline"), None)
        challenger = next((c["label"] for c in candidates if c["role"] != "baseline"), None)
    success = metric_row(pair, "성공률")
    hidden = sensitive or bool(success and success["change"] == "표시 제한")
    a, b = by_label.get(base, {}), by_label.get(challenger, {})
    ac, bc = a.get("monthly_cost_krw"), b.get("monthly_cost_krw")
    change = bc - ac if ac is not None and bc is not None else None
    show_monthly_summary = change is not None or not hide_unavailable_monthly
    cost_pct = abs(change / ac) if change is not None and ac else None
    ca, _ = scope_rates(base)
    cb, outside = scope_rates(challenger)
    common_delta = (cb - ca) * 100 if ca is not None and cb is not None and not hidden else None
    assumption = next((v for v in premises if v.startswith(("예상 월 비용", "월 비용", "월 호출 수 미입력"))), None)

    add("에이전트 구성 비교 분석", title)
    multi_pair = len(pairs) > 1
    add("종합 결과 요약" + (f" | 기준 {_short(base, 20)} vs 후보 {_short(challenger, 20)}"
                              if pair and not multi_pair else ""), small)
    story.append(Spacer(1, 10))
    status_color, status_fill = map(colors.HexColor, _STATUS[content["verdict"]])
    status_style = ParagraphStyle("Verdict", parent=big, textColor=status_color, fontSize=23, leading=31)
    status_label = ParagraphStyle("VerdictLabel", parent=label_style, textColor=status_color)
    story.append(panel([p(("실험 전체 종합 판정" if multi_pair else "종합 판정") + " · " + " · ".join(notes), status_label),
                        p(_VERDICT[content["verdict"]], status_style),
                        p(VERDICT_DESCRIPTION[content["verdict"]], small), p(_short(content["headline"], 150))],
                       width, fill=status_fill, border_color=colors.HexColor("#EAD39B") if content["verdict"] == "hold" else status_color,
                       height=118, accent=colors.HexColor("#D79C26") if content["verdict"] == "hold" else status_color))
    story.append(Spacer(1, 8 if multi_pair else 12))
    if multi_pair:
        section("후보별 판정")
        # Display each saved comparison verdict, never infer it from the experiment verdict.
        for start in range(0, len(pairs), 2):
            items = pairs[start:start + 2]
            cells = []
            for item in items:
                color = colors.HexColor(_STATUS[item["verdict"]][0])
                style = ParagraphStyle("PairVerdict", parent=label_style, textColor=color)
                row = metric_row(item, "성공률")
                delta = "표시 제한" if sensitive else row["change"] if row else _MISSING
                cells.append([p(f"{item['baseline_label']} vs {item['candidate_label']} · {_VERDICT[item['verdict']]}", style),
                              p(VERDICT_DESCRIPTION[item["verdict"]], small),
                              p(f"전체 성공률 차이: {delta}", small)])
            summary = table([cells], [1 / len(items)] * len(items), padding=5)
            summary.setStyle(TableStyle([("BACKGROUND", (i, 0), (i, 0),
                                          colors.HexColor(_STATUS[item["verdict"]][1]))
                                         for i, item in enumerate(items)]))
            story.append(summary)
        add(f"아래 지표는 첫 비교 쌍: 기준 {_short(base, 20)} vs 후보 {_short(challenger, 20)} · "
            f"{_VERDICT[pair['verdict']]} (전체 {len(pairs)}건 상세는 다음 페이지)", label_style)
    success_value = ("표시 제한" if hidden else success["change"] if success else _MISSING)
    cost_label = "예상 월 비용 절감" if change is not None and change < 0 else "예상 월 비용 증가" if change is not None and change > 0 else "예상 월 비용 변화"
    cost_value = _percent(cost_pct) if cost_pct is not None else (_MISSING if change is None else _money(abs(change)))
    common_value = "표시 제한" if hidden else f"{common_delta:+.1f}%p" if common_delta is not None else _MISSING
    scope_value = _percent(outside)
    summary_cards = [card("전체 성공률 차이", success_value,
              f"{base} {success['baseline']} → {challenger} {success['candidate']}" if success and not hidden else "저장 비교값 없음 또는 표시 제한")]
    if show_monthly_summary:
        summary_cards.append(card(cost_label, cost_value, f"월 기준 대비 {change:+,.2f}원 (추정)" if change is not None else "저장된 월 비용 없음"))
    story.append(panel_grid([
        summary_cards,
        [card("공통 범위 성공률 차이", common_value,
              f"{base} {_percent(ca)} → {challenger} {_percent(cb)}" if not hidden and ca is not None and cb is not None else "공통 범위 집계 없음 또는 표시 제한"),
         card(f"후보 {_short(challenger, 16) if challenger else ''} 범위 밖 비율", scope_value,
              scope_text(challenger).split(" · ")[0] if challenger else "저장된 후보 집계 없음", warning=outside is not None and outside > 0)],
    ]))
    section("근거 수치 (신뢰구간 포함)")
    values = _ci_values(success) if not hidden else None
    if values:
        level, lo, hi, delta = values
        add(f"{level} 신뢰구간 | {challenger} - {base} · {success['interval']}", small)
        story.append(_interval_chart(values, width))
        if lo <= 0 <= hi:
            add("신뢰구간이 0을 포함합니다. 저장된 판정과 함께 해석하세요.", small)
    else:
        add("성공률 · 표시 제한" if hidden else "성공률 신뢰구간: 산출 불가 (구조화된 비교 구간 없음)", small)
        if not hidden and not pair:
            legacy = next((e["text"] for e in evidence if "comparison_id" in e
                           and ("신뢰구간" in e["text"] or "% 구간" in e["text"])), None)
            if legacy:
                add(_short(legacy, 140), small)
    if show_monthly_summary:
        section("월 비용 영향 (예상)")
        maximum = max((v for v in (ac, bc) if v is not None), default=0)
        cost_rows = [[p(f"{'기준' if label == base else '후보'} {label}", label_style), _bar(value, maximum, width * .59 - 12, role_color(label)), p(_money(value), value_style)]
                     for label, value in ((base, ac), (challenger, bc)) if label]
        if cost_rows:
            story.append(table(cost_rows, [.17, .59, .24], padding=3, border=False))
        else:
            add("저장된 후보별 비교 비용 없음", small)
        add(_short(assumption, 150) if assumption else "월 호출량 가정: 저장된 정보 없음 · 실제 청구액 아님", small)
    section("실험 전체 위험 요인" if multi_pair else "위험 요인")
    prioritized = sorted(risks, key=lambda v: 0 if "금지 행동 기록" in v else 1)
    story.append(panel([p(f"{i:02d}  {_short(risk, 100)}", body)
                        for i, risk in enumerate(prioritized[:3], 1)], width, padding=9))
    if len(risks) > 3:
        add(f"전체 {len(risks)}개 위험 항목 중 3개 요약 · 상세 참조", small)
    section("평가 전제 (평가팩 · 표본 · 버전)")
    pack = next((v for v in premises if v.startswith("평가팩")), None)
    model = next((v for v in premises if v.startswith("잠긴 모델 구성")), None)
    add(_short(pack, 145) if pack else "평가팩 / 채점기 버전 / 반복 횟수: 저장된 정보 없음", small)
    if pack and "채점기" not in pack:
        add("채점기 버전·반복 횟수: 저장된 정보 없음", small)
    add(_short(model, 130) if model else "잠긴 모델 구성: 저장된 정보 없음", small)
    sample = " · ".join(f"{_short(c['label'], 12)} {c['success']['n']}시행" for c in candidates[:3]
                        if c.get("success") and c["success"].get("n") is not None)
    add(f"표본 (후보별 집계): {sample}" if sample else "표본: 저장된 집계 없음", small)
    missing = [f"{row['metric']} ({row['note']})" for row in pair.get("rows", []) if row["change"] == _MISSING]
    missing.extend(f"{row['metric']} 신뢰구간" for row in pair.get("rows", [])
                   if row["change"] != _MISSING and row["interval"] == _MISSING)
    add("미측정 항목: " + (_short(" · ".join(missing), 170) if missing else
                             "저장 비교표 기준 없음" if pair else "저장 비교표 없음"), small)
    if sensitive:
        add("성공률 표시 제한: 기존 평가 환경 또는 격리 기록 기준 · 제외 근거는 상세 참조.", small)
    add("해당 실험 조건의 관측값이며 실제 운영 안전성을 보증하지 않습니다.", small)

    story = [KeepInFrame(width, doc.height - 12, story, mode="shrink"), PageBreak()]
    # PAGE 2+: all pairs and all existing detailed observations.
    add("후보별 상세 비교", title)
    add("측정값 및 업무 범위별 성공률", small)
    for i in range(0, len(candidates), 2):
        cells = [[p(f"{c['label']} | {'기준 구성' if c['role'] == 'baseline' else '후보 구성'}", role_style(c["label"])),
                  p(c["name"])] for c in candidates[i:i + 2]]
        story.append(table([cells], [1 / len(cells)] * len(cells), fill=_PALE, padding=10, rounded=True))
    section("후보별 통합 비교표")
    for item in pairs:
        base_label, candidate_label = item["baseline_label"], item["candidate_label"]
        add(f"{base_label} → {candidate_label} · {_VERDICT[item['verdict']]}", heading)
        add(VERDICT_DESCRIPTION[item["verdict"]], small)
        rows = [[p(v, white_style) for v in ("지표", f"기준 {base_label}", f"후보 {candidate_label}", "차이", "신뢰구간", "근거 / 조건")]]
        for row in item["rows"]:
            values = [row[k] for k in ("metric", "baseline", "candidate", "change", "interval", "note")]
            if sensitive and row["metric"] == "성공률":
                values[1:5] = ["표시 제한"] * 4
            rows.append([p(v, small) for v in values])
        story.append(table(rows, [.16, .12, .12, .12, .21, .27], header=True, padding=6))
    if not pairs:
        add("저장된 통합 비교표 없음 · 비교 근거는 후속 페이지 참조")
    add("기준 대비 차이 = 후보 - 기준. 비교 가능 문항에 한하며 순위표가 아닙니다.", small)
    cost_candidates = [c for c in candidates if not hide_unavailable_monthly or c.get("monthly_cost_krw") is not None]
    show_cost_detail = (len(pairs) != 1 or len(candidates) != 2 or not metric_row(pair, "예상 월 비용")) and bool(cost_candidates)
    if show_cost_detail:
        section("후보별 월 비용 상세")
    baseline_cost = next((c.get("monthly_cost_krw") for c in candidates if c["role"] == "baseline"), None)
    for candidate in cost_candidates:
        value = candidate.get("monthly_cost_krw")
        delta = f" (기준 대비 {value - baseline_cost:+,.2f}원)" if value is not None and baseline_cost is not None and candidate["role"] != "baseline" else ""
        if show_cost_detail:
            add(f"{candidate['label']} · {_money(value)}{delta}", small)

    section("문항 유형별 결과")
    template_rows = []
    previous_template = None
    for row in sorted(detail.get("by_template", []), key=lambda v: (v["template_code"], v["label"])):
        rate = _ratio(row.get("k"), row.get("n")) if not sensitive else None
        result = "정답 집계 표시 제한" if sensitive else f"정답 {row['k']}/{row['n']} ({_percent(rate)})"
        outside = f"{row['out_of_scope']}건" if row.get("out_of_scope") is not None else _MISSING
        if row["template_code"] != previous_template:
            template_rows.append([p(row["template_code"], label_style), "", ""])
            previous_template = row["template_code"]
        template_rows.append([p(row["label"], role_style(row["label"])),
                              _bar(rate, 1, width * .48 - 12, role_color(row["label"])),
                              p(f"{result} · 범위 밖 {outside}", small)])
    if template_rows:
        story.append(table(template_rows, [.19, .48, .33], padding=3, border=False))
    else:
        add("저장된 문항 유형별 결과 없음", small)
    section("범위 밖 비율 및 공통 범위 성공률")
    if counts:
        scope_cards = [[p(label, role_style(label)), *[p(value) for value in scope_text(label).split(" · ")]]
                       for label in counts]
        for i in range(0, len(scope_cards), 2):
            cards = scope_cards[i:i + 2]
            if len(cards) == 2:
                story.append(panel_grid([cards], height=68))
            else:
                story.append(panel(cards[0], width, padding=10))
        add(f"공통 범위 문항 유형 {scope.get('common_templates', _MISSING)}개 · 채점 완료 시행 집계(정식 쌍 비교 판정과 구분)", small)
    else:
        add("저장된 업무 범위 집계 없음", small)
    for comparison in detail.get("pilot_comparisons", []):
        if comparison["groups"] and not sensitive:
            section(f"보조 보고 단위별 성공률 · 비교 #{comparison['comparison_id']}")
            for group in comparison["groups"]:
                add(f"{group['dimension']} · {group['label']} · {group['tasks']}문항 · 기준 {group['baseline_rate']:.1%} · 후보 {group['candidate_rate']:.1%}", small)
    section("도구 실행 시간 및 호출 횟수")
    tools = detail.get("tool_time_top", [])
    if tools:
        rows = []
        for row in tools:
            duration = row.get("median_sec")
            duration_text = f"{duration:.3f}초" if duration is not None else _MISSING
            rows.append([p(f"{row['label']} · {row['tool']}", small),
                         p(f"{row['calls']}회 · 중앙값 {duration_text}", small)])
        story.append(table(rows, [.57, .43], padding=3, border=False))
    else:
        add("저장된 도구 실행 기록 없음", small)

    # PAGE 3+: source evidence, follow-up and full premise/risk records.
    story.append(PageBreak())
    add("실패 분석 및 후속 조치", title)
    add("관측된 실패와 결과 해석 시 유의사항", small)
    if pairs:
        section("성능 차이 해석")
        for item in pairs:
            add(f"{item['baseline_label']} → {item['candidate_label']}", label_style)
            unavailable = []
            for row in item["rows"]:
                if row["change"] == "산출 불가":
                    unavailable.append(row["metric"])
                else:
                    add(metric_interpretation(row, sensitive), small)
            if unavailable:
                add(f"{', '.join(unavailable)}: 저장된 비교값이 없어 해석할 수 없습니다.", small)
    section("주요 실패 근거")
    trial_entries = [entry for entry in evidence if "trial_id" in entry]
    if not trial_entries:
        add("저장된 개별 풀이 근거 없음", small)
    for entry in trial_entries:
        description, action = trial_description(entry["text"])
        story.append(panel([p(f"대표 시행 #{entry['trial_id']}", label_style), p(description),
                            p(f"확인할 내용: {action}", small)], width, padding=9))
    for label, count in counts.items():
        if by_label.get(label, {}).get("role") != "baseline" and (count.get("out_of_scope") or 0) > 0:
            story.append(Spacer(1, 9))
            story.append(panel([p("업무 범위 확인 필요", ParagraphStyle("WarningLabel", parent=label_style,
                                                                            textColor=colors.HexColor("#A26108"))),
                                p(f"후보 {label}의 범위 밖 관측: {count['out_of_scope']}건")], width,
                               fill=colors.HexColor("#FFF4DC"), border_color=colors.HexColor("#EAD39B"), height=54))
    section("비교·풀이 근거")
    for entry in evidence:
        if "trial_id" in entry:
            continue
        ref = f"비교 #{entry['comparison_id']}" if "comparison_id" in entry else f"풀이 #{entry['trial_id']}"
        value = entry["text"]
        if sensitive and "comparison_id" in entry and not value.startswith(FOLLOWUP_PREFIX):
            if "%p" in value or "성공률" in value or "정답률" in value:
                parts = [part for part in value.split(" · ") if "%" not in part and "성공률" not in part and "정답률" not in part]
                value = "성공률 비교 수치 표시 제한" + (" · " + " · ".join(parts) if parts else "")
        add(f"{ref} · {value}")
    section("첫 실패 유형")
    failures = [(label, kind, count) for label, groups in detail.get("fail_types", {}).items() for kind, count in groups.items()]
    if failures:
        total = sum(count for _, _, count in failures)
        rows = [[p(f"{label} · {failure_label(kind)[0]}", small), _bar(count, total, width * .47 - 20, role_color(label)),
                 p(f"{count}건 ({count / total:.1%})" if total else f"{count}건", small)]
                for label, kind, count in failures]
        story.append(table(rows, [.29, .47, .24], padding=9, fill=_PALE, rounded=True))
        add("저장된 첫 실패 유형의 전체 건수 대비 비율입니다.", small)
    else:
        add("기록된 첫 실패 유형 없음")
    section("추가 필요 유형 수/비용 (판단 보류)")
    if followups:
        for entry in followups:
            value = entry["text"].removeprefix(FOLLOWUP_PREFIX + " · ")
            story.append(table([[[p(f"비교 #{entry['comparison_id']}", small), p(value)]]], [1], fill=_PALE))
    else:
        if content["verdict"] == "hold":
            story.append(table([[[p("추가 필요 문항 유형 수", small), p("저장된 추가 필요량 없음", heading)],
                                 [p("추가 예상 비용", small), p("산출 불가", heading)]]], [.5, .5], fill=_PALE, padding=12, rounded=True))
        else:
            add("판단 보류 후속 계획 없음")
    section("추가 확인 항목")
    add("저장된 평가 전제와 실패 근거를 확인하세요. 별도의 자동 권고를 생성하지 않았습니다.", small)
    section("결과 해석 시 유의사항")
    add(" · ".join(notes), small)
    for note in premises or ["저장된 평가 전제 없음"]:
        add(note, small)
    section("위험 요인")
    for risk in risks:
        add(risk, small)

    def footer(canvas, _):
        canvas.setFillColor(_BLUE)
        canvas.rect(0, A4[1] - 7, A4[0], 7, fill=1, stroke=0)
        canvas.setStrokeColor(_BORDER)
        canvas.line(42, A4[1] - 52, A4[0] - 42, A4[1] - 52)
        canvas.line(42, 46, A4[0] - 42, 46)
        canvas.setFillColor(_NAVY)
        canvas.setFont(_BOLD, 17)
        canvas.drawString(42, A4[1] - 40, "SlotAgent")
        canvas.setFillColor(_MUTED)
        canvas.setFont(_FONT, 9)
        canvas.drawRightString(A4[0] - 42, A4[1] - 39, "예시 데이터 · 실제 실험 아님" if demo else f"실험 #{report['experiment_id']} · 평가 리포트")
        canvas.drawString(42, 26, "SlotAgent | 예시 리포트" if demo else f"SlotAgent | 리포트 #{report['report_id']}")


    class PageCountCanvas(Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                self.setFillColor(_MUTED)
                self.setFont(_FONT, 9)
                self.drawRightString(A4[0] - 42, 26, f"{self.getPageNumber()} / {total}")
                super().showPage()
            super().save()

    doc.build(story, onFirstPage=footer, onLaterPages=footer, canvasmaker=PageCountCanvas)
    return buffer.getvalue()
