"""PDF export of an already validated, saved report."""
import re
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepInFrame, PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

from slotagent.reports import FOLLOWUP_PREFIX
from slotagent.reports.pdf_charts import bars, failure_donut
from slotagent.reports.pdf_theme import (
    BAR,
    BLUE,
    LABEL,
    LINE,
    MUTED,
    NAVY,
    PALE,
    HeaderBand,
    RoundedLabel,
)

_FONT = "NanumGothic"
pdfmetrics.registerFont(TTFont(_FONT, str(Path(__file__).with_name("fonts") / "NanumGothic-Regular.ttf")))
_VERDICT = {"adopt": "채택", "conditional": "조건부 채택", "hold": "판단 보류", "reject": "기각"}
_BLUE, _NAVY, _PALE = BLUE, NAVY, PALE


def _short(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _cost_lines(candidates, *, summary=False):
    baseline = next((c.get("monthly_cost_krw") for c in candidates if c["role"] == "baseline"), None)
    for candidate in candidates:
        cost = candidate.get("monthly_cost_krw")
        value = "산출 불가" if cost is None else f"{cost:,.2f}원"
        if cost is not None and baseline is not None and candidate["role"] != "baseline":
            value += f" (기준 대비 {cost - baseline:+,.2f}원)"
        name = _short(candidate["name"], 16) if summary else candidate["name"]
        yield f"{candidate['label']} · {name} · {value}"


def _cost_chart(candidates):
    measured = [(c["label"], c["monthly_cost_krw"]) for c in candidates if c.get("monthly_cost_krw") is not None]
    if len(measured) < 2 or max(v for _, v in measured) <= 0:
        return None
    measured = measured[:3]
    scale = max(v for _, v in measured)
    chart = Drawing(188, 15 * len(measured) + 5)
    for i, (label, value) in enumerate(measured):
        y = 15 * (len(measured) - i - 1) + 2
        chart.add(String(1, y + 2, label, fontName=_FONT, fontSize=8, fillColor=_NAVY))
        chart.add(Rect(41, y, 140, 9, strokeColor=None, fillColor=colors.HexColor("#D6E8F2")))
        chart.add(Rect(41, y, 140 * value / scale, 9, strokeColor=None, fillColor=_BLUE))
    return chart


def render_report_pdf(report: dict) -> bytes:
    content = report["content"]
    title = f"SlotAgent 실험 #{report['experiment_id']} 결과"
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, author="SlotAgent", invariant=1,
                            leftMargin=22, rightMargin=22, topMargin=18, bottomMargin=20)
    width = doc.width - 12  # default Platypus frame inset: visible margins approximately 28pt
    body = ParagraphStyle("Body", fontName=_FONT, fontSize=8.3, leading=12, spaceAfter=3,
                          textColor=NAVY, wordWrap="CJK")
    heading = ParagraphStyle("Heading", parent=body, fontSize=11, leading=14, spaceAfter=0, textColor=NAVY)
    cover = ParagraphStyle("Title", parent=body, fontSize=21, leading=26, spaceAfter=0, textColor=NAVY)
    compact = ParagraphStyle("Compact", parent=body, fontSize=8, leading=11.5, spaceAfter=2)
    subtitle = ParagraphStyle("Subtitle", parent=compact, fontSize=8, textColor=MUTED)
    small_heading = ParagraphStyle("SmallHeading", parent=compact, fontSize=8, leading=11,
                                   spaceAfter=0, textColor=colors.HexColor("#2f5fb3"))
    chart_text = ParagraphStyle("ChartText", parent=compact, fontSize=7, leading=9.3, textColor=MUTED)
    story = []

    def paragraph(text, style=body):
        return Paragraph(escape(text.replace("\u2212", "-")), style)

    def add(text, style=body):
        if style is heading:
            bar = RoundedLabel(paragraph(text, heading), fill=BAR, padding=4)
            bar.spaceBefore = 5
            bar.spaceAfter = 3
            story.append(bar)
        else:
            story.append(paragraph(text, style))

    def chart_rows(rows):
        chart = bars(rows, lambda text: paragraph(text, chart_text), width)
        if chart is not None:
            story.append(chart)

    caveats = content["caveats"]
    notes = ["채점 검증 완료" if caveats["grader_validated"] else "채점 검증 전"]
    if caveats["exploratory"]:
        notes.append("탐색적 결과")
    if caveats.get("cause_identifiable") is False:
        notes.append("원인 특정 불가")
    story.append(HeaderBand(paragraph(title, cover), paragraph(f"실험 분석 리포트  |  REPORT #{report['report_id']}", subtitle),
                            [f"판정 · {_VERDICT[content['verdict']]}", *notes]))

    candidates = content.get("candidates", [])
    premises = content.get("premises") or []
    risks = content.get("risks") or ["저장된 위험 요인이 없습니다. 안전성을 보증하지 않습니다."]
    followups = [e["text"] for e in content["evidence"] if e["text"].startswith(FOLLOWUP_PREFIX)]
    customer_data = any("HTTP MCP 포함" in p or "고객 실행 환경" in p for p in premises)
    sensitive = customer_data or any("격리 기록 미확인" in e["text"] for e in content["evidence"])

    # Bounded first-page summary; all original records remain in the detail pages.
    summary_style = ParagraphStyle("ExecutiveBody", parent=body, fontSize=10, leading=14, spaceAfter=3)

    def summary_line(value, limit=130):
        add(_short(value, limit), summary_style)

    add("종합 판정", heading)
    summary_line(f"{_VERDICT[content['verdict']]} · {content['headline']}", 150)
    summary_line(" · ".join(notes))

    add("평가 전제 (평가팩 · 표본 · 버전)", heading)
    pack = next((p for p in premises if p.startswith("평가팩")), None)
    models = next((p for p in premises if p.startswith("잠긴 모델 구성")), None)
    summary_line(pack or "평가팩 / 채점기 버전 / 반복 횟수: 저장된 정보 없음", 150)
    if pack and "채점기" not in pack:
        summary_line("채점기 버전·반복 횟수: 저장된 정보 없음")
    summary_line(models or "잠긴 모델 구성: 저장된 정보 없음", 145)
    sample = " · ".join(f"{_short(c['label'], 16)} {c['success']['n']}시행"
                         for c in candidates[:3] if c.get("success") and "n" in c["success"])
    summary_line(f"표본 (후보별 집계): {sample}" if sample else "표본: 저장된 집계 없음")
    if sensitive:
        summary_line("고객 자료 또는 격리 미확인: 성공률 비교 해석 제한. 상세 전제 참조.")

    add("근거 수치 (신뢰구간 포함)", heading)
    pairs = content.get("comparison_table") or []
    if pairs:
        for pair in pairs[:2]:
            label = f"{_short(pair['baseline_label'], 18)} → {_short(pair['candidate_label'], 18)}"
            primary = next((row for row in pair["rows"] if row["metric"] == "성공률"), None)
            scope = re.search(r"포함 \d+문항 / \d+유형", primary["note"]) if primary else None
            summary_line(f"{label} · {_VERDICT[pair['verdict']]}" + (f" · {scope.group()}" if scope else ""))
            for row in pair["rows"]:
                if row["metric"] == "예상 월 비용":
                    continue
                if row["metric"] == "성공률" and sensitive:
                    summary_line("성공률 · 표시 제한")
                    continue
                add(f"{row['metric']} · {row['baseline']} → {row['candidate']} · 차이 {row['change']} · "
                    f"신뢰구간 {row['interval']}", summary_style)
        if len(pairs) > 2:
            summary_line(f"전체 {len(pairs)}건 중 2건 요약 · 전체 비교는 상세 참조")
    else:
        # Older reports have text evidence rather than the structured projection.
        comparisons = [e["text"] for e in content["evidence"] if "comparison_id" in e
                       and ("신뢰구간" in e["text"] or "% 구간" in e["text"])
                       and not e["text"].startswith(FOLLOWUP_PREFIX)]
        if sensitive:
            summary_line("성공률 근거 수치 표시 제한 · 상세 전제 참조")
        else:
            for value in comparisons[:2]:
                ci = re.search(r"\d+(?:\.\d+)?% 신뢰구간 \[[^\]]+\]%p|신뢰구간 산출 불가", value)
                primary = value.split(" · ")[0]
                summary_line(_short(primary, 75) + (f" · {ci.group()}" if ci else ""), 145)
            if not comparisons:
                summary_line("비교 수치 및 신뢰구간: 저장된 정보 없음")

    add("월 비용 영향 (예상)", heading)
    for line in list(_cost_lines(candidates[:3], summary=True)) or ["저장된 후보 비용 정보 없음"]:
        summary_line(line)
    assumption = next((p for p in premises if p.startswith(("예상 월 비용", "월 비용", "월 호출 수 미입력"))), None)
    summary_line(assumption or "월 호출량 가정: 저장된 정보 없음 · 실제 청구액 아님", 150)
    if assumption and "실제 청구액" not in assumption:
        summary_line("예상 비용이며 실제 청구액이 아닙니다.")
    if len(candidates) > 3:
        summary_line(f"전체 {len(candidates)}개 후보 비용은 상세 참조")

    add("위험 요인", heading)
    # Confirmed prohibited actions take precedence over less severe diagnostics.
    prioritized = sorted(risks, key=lambda v: 0 if "금지 행동 기록" in v else 1)
    for risk in prioritized[:3]:
        summary_line(risk, 125)
    if len(risks) > 3:
        summary_line(f"전체 {len(risks)}개 위험 항목 중 3개 요약 · 상세 참조")
    summary_line("해당 실험 조건의 관측값이며 실제 운영 안전성을 보증하지 않습니다.")

    # Do not let detail tables/charts spill into the executive summary.
    story = [KeepInFrame(width, doc.height - 12, story, mode="shrink"), PageBreak()]
    add("상세 분석", heading)
    if followups:
        add("추가 필요 유형 수/비용 (판단 보류)", heading)
        for followup in followups:
            add(followup.removeprefix(FOLLOWUP_PREFIX + " · "))
    else:
        add("추가 필요 유형 수/비용 (판단 보류)", heading)
        add("저장된 추가 필요량 없음" if content["verdict"] == "hold" else "판단 보류 후속 계획 없음")

    table_story = []
    if content.get("comparison_table"):
        table_story.append(RoundedLabel(paragraph("후보별 통합 비교표", heading), padding=4))
        table_story.append(paragraph("기준 대비 차이 = 후보 − 기준. 각 쌍의 비교 가능 문항에 한하며 순위표가 아닙니다.", compact))
        for pair in content["comparison_table"]:
            table_story.append(RoundedLabel(paragraph(f"{pair['baseline_label']} → {pair['candidate_label']} · {_VERDICT[pair['verdict']]}", small_heading), fill=LABEL, padding=3))
            header = ["지표", f"기준 {pair['baseline_label']}", f"후보 {pair['candidate_label']}", "차이", "신뢰구간", "근거 / 조건"]
            cells = [header] + [[row[key] for key in ("metric", "baseline", "candidate", "change", "interval", "note")]
                                for row in pair["rows"]]
            grid = Table([[paragraph(value, compact) for value in row] for row in cells],
                         colWidths=[width * x for x in (.15, .12, .12, .12, .21, .28)], repeatRows=1, splitInRow=1)
            grid.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#C8E3F2")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#C1D5E0")),
                ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]))
            table_story.append(grid)
    story.extend(table_story)
    add("평가 전제 및 해석 한계", heading)
    for note in premises or ["저장된 평가 전제 없음"]:
        add(note)
    add("후보별 월 비용 상세", heading)
    for item in _cost_lines(candidates):
        add(item)
    chart = _cost_chart(candidates)
    if chart:
        story.append(chart)
    add("비교·풀이 근거", heading)
    for entry in content["evidence"]:
        reference = (f"비교 #{entry['comparison_id']}" if "comparison_id" in entry
                     else f"풀이 #{entry['trial_id']}")
        add(f"{reference} · {entry['text']}")

    if (detail := content.get("detail")) is not None:
        scope = detail.get("in_scope", {})
        if scope.get("by_candidate"):
            add("범위 밖 비율 및 공통 범위 성공률", heading)
            add("채점 완료 시행 집계(정식 쌍 비교 판정과 구분)")
            for label, counts in scope["by_candidate"].items():
                outside = f"{counts['out_of_scope']}/{counts['n_all']}건 ({counts['out_of_scope']/counts['n_all']:.1%})" if counts["n_all"] else "산출 불가"
                common = f"{counts['k_common']}/{counts['n_common']}건 ({counts['k_common']/counts['n_common']:.1%})" if counts["n_common"] and not sensitive else "표시 제한 또는 산출 불가"
                add(f"{label} · 범위 밖 {outside} · 공통 범위 성공률 {common}")
        if detail["by_template"]:
            add("문항 유형별 결과", heading)
            add(f"공통 범위 문항 유형 {detail['in_scope']['common_templates']}개")
            for row in detail["by_template"]:
                result = "정답 집계 표시 제한" if sensitive else f"정답 {row['k']}/{row['n']}"
                add(f"{row['template_code']} · 후보 {row['label']} · {result}"
                    f" · 범위 밖 {row.get('out_of_scope', 0)}건")
            if not sensitive:
                chart_rows([(f"{row['template_code']} · 후보 {row['label']}",
                             [(row['k'] / row['n'], 1, f"{row['k'] / row['n']:.1%}")])
                            for row in detail["by_template"] if row['n']])
        for comparison in detail.get("pilot_comparisons", []):
            if comparison["groups"] and not sensitive:
                add(f"보조 보고 단위별 성공률 · 비교 #{comparison['comparison_id']}", heading)
                for group in comparison["groups"]:
                    add(f"{group['dimension']} · {group['label']} · {group['tasks']}문항"
                        f" · 기준 {group['baseline_rate']:.1%} · 후보 {group['candidate_rate']:.1%}")
                chart_rows([(f"{g['dimension']} · {g['label']}",
                             [(g['baseline_rate'], 1, f"기준 {g['baseline_rate']:.1%}"),
                              (g['candidate_rate'], 1, f"후보 {g['candidate_rate']:.1%}")])
                            for g in comparison["groups"]])
        if detail["tool_time_top"]:
            add("도구 실행 시간", heading)
            for row in detail["tool_time_top"]:
                add(f"{row['tool']} · 후보 {row['label']} · {row['calls']}회 · 중앙값 {row['median_sec']:.3f}초")
            max_calls = max(row['calls'] for row in detail["tool_time_top"])
            max_time = max(row['median_sec'] for row in detail["tool_time_top"])
            chart_rows([(f"{row['tool']} · 후보 {row['label']}",
                         [(row['calls'], max_calls, f"{row['calls']}회"),
                          (row['median_sec'], max_time, f"{row['median_sec']:.3f}초")])
                        for row in detail["tool_time_top"]])
        add("첫 실패 유형", heading)
        failures = [(label, kind, count) for label, groups in detail.get("fail_types", {}).items() for kind, count in groups.items()]
        for label, kind, count in failures:
            add(f"{label} · {kind} · {count}건")
        if not failures:
            add("기록된 첫 실패 유형 없음")
        story.extend(failure_donut(failures, lambda text: paragraph(text, chart_text), width))

    add("위험 요인", heading)
    for note in risks:
        add(note)

    def footer(canvas, _):
        canvas.setStrokeColor(LINE)
        canvas.line(28, 19, A4[0] - 28, 19)
        canvas.setFont(_FONT, 7)
        canvas.setFillColor(MUTED)
        canvas.drawString(28, 9, f"SlotAgent · 리포트 #{report['report_id']}")
        canvas.drawRightString(A4[0] - 28, 9, str(canvas.getPageNumber()))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
