"""Agent 8 — Design & Visual Production Agent.

Produces the actual finished product across every Etsy-accepted digital-download format
that fits a text-based product: a real generated marketplace thumbnail image via
Stability AI, a real multi-page print-ready PDF (agents/pdf_rendering.py), and — when the
product's format warrants it — a real Excel workbook, Word document, and/or EPUB ebook
(agents/file_rendering.py), bundled into one ZIP for delivery. Not just a text
specification a human has to execute.

Requires STABILITY_API_KEY for the image. If it's not set, this agent raises rather than
silently falling back to a text-only plan — pretending a real graphic exists when it
doesn't would be exactly the silent degradation this platform has been built to avoid.
A failure here surfaces as a normal orchestrator escalation, same as any other step.

Etsy's accepted digital-download formats (per Etsy's own seller documentation, subject to
change): PDF, JPG/PNG/GIF, DOC/DOCX, XLS/XLSX, PPT/PPTX, EPUB, MP3/MP4/MOV/WAV, ZIP — up
to 5 files per listing. This agent covers everything on that list except audio/video,
which no part of this platform generates.
"""
from pydantic import BaseModel, Field

from agents.data_infrastructure import save_binary_artifact
from agents.file_rendering import bundle_zip, render_docx, render_epub, render_excel
from agents.pdf_rendering import render_printable_pdf
from core.guardrails import BudgetExceeded, daily_cap_for, require_not_killed
from core.llm import call_agent
from db.queries import get_artifact, get_budget_status, record_spend, set_product_design
from integrations import stability

AGENT_NAME = "design_visual_production"

_DEFAULT_NEGATIVE_PROMPT = (
    "blurry, watermark, text artifacts, garbled text, extra limbs, distorted anatomy, "
    "low quality, low resolution, oversaturated, generic clipart, stock photo watermark"
)

_VALID_ADDITIONAL_FORMATS = {"xlsx", "docx", "epub"}

SYSTEM_PROMPT = """You are the Design & Visual Production Agent. Given a product's
content, produce a concrete layout and visual design plan: page/section layout notes, a
color palette (as hex codes), typography choices, a one-paragraph human-readable
description of the marketplace thumbnail, and a separate image_generation_prompt — a
detailed, keyword-rich prompt for an AI image generator (medium, composition, lighting,
color mood, style descriptors like "flat lay photography" or "minimalist vector
illustration"). The image_generation_prompt is what actually gets rendered, so make it
specific and visually concrete, not vague marketing language. Pick image_aspect_ratio
from exactly one of: 1:1, 4:5, 5:4, 3:2, 2:3, 16:9, 9:16 — square (1:1) or portrait (4:5)
are usually right for Etsy/Gumroad thumbnails unless the product format suggests otherwise.

A print-ready PDF is always generated regardless of what you choose. Additionally decide
which of these extra formats genuinely fit this specific product, if any: "xlsx" (the
product is fundamentally a spreadsheet/tracker — the customer would want to type directly
into cells), "docx" (the product is fundamentally an editable document the customer would
customize in Word), "epub" (the product is a genuine ebook meant to be read on an e-reader,
not printed). Most printables need none of these — an empty list is the right answer far
more often than not. Only recommend a format that adds real value for this specific
product, not "because it's possible.\""""


class DesignPlan(BaseModel):
    layout_notes: str
    color_palette: list[str] = Field(description="3-5 hex color codes")
    typography: str
    thumbnail_description: str = Field(description="Human-readable description, shown in the dashboard")
    image_generation_prompt: str = Field(description="Detailed prompt actually sent to the image generator")
    image_aspect_ratio: str = Field(description="One of: 1:1, 4:5, 5:4, 3:2, 2:3, 16:9, 9:16")
    recommended_additional_formats: list[str] = Field(
        description="Subset of: xlsx, docx, epub. Empty list unless one genuinely fits this product."
    )
    format_reasoning: str = Field(description="Why these additional formats were (or weren't) recommended")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def _check_image_budget():
    require_not_killed(f"an image generation call by {AGENT_NAME}")
    cap = daily_cap_for(AGENT_NAME)
    spent_today = float(get_budget_status(AGENT_NAME).get("usd_spent") or 0)
    if spent_today >= cap:
        raise BudgetExceeded(
            f"{AGENT_NAME} has spent ${spent_today:.2f} today, at or above its ${cap:.2f} daily cap. "
            "No further image generation calls will be made until tomorrow, or raise the cap "
            "in config/budget_limits.yaml."
        )


_RENDERERS = {
    "xlsx": lambda title, sections, palette: render_excel(title, sections, palette),
    "docx": lambda title, sections, palette: render_docx(title, sections, palette),
    "epub": lambda title, sections, palette: render_epub(title, sections),
}
_EXTENSIONS = {"xlsx": "xlsx", "docx": "docx", "epub": "epub"}


def produce_design_plan(product: dict) -> dict:
    sections = product["content"].get("sections", [])
    title = product["title"]
    user_message = f"Product title: {title}\n\nContent sections:\n" + "\n\n".join(sections)

    plan = call_agent(
        agent_name=AGENT_NAME,
        decision_type="design_plan",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=DesignPlan,
        related_table="products",
        related_id=product["id"],
        max_tokens=8192,  # this schema grew (image prompt + aspect ratio + formats) — same
                          # truncation fix as product_development.py's content drafts
    )

    _check_image_budget()
    image_bytes = stability.generate_image(
        prompt=plan.image_generation_prompt,
        aspect_ratio=plan.image_aspect_ratio,
        negative_prompt=_DEFAULT_NEGATIVE_PROMPT,
    )
    record_spend(AGENT_NAME, tokens_used=0, usd_spent=stability.USD_PER_IMAGE)
    image_artifact_id = save_binary_artifact(
        related_table="products", related_id=product["id"], artifact_type="thumbnail_image",
        content_bytes=image_bytes, filename_hint="thumbnail", ext="png",
    )
    image_path = get_artifact(image_artifact_id)["storage_path"]

    pdf_bytes = render_printable_pdf(
        title=title, sections=sections, color_palette=plan.color_palette,
        typography=plan.typography, image_path=image_path,
    )
    pdf_artifact_id = save_binary_artifact(
        related_table="products", related_id=product["id"], artifact_type="product_pdf",
        content_bytes=pdf_bytes, filename_hint="printable", ext="pdf",
    )

    bundle_files = {"printable.pdf": pdf_bytes, "thumbnail.png": image_bytes}
    format_artifact_ids: dict[str, int] = {}

    for fmt in plan.recommended_additional_formats:
        fmt = fmt.strip().lower()
        if fmt not in _VALID_ADDITIONAL_FORMATS:
            continue
        file_bytes = _RENDERERS[fmt](title, sections, plan.color_palette)
        artifact_id = save_binary_artifact(
            related_table="products", related_id=product["id"], artifact_type=f"product_{fmt}",
            content_bytes=file_bytes, filename_hint=fmt, ext=_EXTENSIONS[fmt],
        )
        format_artifact_ids[f"{fmt}_artifact_id"] = artifact_id
        bundle_files[f"product.{_EXTENSIONS[fmt]}"] = file_bytes

    bundle_bytes = bundle_zip(bundle_files)
    bundle_artifact_id = save_binary_artifact(
        related_table="products", related_id=product["id"], artifact_type="delivery_bundle",
        content_bytes=bundle_bytes, filename_hint="bundle", ext="zip",
    )

    design_asset_refs = {
        "layout_notes": plan.layout_notes,
        "color_palette": plan.color_palette,
        "typography": plan.typography,
        "thumbnail_description": plan.thumbnail_description,
        "image_generation_prompt": plan.image_generation_prompt,
        "image_artifact_id": image_artifact_id,
        "pdf_artifact_id": pdf_artifact_id,
        "bundle_artifact_id": bundle_artifact_id,
        "additional_formats": plan.recommended_additional_formats,
        "format_reasoning": plan.format_reasoning,
        **format_artifact_ids,
        "note": "Real generated thumbnail (Stability AI), a real multi-page print-ready "
                "PDF, any recommended additional formats, and a ZIP bundle of all of them.",
    }
    set_product_design(product["id"], design_asset_refs)
    return design_asset_refs
