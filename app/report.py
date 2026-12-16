"""Build a PDF on demand for exactly the questions answered in this chat."""
import os, datetime
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from .queries import cell


def _clean(s):  # core PDF fonts lack the rupee glyph
    return str(s).replace("₹", "Rs ").replace("•", "-").replace("…", "...").replace("–", "-")


def build_pdf(results, path, who="Owner"):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    st = getSampleStyleSheet(); doc = SimpleDocTemplate(path, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    el = [Paragraph("Namma Oota Kitchens - answers prepared for " + _clean(who), st["Title"]),
          Paragraph(f"Generated {datetime.datetime.now():%d %b %Y %H:%M} from the finance workbook (Sep-Nov 2026). INR.", st["Normal"]), Spacer(1, 10)]
    for r in results:
        el += [Paragraph(_clean(r["title"]), st["Heading2"])]
        el += [Paragraph(_clean(x), st["Normal"]) for x in r["summary"]]
        if r["table"]:
            cols = list(r["columns"]); data = [[_clean(c) for c in cols]] + [[_clean(cell(v, c)) for v, c in zip(row, cols)] for row in r["table"]]
            t = Table(data, repeatRows=1)
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3a5f")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                   ("FONTSIZE", (0, 0), (-1, -1), 7), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                                   ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f5f9")])]))
            el += [Spacer(1, 6), t]
        if r["sources"]:
            el += [Spacer(1, 4), Paragraph("<b>Where these numbers came from:</b> " + _clean("; ".join(r["sources"])), st["Italic"])]
        for n in r["notes"]:
            el.append(Paragraph("Note: " + _clean(n), st["Italic"]))
        el.append(Spacer(1, 14))
    doc.build(el); return path
