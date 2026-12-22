"""Offline ReportLab drawing primitives for the report presentation only."""

from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Flowable, Table, TableStyle

NAVY = colors.HexColor("#1b2a4a")
BLUE = colors.HexColor("#4b5fd6")
VIOLET = colors.HexColor("#8b6fd6")
PALE = colors.HexColor("#e8efff")
LINE = colors.HexColor("#c9dcf5")
BAR = colors.HexColor("#cfe3ff")
LABEL = colors.HexColor("#e3efff")
MUTED = colors.HexColor("#5b6b8c")
FONT = "NanumGothic"


class HeaderBand(Flowable):
    def __init__(self, title, subtitle, chips):
        super().__init__()
        self.title, self.subtitle, self.chips = title, subtitle, chips

    def wrap(self, width, _height):
        self.width, self.height = width, 94
        return self.width, self.height

    def draw(self):
        canvas = self.canv
        canvas.saveState()
        clip = canvas.beginPath()
        clip.roundRect(0, 0, self.width, self.height, 8)
        canvas.clipPath(clip, stroke=0, fill=0)
        canvas.linearGradient(0, self.height, self.width, 0,
                              [colors.HexColor("#dbe9ff"), colors.HexColor("#f5f9ff")])
        canvas.restoreState()
        chip_width = max(pdfmetrics.stringWidth(chip, FONT, 8) for chip in self.chips) + 18
        left_width = self.width - chip_width - 35
        _, title_height = self.title.wrap(left_width, self.height)
        self.title.drawOn(canvas, 13, self.height - 16 - title_height)
        _, sub_height = self.subtitle.wrap(left_width, self.height)
        self.subtitle.drawOn(canvas, 13, self.height - 20 - title_height - sub_height)
        for i, chip in enumerate(self.chips):
            x, y = self.width - chip_width - 12, self.height - 18 - i * 18
            canvas.setFillColor(colors.white)
            canvas.setStrokeColor(LINE)
            canvas.roundRect(x, y, chip_width, 14, 7, stroke=1, fill=1)
            canvas.setFillColor(NAVY)
            canvas.setFont(FONT, 8)
            canvas.drawCentredString(x + chip_width / 2, y + 4, chip)


class RoundedLabel(Flowable):
    def __init__(self, paragraph, *, fill=BAR, radius=5, padding=5, keep=True):
        super().__init__()
        self.paragraph, self.fill, self.radius, self.padding = paragraph, fill, radius, padding
        self.keepWithNext = keep

    def wrap(self, width, height):
        self.width = width
        _, self.text_height = self.paragraph.wrap(width - 2 * self.padding, height)
        self.height = self.text_height + 2 * self.padding
        return width, self.height

    def draw(self):
        self.canv.setFillColor(self.fill)
        self.canv.roundRect(0, 0, self.width, self.height, self.radius, fill=1, stroke=0)
        self.paragraph.drawOn(self.canv, self.padding, self.padding)


def card(items, width):
    """Small visual cards split on item boundaries (or within a long paragraph)."""
    table = Table([[item] for item in items], colWidths=[width], splitInRow=1,
                  cornerRadii=[8, 8, 8, 8], hAlign="LEFT", spaceAfter=3)
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), .8, LINE),
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def paired_cards(left, right, width):
    """One short row at a time, never one unsplittable table for the page."""
    half = (width - 14) / 2
    table = Table([[card(left, half), "", card(right, half)]], colWidths=[half, 14, half],
                  splitInRow=1, hAlign="LEFT", spaceAfter=4)
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return table
