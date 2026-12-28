"""One result as a one-page PDF. It holds the answers and the result, and nothing that says whose they are."""
import io
from datetime import date

from reportlab.graphics.shapes import Circle, Drawing, Line, Rect, String
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from explain import template
from form import FIELDS
from scoring import shown_value

NOTICE = "Research demo, not credit advice. Trained on US loans from 2007 to 2013. Do not use it for a real decision."
INK, MUTED, LINE, MARK = HexColor("#0A2024"), HexColor("#4A666B"), HexColor("#D5E1E2"), HexColor("#FFB21A")
HELPED, HURT = HexColor("#00646F"), HexColor("#B9331A")  # the same teal and red as the app
WIDTH = A4[0] - 40 * mm - 12  # the page frame keeps 6 points free on each side

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=14, textColor=INK, spaceAfter=5)
SMALL = ParagraphStyle("small", BODY, fontSize=8.5, leading=12, textColor=MUTED)
TITLE = ParagraphStyle("title", BODY, fontName="Helvetica-Bold", fontSize=18, leading=23, spaceAfter=2)
HEADING = ParagraphStyle("heading", BODY, fontName="Helvetica-Bold", fontSize=11.5, leading=15, spaceBefore=11, spaceAfter=5)


def scale(total):
    """The score on a 0 to 100 line with the cut-off in the middle."""
    drawing, middle, x = Drawing(WIDTH, 36), WIDTH / 2, min(max(WIDTH * total / 100, 6), WIDTH - 6)  # 0 and 100 stay on the page
    colour = HELPED if total > 50 else HURT
    drawing.add(Rect(0, 14, WIDTH, 7, fillColor=LINE, strokeColor=None, rx=3, ry=3))
    drawing.add(Rect(min(x, middle), 14, abs(x - middle), 7, fillColor=colour, strokeColor=None))
    drawing.add(Line(middle, 10, middle, 25, strokeColor=MARK, strokeWidth=2.4))
    drawing.add(Circle(x, 17.5, 6, fillColor=colour, strokeColor=white, strokeWidth=1.5))
    for position, text, anchor in ((0, "0", "start"), (WIDTH / 2, "50 = cut-off", "middle"), (WIDTH, "100 = safest", "end")):
        drawing.add(String(position, 0, text, fontName="Helvetica", fontSize=8, fillColor=MUTED, textAnchor=anchor))
    return drawing


def table(rows, widths, coloured=False):
    style = [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 9), ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, -2), 0.5, LINE), ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (-1, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]
    if coloured:
        style += [("TEXTCOLOR", (-1, i), (-1, i), HURT if row[-1].startswith("-") else HELPED)
                  for i, row in enumerate(rows) if row[-1][0] in "+-"]
    return Table(rows, [WIDTH * w for w in widths], style=TableStyle(style))


def pdf(application, result):
    elrs = result["elrs"]
    verdict = "The model would approve this loan" if result["decision"] == "approve" else "The model would decline this loan"
    pillars = [["Average borrower (starting point)", f"{elrs['start']}"]]
    pillars += [[name, f"{points:+}"] for name, points in elrs["pillars"].items()] + [["ELRS score", f"{elrs['total']}"]]
    reasons = [[r["label"], r["value"], f"{r['points']:+}"] for r in (result["reasons_for"] + result["reasons_against"])]
    answers = [[f["label"], f["options"][application[f["name"]]] if "options" in f else shown_value(f["name"], application)] for f in FIELDS]
    section = lambda title, *content: KeepTogether([Paragraph(title, HEADING), *content])

    story = [
        Paragraph(verdict, TITLE),
        Paragraph(f"VittaBodha loan-risk report, {date.today():%d %B %Y}", SMALL),
        Paragraph(f"<b>{NOTICE}</b>", SMALL),
        section(f"ELRS {elrs['total']} out of 100, with a {result['risk']:.1%} estimated risk of default", scale(elrs["total"]), Spacer(1, 10)),
        *[Paragraph(part, BODY) for part in template(result).split("\n\n")],
        section("How the score is built (points)", table(pillars, (0.7, 0.3), coloured=True)),
        section("Every reason (points)", table(reasons, (0.4, 0.42, 0.18), coloured=True)),
        section("The answers it is based on", table(answers, (0.45, 0.55))),
        Spacer(1, 8),
        Paragraph("Points come from the model itself (TreeSHAP). A higher score is safer, and every doubling of the odds of default "
                  "costs 15 points. They describe how the model works, not what would happen if you changed one answer.", SMALL),
    ]
    file = io.BytesIO()
    SimpleDocTemplate(
        file, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=16 * mm, bottomMargin=14 * mm,
        title="VittaBodha loan-risk report", author="VittaBodha",
    ).build(story)
    return file.getvalue()
