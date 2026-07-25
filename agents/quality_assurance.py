"""Agent 15 — Quality Assurance Agent.

The real gate: spec Section 2 decision rule is "a product cannot be published without
a passing QA report" — enforced by the orchestrator only advancing failing products
back to Product Development for revision, never forward to SEO/listing. Bounded
retries are enforced by the caller (orchestrator/workflow.py), not here, per the
guardrail concern in spec Section 5.0 about agents looping indefinitely.
"""
from pydantic import BaseModel, Field

from core.llm import call_agent
from db.queries import insert_qa_report

AGENT_NAME = "quality_assurance"

SYSTEM_PROMPT = """You are the Quality Assurance Agent. Review a product's content and
design plan against three checks: (1) content accuracy/completeness for the stated
audience, (2) design polish and internal consistency (palette/typography match the
content's tone), (3) no unverifiable factual claims. Be a real gate, not a rubber
stamp — if something is generic, incomplete, or would embarrass the business if a
customer saw it, fail it with a specific, actionable issue list."""


class QAResult(BaseModel):
    passed: bool
    issues: str = Field(description="Specific, actionable issues if failed; 'none' if passed")
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def review_product(product: dict) -> QAResult:
    sections = product["content"].get("sections", [])
    design = product.get("design_asset_refs") or {}

    user_message = (
        f"Product title: {product['title']}\n\nContent sections:\n" + "\n\n".join(sections) +
        f"\n\nDesign plan:\n{design}"
    )

    result = call_agent(
        agent_name=AGENT_NAME,
        decision_type="qa_result",
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        output_schema=QAResult,
        related_table="products",
        related_id=product["id"],
    )

    insert_qa_report(
        product_id=product["id"],
        content_version=product["content_version"],
        passed=result.passed,
        issues={"text": result.issues},
    )
    return result
