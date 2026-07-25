"""Real multi-page PDF layout for Design & Visual Production (Agent 8's own spec
description: "Produces all visual assets... and formatting required to turn approved
content into a polished, sellable digital product" — a design *plan* alone never
delivered that; this renders the actual file a customer would download and print).

Uses ReportLab (local, deterministic, no paid API, no extra API key) for structure,
typography, and pagination — combined with the real Stability-generated image
(agents/design_visual_production.py) for the actual artwork/illustration. ReportLab
lays out; Stability draws. Neither one fakes the other's job.

Honest limitation: no custom font *files* are bundled or downloaded, so typography is
mapped to the closest built-in PDF base font (Helvetica/Times/Courier families) rather
than the exact font the design plan names. Real custom font embedding is a future step,
not a hidden gap — it's noted in the output.
"""
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

from core.color_utils import pick_readable_accent

_DEFAULT_ACCENT = "2A5C8A"
_BODY_TEXT_COLOR = "#1A1A1A"  # fixed for print legibility regardless of palette


def _font_family_for(typography: str) -> dict:
    """Maps a free-text typography description to ReportLab's built-in base fonts —
    no font files are bundled, so this is a best-effort mapping, not the exact font.
    """
    t = (typography or "").lower()
    if any(k in t for k in ("serif", "times", "traditional", "classic", "elegant")):
        return {"body": "Times-Roman", "bold": "Times-Bold", "italic": "Times-Italic"}
    if any(k in t for k in ("mono", "courier", "typewriter", "code")):
        return {"body": "Courier", "bold": "Courier-Bold", "italic": "Courier-Oblique"}
    return {"body": "Helvetica", "bold": "Helvetica-Bold", "italic": "Helvetica-Oblique"}


def _add_page_number(canvas_obj, doc):
    canvas_obj.saveState()
    canvas_obj.setFont("Helvetica", 8)
    canvas_obj.setFillColor(colors.HexColor("#999999"))
    canvas_obj.drawRightString(LETTER[0] - 0.5 * inch, 0.4 * inch, f"Page {doc.page}")
    canvas_obj.restoreState()


def render_printable_pdf(title: str, sections: list[str], color_palette: list[str] | None,
                          typography: str, image_path: str | None = None) -> bytes:
    """Renders a real multi-page, print-ready PDF: a cover page (title + generated
    image if provided) followed by one page per content section.
    """
    accent = colors.HexColor("#" + pick_readable_accent(color_palette, _DEFAULT_ACCENT))
    fonts = _font_family_for(typography)

    title_style = ParagraphStyle(
        "Title", fontName=fonts["bold"], fontSize=26, leading=30,
        textColor=accent, spaceAfter=14, alignment=1,
    )
    section_header_style = ParagraphStyle(
        "SectionHeader", fontName=fonts["bold"], fontSize=15, leading=19,
        textColor=accent, spaceAfter=10,
    )
    body_style = ParagraphStyle(
        "Body", fontName=fonts["body"], fontSize=11, leading=16,
        textColor=colors.HexColor(_BODY_TEXT_COLOR), spaceAfter=8,
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=LETTER,
        topMargin=0.75 * inch, bottomMargin=0.75 * inch,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
        title=title,
    )

    story = [Paragraph(title, title_style), Spacer(1, 0.15 * inch)]

    if image_path:
        try:
            img = Image(image_path)
            max_width = LETTER[0] - 1.5 * inch
            max_height = 4.5 * inch
            scale = min(max_width / img.imageWidth, max_height / img.imageHeight, 1.0)
            img.drawWidth = img.imageWidth * scale
            img.drawHeight = img.imageHeight * scale
            img.hAlign = "CENTER"
            story.append(img)
            story.append(Spacer(1, 0.25 * inch))
        except Exception:
            pass  # a bad/corrupt image shouldn't block the whole PDF from rendering

    for i, section_text in enumerate(sections):
        story.append(PageBreak())
        lines = section_text.split("\n")
        first_line, rest = lines[0], lines[1:]
        story.append(Paragraph(first_line, section_header_style))
        if rest:
            body_html = "<br/>".join(rest)
            story.append(Paragraph(body_html, body_style))

    doc.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    return buffer.getvalue()
