"""Charts from already-displayed report values; no network or new dependencies."""

from reportlab.graphics.shapes import Circle, Drawing, Rect, Wedge
from reportlab.lib import colors
from reportlab.platypus import Table, TableStyle

from slotagent.reports.pdf_theme import BLUE, LINE, PALE, VIOLET

_SERIES = (BLUE, VIOLET, colors.HexColor("#b9c9ec"), colors.HexColor("#729ddf"))


def bars(variables, paragraph, width):
    """Rows: label, [(value, scale, display text), ...]. Each unit has its own scale."""
    if not variables:
        return None
    chart_width = width * .29 - 12
    rows = []
    for label, series in variables:
        drawing = Drawing(chart_width, 11 * len(series) + 2)
        for i, (value, maximum, _) in enumerate(series):
            y = 11 * (len(series) - i - 1) + 1
            drawing.add(Rect(0, y, chart_width, 7, fillColor=PALE, strokeColor=None))
            if maximum > 0 and value > 0:
                drawing.add(Rect(0, y, chart_width * min(value / maximum, 1), 7,
                                 fillColor=_SERIES[i % len(_SERIES)], strokeColor=None))
        rows.append([paragraph(label), drawing, [paragraph(display) for _, _, display in series]])
    table = Table(rows, colWidths=[width * .43, width * .29, width * .28], splitInRow=1,
                  hAlign="LEFT", spaceAfter=4)
    table.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, PALE]),
        ("LINEBELOW", (0, 0), (-1, -1), .3, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def failure_donut(failures, paragraph, width):
    observed = [(label, kind, count) for label, kind, count in failures if count > 0]
    total = sum(count for _, _, count in observed)
    if not total:
        return []
    drawing = Drawing(76, 76)
    angle = 0
    legend = []
    for i, (label, kind, count) in enumerate(observed):
        color = _SERIES[i % len(_SERIES)]
        end = angle + count / total * 360
        drawing.add(Wedge(38, 38, 35, angle, end, fillColor=color, strokeColor=colors.white, strokeWidth=.5))
        angle = end
        swatch = Drawing(12, 9)
        swatch.add(Rect(1, 1, 8, 8, fillColor=color, strokeColor=None))
        legend.append([swatch, paragraph(f"{label} · {kind} · {count}건 ({count / total:.1%})")])
    drawing.add(Circle(38, 38, 20, fillColor=colors.white, strokeColor=None))
    if len(legend) <= 5:
        key = Table(legend, colWidths=[20, width - 110], hAlign="LEFT")
        table = Table([[drawing, key]], colWidths=[84, width - 84], hAlign="LEFT", splitInRow=1, spaceAfter=4)
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        return [table]
    key = Table(legend, colWidths=[20, width - 20], hAlign="LEFT", splitInRow=1)
    return [drawing, key]
