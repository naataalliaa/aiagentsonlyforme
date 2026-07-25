"""Agent 14 — Customer Experience Agent (skeleton).

Mission: handle support inquiries, reviews, and refund root-cause tagging. Activates
in Milestone 5 (spec Section 5.8), once there is a live product with real customers.
"""
from pydantic import BaseModel, Field

from agents._stub import log_not_implemented

AGENT_NAME = "customer_experience"


class SupportResolution(BaseModel):
    root_cause_tag: str
    resolution_summary: str
    escalate_to_qa: bool
    confidence: float = Field(ge=0, le=1)


def handle_customer_event(product_id: int, event_type: str, content: str) -> None:
    log_not_implemented(
        AGENT_NAME, "support_resolution",
        {"product_id": product_id, "event_type": event_type, "content": content},
    )
    raise NotImplementedError("Customer Experience Agent is not yet implemented (see Milestone 5).")
