"""Agent 9 — SEO & Listing Optimization Agent.

Drafts marketplace listing copy for a QA-passed product. Keyword selection is weighted
toward high-intent, moderate-competition terms per spec decision rule — enforced here
by instructing the model explicitly rather than a separate keyword-volume lookup (no
live marketplace search-volume API is wired in for this build).
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import insert_listing

AGENT_NAME = "seo_listing_optimization"

SYSTEM_PROMPT = """You are the SEO & Listing Optimization Agent, drafting a marketplace
listing for a finished, QA-approved product. Prefer specific, high-intent keyword
phrases a motivated buyer would actually search over generic high-volume/high-competition
terms — being found by 50 people who buy beats being found by 5000 who don't. Write the
title and description the way a real, non-spammy shop would, not keyword-stuffed."""


class ListingCopyDraft(BaseModel):
    title: str = Field(description="Marketplace listing title")
    tags: list[str] = Field(description="10-13 tags, Etsy-style")
    description: str
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def draft_listing_copy(product: dict, marketplace: str = "etsy") -> int:
    sections = product["content"].get("sections", [])
    design = product.get("design_asset_refs") or {}

    user_message = (
        f"Product title: {product['title']}\nTarget marketplace: {marketplace}\n\n"
        f"Content sections:\n" + "\n\n".join(sections) +
        f"\n\nDesign/thumbnail description: {design.get('thumbnail_description', '')}"
    )

    draft = call_agent(
        agent_name=AGENT_NAME,
        decision_type="listing_copy_draft",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=ListingCopyDraft,
        related_table="products",
        related_id=product["id"],
    )

    listing_id = insert_listing(
        product_id=product["id"],
        marketplace=marketplace,
        title=draft.title,
        tags=draft.tags,
        description=draft.description,
        status="draft",
    )
    return listing_id
