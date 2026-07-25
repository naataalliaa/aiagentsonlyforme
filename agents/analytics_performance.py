"""Agent 16 — Analytics & Performance Agent (skeleton).

Mission: aggregate sales/traffic/conversion data across channels and detect anomalies.
Needs a live product with real traffic to have anything to aggregate — activates in
Milestone 5 (spec Section 5.8).
"""
from pydantic import BaseModel, Field

from agents._stub import log_not_implemented

AGENT_NAME = "analytics_performance"


class AnomalyAlert(BaseModel):
    metric: str
    direction: str = Field(description="spike | drop")
    magnitude: float
    reasoning: str
    confidence: float = Field(ge=0, le=1)


def detect_anomalies(product_id: int) -> None:
    log_not_implemented(AGENT_NAME, "anomaly_alert", {"product_id": product_id})
    raise NotImplementedError("Analytics & Performance Agent is not yet implemented (see Milestone 5).")
