"""Agent 7 — Product Development Agent.

Drafts the actual core content of a product from an approved concept, and revises it
when Quality Assurance sends back specific issues (spec Section 2, Agent 7: "revise
until it passes quality gates"). Content is stored as structured JSON (sections/fields)
rather than a rendered file — rendering into an actual PDF/Notion doc is Design &
Visual Production's job, and a real renderer is out of scope for this build (no
document-generation library is wired in; see design_visual_production.py).
"""
from pydantic import BaseModel, Field

from agents.data_infrastructure import save_artifact
from core.llm import call_agent
from db.queries import get_product, insert_product, update_product_content

AGENT_NAME = "product_development"

SYSTEM_PROMPT = """You are the Product Development Agent. Given an approved concept
(differentiation angle, target audience, format), draft the actual core content of the
digital product — real section headers, real worksheet items, real template fields,
not placeholders. Match the target audience's skill level. Any factual claim must be
something a person could verify; do not include unverifiable claims (spec decision
rule) — if in doubt, cut the claim rather than including it."""

REVISION_SYSTEM_PROMPT = """You are the Product Development Agent, revising a product
draft based on specific Quality Assurance feedback. Fix exactly the issues listed —
do not introduce unrelated changes, and do not remove content that QA did not flag."""


class ProductDraft(BaseModel):
    title: str
    sections: list[str] = Field(description="Full text of each section/worksheet item/template field, in order")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def draft_content(concept: dict) -> int:
    user_message = (
        f"Differentiation angle: {concept['differentiation_angle']}\n"
        f"Target audience: {concept['target_audience']}\n"
        f"Format: {concept['format']}"
    )

    draft = call_agent(
        agent_name=AGENT_NAME,
        decision_type="product_draft",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=ProductDraft,
        related_table="concepts",
        related_id=concept["id"],
        max_tokens=8192,  # real multi-section content needs more room than the 4096 default
    )

    product_id = insert_product(
        concept_id=concept["id"],
        title=draft.title,
        content={"sections": draft.sections},
    )
    save_artifact(
        related_table="products", related_id=product_id, artifact_type="product_content",
        content="\n\n".join(draft.sections), filename_hint="content_v1",
    )
    return product_id


def revise_content(product_id: int, qa_issues: str) -> None:
    product = get_product(product_id)
    if product is None:
        raise ValueError(f"No product with id={product_id}")

    current_sections = product["content"].get("sections", [])
    user_message = (
        f"Current draft (version {product['content_version']}):\n" + "\n\n".join(current_sections) +
        f"\n\nQA issues to fix:\n{qa_issues}"
    )

    revised = call_agent(
        agent_name=AGENT_NAME,
        decision_type="product_revision",
        system_prompt=REVISION_SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=ProductDraft,
        related_table="products",
        related_id=product_id,
        max_tokens=8192,
    )

    update_product_content(product_id, content={"sections": revised.sections}, bump_version=True)
    save_artifact(
        related_table="products", related_id=product_id, artifact_type="product_content",
        content="\n\n".join(revised.sections),
        filename_hint=f"content_v{product['content_version'] + 1}",
    )
