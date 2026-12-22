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
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from slotagent.reports import FOLLOWUP_PREFIX

_FONT = "NanumGothic"
pdfmetrics.registerFont(TTFont(_FONT, str(Path(__file__).with_name("fonts") / "NanumGothic-Regular.ttf")))
_VERDICT = {"adopt": "채택", "conditional": "조건부 채택", "hold": "판단 보류", "reject": "기각"}
_BLUE = colors.HexColor("#146A9B")
_NAVY = colors.HexColor("#173E62")
_PALE = colors.HexColor("#EAF5FB")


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
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, author="SlotAgent",
                            leftMargin=34, rightMargin=34, topMargin=40, bottomMargin=43)
    body = ParagraphStyle("Body", fontName=_FONT, fontSize=10, leading=13.5, spaceAfter=5,
                          textColor=colors.HexColor("#202332"), wordWrap="CJK")
    heading = ParagraphStyle("Heading", parent=body, fontSize=13, leading=19, spaceBefore=11,
                             keepWithNext=True, textColor=colors.white, backColor=_BLUE, borderPadding=5)
    cover = ParagraphStyle("Title", parent=body, fontSize=23, leading=30, spaceBefore=0, spaceAfter=5, textColor=_NAVY)
    compact = ParagraphStyle("Compact", parent=body, fontSize=9, leading=13.2, spaceAfter=5)
    small_heading = ParagraphStyle("SmallHeading", parent=compact, fontSize=11, leading=15, spaceBefore=7,
                                   textColor=colors.white, backColor=_BLUE, borderPadding=4)
    story = []

    def paragraph(text, style=body):
        return Paragraph(escape(text.replace("\u2212", "-")), style)

    def add(text, style=body):
        story.append(paragraph(text, style))

    add(title, cover)
    add(f"실험 분석 리포트  |  REPORT #{report['report_id']}", compact)
    add(f"ABSTRACT / 판정 요약 · {_VERDICT[content['verdict']]}", heading)
    add(content["headline"])
    caveats = content["caveats"]
    notes = ["채점 검증 완료" if caveats["grader_validated"] else "채점 검증 전"]
    if caveats["exploratory"]:
        notes.append("탐색적 결과")
    if caveats.get("cause_identifiable") is False:
        notes.append("원인 특정 불가")
    add(" · ".join(notes))

    candidates = content.get("candidates", [])
    premises = content.get("premises") or []
    risks = content.get("risks") or ["저장된 위험 요인이 없습니다. 안전성을 보증하지 않습니다."]
    followups = [e["text"] for e in content["evidence"] if e["text"].startswith(FOLLOWUP_PREFIX)]
    comparison_heads = {}
    for entry in content["evidence"]:
        if "comparison_id" in entry and not entry["text"].startswith((FOLLOWUP_PREFIX, "성공 1건당 비용", "풀이 시간 중앙값")):
            comparison_heads.setdefault(entry["comparison_id"], entry["text"])

    def card_section(column, title, values):
        column.append(paragraph(title, small_heading))
        column.extend(paragraph(value, compact) for value in values)

    left, right = [], []
    card_section(left, "METHODS / 평가 조건", ["요약: " + _short(p, 94) for p in premises[:2]]
                 or ["저장된 평가 전제 없음"])
    if len(premises) > 2:
        left.append(paragraph("전체 전제 조건과 평가 환경은 다음 장 참조", compact))
    card_section(left, "추가 필요 유형 수/비용 (판단 보류)", [_short(v.removeprefix(FOLLOWUP_PREFIX + " · "), 145) for v in followups[:2]]
                 or ["판단 보류 후속 계획 없음" if content["verdict"] != "hold" else "저장된 추가 필요량 없음"])
    if len(followups) > 2:
        left.append(paragraph("나머지 비교의 후속 계획은 상세 근거 참조", compact))
    cost_assumption = next((p for p in premises if p.startswith(("예상 월 비용", "월 호출 수 미입력"))), None)
    card_section(left, "월 비용 영향 (예상)", list(_cost_lines(candidates[:3], summary=True)) or ["저장된 후보 비용 정보가 없습니다."])
    if cost_assumption:
        left.append(paragraph(_short(cost_assumption, 100), compact))
    chart = _cost_chart(candidates[:3])
    if chart:
        left.append(chart)
    if len(candidates) > 3:
        left.append(paragraph("전체 후보 비용은 다음 장 참조", compact))

    summaries = []
    for cid, value in list(comparison_heads.items())[:3]:
        primary = value.split(" · ")[0]
        ci = re.search(r"\d+(?:\.\d+)?% 신뢰구간 \[[^\]]+\]%p|신뢰구간 산출 불가", value)
        verdict = re.search(r" · (adopt|conditional|hold|reject):", value)
        decision = f" · {_VERDICT[verdict.group(1)]}" if verdict else ""
        summaries.append(f"비교 #{cid} · {_short(primary, 85)}" + (f" · {ci.group()}" if ci else "") + decision)
    card_section(right, "RESULTS / 핵심 비교", summaries or ["비교 결과 없음"])
    card_section(right, "위험 요인", [_short(v, 115) for v in risks[:4]])
    if len(risks) > 4:
        right.append(paragraph(f"전체 {len(risks)}개 위험 항목은 상세 근거 참조", compact))
    right.append(paragraph("평가 결과는 해당 실험 조건의 관측값입니다. 실제 운영 안전성을 보증하지 않습니다.", compact))
    columns = Table([[left, "", right]], colWidths=[(doc.width - 18) / 2, 12, (doc.width - 18) / 2])
    columns.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (0, 0), _PALE),
        ("BACKGROUND", (2, 0), (2, 0), _PALE), ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.extend([Spacer(1, 10), columns])

    table_story = []
    if content.get("comparison_table"):
        table_story.append(paragraph("후보별 통합 비교표", heading))
        table_story.append(paragraph("기준 대비 차이 = 후보 − 기준. 각 쌍의 비교 가능 문항에 한하며 순위표가 아닙니다.", compact))
        for pair in content["comparison_table"]:
            table_story.append(paragraph(f"{pair['baseline_label']} → {pair['candidate_label']} · {_VERDICT[pair['verdict']]}", small_heading))
            header = ["지표", f"기준 {pair['baseline_label']}", f"후보 {pair['candidate_label']}", "차이", "신뢰구간", "근거 / 조건"]
            cells = [header] + [[row[key] for key in ("metric", "baseline", "candidate", "change", "interval", "note")]
                                for row in pair["rows"]]
            grid = Table([[paragraph(value, compact) for value in row] for row in cells],
                         colWidths=[doc.width * x for x in (.15, .12, .12, .12, .21, .28)], repeatRows=1)
            grid.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#C8E3F2")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _PALE]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#C1D5E0")),
                ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]))
            table_story.append(grid)
    # A short single comparison fits beneath the decision poster; larger tables start
    # on the next page instead of crowding or truncating the first page.
    if table_story and len(content["comparison_table"]) == 1:
        estimate = sum(flow.wrap(doc.width - 12, doc.height)[1] + flow.getSpaceBefore() + flow.getSpaceAfter()
                       for flow in story + table_story)
        if estimate <= doc.height - 24:
            story.extend(table_story)
            table_story = []
    story.append(PageBreak())
    story.extend(table_story)
    add("평가 전제 및 해석 한계", heading)
    for note in premises or ["저장된 평가 전제 없음"]:
        add(note)
    add("후보별 월 비용 상세", heading)
    for item in _cost_lines(candidates):
        add(item)
    add("비교·풀이 근거", heading)
    for entry in content["evidence"]:
        reference = (f"비교 #{entry['comparison_id']}" if "comparison_id" in entry
                     else f"풀이 #{entry['trial_id']}")
        add(f"{reference} · {entry['text']}")

    if (detail := content.get("detail")) is not None:
        scope = detail.get("in_scope", {})
        sensitive = any("HTTP MCP 포함" in p for p in premises) or any("격리 기록 미확인" in e["text"] for e in content["evidence"])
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
        for comparison in detail.get("pilot_comparisons", []):
            if comparison["groups"] and not sensitive:
                add(f"보조 보고 단위별 성공률 · 비교 #{comparison['comparison_id']}", heading)
                for group in comparison["groups"]:
                    add(f"{group['dimension']} · {group['label']} · {group['tasks']}문항"
                        f" · 기준 {group['baseline_rate']:.1%} · 후보 {group['candidate_rate']:.1%}")
        if detail["tool_time_top"]:
            add("도구 실행 시간", heading)
            for row in detail["tool_time_top"]:
                add(f"{row['tool']} · 후보 {row['label']} · {row['calls']}회 · 중앙값 {row['median_sec']:.3f}초")
        add("첫 실패 유형", heading)
        failures = [(label, kind, count) for label, groups in detail.get("fail_types", {}).items() for kind, count in groups.items()]
        for label, kind, count in failures:
            add(f"{label} · {kind} · {count}건")
        if not failures:
            add("기록된 첫 실패 유형 없음")

    add("위험 요인", heading)
    for note in risks:
        add(note)

    def footer(canvas, _):
        canvas.setFillColor(_BLUE)
        canvas.rect(0, A4[1] - 10, A4[0], 10, stroke=0, fill=1)
        canvas.setFillColor(_PALE)
        canvas.rect(0, 0, A4[0], 36, stroke=0, fill=1)
        canvas.setFont(_FONT, 9)
        canvas.setFillColor(colors.HexColor("#55596b"))
        canvas.drawString(48, 26, f"SlotAgent · 리포트 #{report['report_id']}")
        canvas.drawRightString(A4[0] - 48, 26, str(canvas.getPageNumber()))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
