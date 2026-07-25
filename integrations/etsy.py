"""Etsy — Open API v3, OAuth 2.0 (spec Section 5.3: fully automatable once your Seller
App is approved for your own shop). Research (fetch_trending_listings) returns mock
data until ETSY_API_KEY is set; publishing/account operations are real-API-shaped but
raise NotImplementedError until the OAuth authorization-code flow is wired up and a
token exists in the `credentials` table (spec Section 5.4) — do not build a fragile
workaround around that; it is real engineering work, not a quick stub.
"""
import os

from integrations.base import etsy_limiter, has_credentials

_MOCK_TRENDING = [
    "[MOCK] Etsy trending search: 'digital budget binder 2026' — rising, 40+ new listings "
    "this month, most under 4 reviews, common complaint in reviews is 'not editable in "
    "Canva free plan'.",
    "[MOCK] Etsy trending search: 'boho nursery wall art bundle' — high competition, "
    "saturated, several sellers with 1000+ sales.",
]


def fetch_trending_listings(limit: int = 3) -> list[str]:
    if not has_credentials("ETSY_API_KEY"):
        return _MOCK_TRENDING[:limit]

    etsy_limiter.before_call()
    try:
        import requests

        resp = requests.get(
            "https://openapi.etsy.com/v3/application/listings/active",
            headers={"x-api-key": os.environ["ETSY_API_KEY"]},
            params={"limit": limit},
            timeout=10,
        )
        resp.raise_for_status()
        etsy_limiter.record_success()
        results = resp.json().get("results", [])
        return [f"{r.get('title', '')} — {r.get('description', '')[:300]}" for r in results]
    except Exception:
        etsy_limiter.record_failure()
        raise


def create_listing(listing_payload: dict) -> dict:
    raise NotImplementedError(
        "Etsy OAuth 2.0 authorization-code flow and credentials-table token storage "
        "are not yet wired up. See spec Section 5.4 (Credentials & Secrets Management) "
        "and Section 5.3 (Marketplace Integration Feasibility Matrix)."
    )


def get_account_health() -> dict:
    raise NotImplementedError("Requires a stored OAuth token — see create_listing() docstring.")
