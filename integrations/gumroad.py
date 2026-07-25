"""Gumroad — API key/OAuth, fully automatable per spec Section 5.3. Real calls require
GUMROAD_ACCESS_TOKEN; publishing operations raise NotImplementedError until then.
"""
import os

from integrations.base import gumroad_limiter, has_credentials


def list_products() -> list[dict]:
    if not has_credentials("GUMROAD_ACCESS_TOKEN"):
        return []

    gumroad_limiter.before_call()
    try:
        import requests

        resp = requests.get(
            "https://api.gumroad.com/v2/products",
            params={"access_token": os.environ["GUMROAD_ACCESS_TOKEN"]},
            timeout=10,
        )
        resp.raise_for_status()
        gumroad_limiter.record_success()
        return resp.json().get("products", [])
    except Exception:
        gumroad_limiter.record_failure()
        raise


def create_product(payload: dict) -> dict:
    raise NotImplementedError("Gumroad publishing is not yet wired up — GUMROAD_ACCESS_TOKEN is present "
                              "but the create-product flow (Publishing & Distribution Agent) isn't built yet.")
