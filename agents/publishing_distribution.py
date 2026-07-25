"""Agent 11 — Publishing & Distribution Agent.

Spec Section 5.5: every publish action is approval-gated, no exceptions — so this
agent never calls a marketplace API directly off its own decision. It packages a
QA-passed, SEO-copied listing into an approval request. If you approve it AND real
Etsy/Gumroad/Payhip OAuth credentials exist (spec Section 5.4), attempt_publish() will
actually call the marketplace — UNLESS DRY_RUN_PUBLISHING is true (the default), in
which case it logs exactly what it would have done and stops there (spec Section 5.9:
dry-run mode for every action with real-world side effects). Without real credentials
at all, it logs that fact plainly and leaves the listing "ready, needs a human to
actually publish it," rather than silently doing nothing or pretending it succeeded.
"""
from core.guardrails import dry_run_active
from db.queries import create_approval, get_listing, latest_price_for_listing, log_decision, update_listing_status
from integrations import etsy, gumroad, payhip

AGENT_NAME = "publishing_distribution"

_PUBLISHERS = {
    "etsy": etsy.create_listing,
    "gumroad": gumroad.create_product,
    "payhip": payhip.create_product,
}


def request_publish_approval(listing: dict) -> int:
    price = latest_price_for_listing(listing["id"])
    price_text = f"${price['price']} {price['currency']}" if price else "no price recommendation yet"

    reason = (
        f"Listing ready for {listing['marketplace']}.\n\n"
        f"Recommended price: {price_text}\n"
        f"Title: {listing['title']}\n"
        f"Tags: {', '.join(listing['tags'] or [])}\n\n"
        f"Description:\n{listing['description']}\n\n"
        f"Approving this will attempt to publish automatically if {listing['marketplace']} "
        f"OAuth credentials are configured AND DRY_RUN_PUBLISHING=false (spec Sections 5.4, 5.9); "
        f"otherwise you'll need to copy this listing onto the marketplace by hand."
    )
    approval_id = create_approval(
        related_table="listings",
        related_id=listing["id"],
        requested_by_agent=AGENT_NAME,
        reason=reason,
    )
    update_listing_status(listing["id"], "pending_approval")
    return approval_id


def attempt_publish(listing_id: int) -> dict:
    listing = get_listing(listing_id)
    if listing is None:
        raise ValueError(f"No listing with id={listing_id}")

    publisher = _PUBLISHERS.get(listing["marketplace"])
    payload = {"title": listing["title"], "tags": listing["tags"], "description": listing["description"]}

    if dry_run_active():
        log_decision(
            agent_name=AGENT_NAME, decision_type="publish_attempt",
            inputs={"listing_id": listing_id, "marketplace": listing["marketplace"], "payload": payload},
            output={"status": "dry_run", "would_have_called": listing["marketplace"]},
            reasoning="DRY_RUN_PUBLISHING=true — this is exactly what would have been sent to "
                      f"{listing['marketplace']}, but no real API call was made. Set "
                      "DRY_RUN_PUBLISHING=false in .env once you're ready for real publishes.",
            related_table="listings", related_id=listing_id,
        )
        return {"status": "dry_run", "payload": payload}

    try:
        result = publisher(payload)
        update_listing_status(listing_id, "live")
        log_decision(
            agent_name=AGENT_NAME, decision_type="publish_attempt",
            inputs={"listing_id": listing_id, "marketplace": listing["marketplace"]},
            output={"status": "live", "result": result},
            reasoning="Marketplace API call succeeded.",
            related_table="listings", related_id=listing_id,
        )
        return {"status": "live", "result": result}
    except NotImplementedError as e:
        log_decision(
            agent_name=AGENT_NAME, decision_type="publish_attempt",
            inputs={"listing_id": listing_id, "marketplace": listing["marketplace"]},
            output={"status": "manual_publish_required", "reason": str(e)},
            reasoning="No real OAuth credentials/publish flow configured for this marketplace yet — "
                      "listing content is finished and approved, but a human must publish it manually.",
            related_table="listings", related_id=listing_id,
        )
        return {"status": "manual_publish_required", "reason": str(e)}
