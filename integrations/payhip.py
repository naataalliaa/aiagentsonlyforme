"""Payhip — API key, fully automatable per spec Section 5.3. Stubbed until
PAYHIP_API_KEY is set and the Publishing & Distribution Agent is built out.
"""
from integrations.base import has_credentials, payhip_limiter


def list_products() -> list[dict]:
    if not has_credentials("PAYHIP_API_KEY"):
        return []
    payhip_limiter.before_call()
    raise NotImplementedError("Payhip product listing is not yet wired up.")


def create_product(payload: dict) -> dict:
    raise NotImplementedError("Payhip publishing is not yet wired up.")
