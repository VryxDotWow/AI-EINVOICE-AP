"""Shared VRYX report branding for portrait PDF reports."""
from __future__ import annotations
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

_ASSETS = Path(__file__).resolve().parent / "assets"
_LOGO = _ASSETS / "vryx_logo.png"
_LOGO_PRINT = _ASSETS / "vryx_logo_print.png"
_WATERMARK = _ASSETS / "vryx_watermark.png"


def report_page(canvas, document, *, title="REPORT", audit_note=None, ink_saving=False):
    """Draw a compact brand header, pale Vryx watermark and footer on every page.

    Standard PDF uses a compact black-and-gold logo block. The optional ink-saving
    mode uses a white header and pale logo while retaining the same layout.
    """
    page_w, page_h = A4
    canvas.saveState()

    # Pale diagonal watermark sits behind the report content.
    if _WATERMARK.exists():
        canvas.saveState()
        canvas.translate(page_w / 2.0, page_h / 2.0)
        canvas.rotate(28)
        wm_w, wm_h = 150 * mm, 57 * mm
        canvas.drawImage(str(_WATERMARK), -wm_w / 2.0, -wm_h / 2.0,
                         width=wm_w, height=wm_h, preserveAspectRatio=True,
                         mask="auto", anchor="c")
        canvas.restoreState()

    header_y = page_h - 23 * mm
    if ink_saving:
        canvas.setFillColor(colors.white)
        canvas.rect(0, page_h - 25 * mm, page_w, 25 * mm, fill=1, stroke=0)
        logo = _LOGO_PRINT if _LOGO_PRINT.exists() else _LOGO
        canvas.setFillColor(colors.HexColor("#9C792D"))
        title_color = colors.HexColor("#80601D")
    else:
        canvas.setFillColor(colors.HexColor("#080807"))
        canvas.rect(0, page_h - 25 * mm, page_w, 25 * mm, fill=1, stroke=0)
        logo = _LOGO
        canvas.setFillColor(colors.HexColor("#E2C16A"))
        title_color = colors.HexColor("#E2C16A")

    if logo.exists():
        canvas.drawImage(str(logo), 12 * mm, page_h - 21 * mm,
                         width=46 * mm, height=18 * mm,
                         preserveAspectRatio=True, mask="auto", anchor="c")

    canvas.setFillColor(title_color)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(60 * mm, page_h - 10.5 * mm, str(title)[:70])
    canvas.setFont("Helvetica", 6.8)
    canvas.drawString(60 * mm, page_h - 15.5 * mm,
                      "AI E-INVOICING AP | Accounts Payable Automation (UAE)")

    canvas.setStrokeColor(colors.HexColor("#B99A4A"))
    canvas.setLineWidth(0.8)
    canvas.line(12 * mm, header_y, page_w - 12 * mm, header_y)

    # Footer rule and audit metadata are kept in the reserved bottom margin.
    canvas.setStrokeColor(colors.HexColor("#B99A4A"))
    canvas.setLineWidth(0.65)
    canvas.line(12 * mm, 14 * mm, page_w - 12 * mm, 14 * mm)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.setFont("Helvetica", 6.3)
    if audit_note:
        note = str(audit_note).replace("\n", " ")
        canvas.drawString(12 * mm, 8.5 * mm, note[:190])
    canvas.drawRightString(page_w - 12 * mm, 8.5 * mm,
                           f"Page {document.page}")
    canvas.restoreState()


def report_margins():
    """Return A4 portrait margins reserved for the shared header and footer."""
    return {
        "pagesize": A4,
        "leftMargin": 12 * mm,
        "rightMargin": 12 * mm,
        "topMargin": 30 * mm,
        "bottomMargin": 20 * mm,
    }
