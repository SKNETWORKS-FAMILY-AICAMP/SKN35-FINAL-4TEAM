"""PDF export of an already validated, saved report."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

_FONT = "NanumGothic"
pdfmetrics.registerFont(TTFont(_FONT, str(Path(__file__).with_name("fonts") / "NanumGothic-Regular.ttf")))
_VERDICT = {"adopt": "채택", "conditional": "조건부 채택", "hold": "판단 보류", "reject": "기각"}


def render_report_pdf(report: dict) -> bytes:
    content = report["content"]
    title = f"SlotAgent 실험 #{report['experiment_id']} 결과"
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title=title, author="SlotAgent",
                            leftMargin=48, rightMargin=48, topMargin=50, bottomMargin=46)
    body = ParagraphStyle("Body", fontName=_FONT, fontSize=10.5, leading=17, spaceAfter=8,
                          textColor=colors.HexColor("#202332"), wordWrap="CJK")
    heading = ParagraphStyle("Heading", parent=body, fontSize=14, leading=21, spaceBefore=12,
                             keepWithNext=True, textColor=colors.HexColor("#3d44a7"))
    cover = ParagraphStyle("Title", parent=heading, fontSize=24, leading=32, spaceBefore=0, spaceAfter=18)
    story = []

    def add(text, style=body):
        story.append(Paragraph(escape(text.replace("\u2212", "-")), style))

    add(title, cover)
    add(f"판정 · {_VERDICT[content['verdict']]}", heading)
    add(content["headline"])
    caveats = content["caveats"]
    notes = ["채점 검증 완료" if caveats["grader_validated"] else "채점 검증 전"]
    if caveats["exploratory"]:
        notes.append("탐색적 결과")
    if caveats.get("cause_identifiable") is False:
        notes.append("원인 특정 불가")
    add(" · ".join(notes))

    # Keep the interpretation limits together with the summary, before comparative evidence.
    if content.get("premises"):
        add("평가 전제 및 해석 한계", heading)
        for note in content["premises"]:
            add(note)

    comparisons = [entry for entry in content["evidence"] if "comparison_id" in entry]
    if comparisons:
        add("핵심 비교", heading)
        add(comparisons[0]["text"])

    add("월 비용 영향 (예상)", heading)
    candidates = content.get("candidates", [])
    baseline = next((c.get("monthly_cost_krw") for c in candidates if c["role"] == "baseline"), None)
    for candidate in candidates:
        cost = candidate.get("monthly_cost_krw")
        value = "산출 불가" if cost is None else f"{cost:,.2f}원"
        if cost is not None and baseline is not None and candidate["role"] != "baseline":
            value += f" (기준 대비 {cost - baseline:+,.2f}원)"
        add(f"{candidate['label']} · {candidate['name']} · {value}")
    if not candidates:
        add("저장된 후보 비용 정보가 없습니다.")

    story.append(PageBreak())
    add("비교·풀이 근거", heading)
    for entry in content["evidence"]:
        reference = (f"비교 #{entry['comparison_id']}" if "comparison_id" in entry
                     else f"풀이 #{entry['trial_id']}")
        add(f"{reference} · {entry['text']}")

    if (detail := content.get("detail")) is not None:
        if detail["by_template"]:
            add("문항 유형별 결과", heading)
            add(f"공통 범위 문항 유형 {detail['in_scope']['common_templates']}개")
            for row in detail["by_template"]:
                add(f"{row['template_code']} · 후보 {row['label']} · 정답 {row['k']}/{row['n']}"
                    f" · 범위 밖 {row.get('out_of_scope', 0)}건")
        for comparison in detail.get("pilot_comparisons", []):
            if comparison["groups"]:
                add(f"보조 보고 단위별 성공률 · 비교 #{comparison['comparison_id']}", heading)
                for group in comparison["groups"]:
                    add(f"{group['dimension']} · {group['label']} · {group['tasks']}문항"
                        f" · 기준 {group['baseline_rate']:.1%} · 후보 {group['candidate_rate']:.1%}")
        if detail["tool_time_top"]:
            add("도구 실행 시간", heading)
            for row in detail["tool_time_top"]:
                add(f"{row['tool']} · 후보 {row['label']} · {row['calls']}회 · 중앙값 {row['median_sec']:.3f}초")

    add("위험 요인", heading)
    for note in content.get("risks") or ["저장된 위험 요인이 없습니다. 안전성을 보증하지 않습니다."]:
        add(note)

    def footer(canvas, _):
        canvas.setFont(_FONT, 9)
        canvas.setFillColor(colors.HexColor("#55596b"))
        canvas.drawString(48, 26, f"SlotAgent · 리포트 #{report['report_id']}")
        canvas.drawRightString(A4[0] - 48, 26, str(canvas.getPageNumber()))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
