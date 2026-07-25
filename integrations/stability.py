"""Stability AI — real image generation. This is what makes Design & Visual Production
produce an actual finished graphic instead of a text specification a human has to
execute (agents/design_visual_production.py). Requires STABILITY_API_KEY — get one at
https://platform.stability.ai/account/keys.

API reference: https://platform.stability.ai/docs/api-reference#tag/Generate/paths/
~1v2beta~1stable-image~1generate~1core/post
"""
import os

import requests

from integrations.base import has_credentials, stability_limiter

_ENDPOINT = "https://api.stability.ai/v2beta/stable-image/generate/core"

# Stability's "Core" tier costs 3 credits per generation; at their standard $10/1000-credit
# rate that's ~$0.03/image. Used only for the local budget guardrail, not a billing-accurate
# figure — check https://platform.stability.ai/pricing for current rates.
USD_PER_IMAGE = 0.03

_VALID_ASPECT_RATIOS = {"1:1", "16:9", "21:9", "2:3", "3:2", "4:5", "5:4", "9:16", "9:21"}


def generate_image(prompt: str, aspect_ratio: str = "1:1", output_format: str = "png",
                    negative_prompt: str | None = None) -> bytes:
    """Returns raw image bytes on success. Raises on any failure — callers (via
    core's retry/escalate machinery) decide how to handle that, this wrapper doesn't
    silently degrade to a placeholder.
    """
    if not has_credentials("STABILITY_API_KEY"):
        raise RuntimeError(
            "STABILITY_API_KEY is not set. Get one at https://platform.stability.ai/account/keys "
            "and add it to .env."
        )
    if aspect_ratio not in _VALID_ASPECT_RATIOS:
        aspect_ratio = "1:1"

    stability_limiter.before_call()
    try:
        data = {"prompt": prompt, "aspect_ratio": aspect_ratio, "output_format": output_format}
        if negative_prompt:
            data["negative_prompt"] = negative_prompt

        response = requests.post(
            _ENDPOINT,
            headers={
                "Authorization": f"Bearer {os.environ['STABILITY_API_KEY']}",
                "Accept": "image/*",
            },
            # Stability's v2beta endpoints require multipart/form-data even when there's
            # no actual file field (text-to-image has no input image) — an empty `files`
            # dict is what forces requests to encode the request that way.
            files={"none": (None, "")},
            data=data,
            timeout=60,
        )
        if response.status_code != 200:
            raise RuntimeError(f"Stability AI returned {response.status_code}: {response.text[:500]}")
        stability_limiter.record_success()
        return response.content
    except Exception:
        stability_limiter.record_failure()
        raise
