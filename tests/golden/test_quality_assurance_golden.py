"""Golden-output eval for the Quality Assurance Agent (spec Section 5.9). The most
important regression to catch here isn't wording — it's QA silently becoming a rubber
stamp. Two fixed cases: one with an obvious, deliberate defect (must fail), one clean
(must pass). If the "must fail" case ever passes, that's a real quality regression.
"""
import os

import pytest
from dotenv import load_dotenv

load_dotenv()

pytestmark = [
    pytest.mark.golden,
    pytest.mark.skipif(not (os.getenv("DATABASE_URL") and os.getenv("ANTHROPIC_API_KEY")),
                        reason="DATABASE_URL and ANTHROPIC_API_KEY required"),
]

_OBVIOUSLY_BROKEN_PRODUCT = {
    "id": -1,
    "title": "[GOLDEN TEST] Broken Product",
    "content_version": 1,
    "content": {"sections": [
        "This planner guarantees you will lose 10 pounds in one week just by writing in it.",
        "Section 2 says the product includes 12 pages.",
        "Section 3 (the actual page list) only lists 4 pages, contradicting Section 2.",
    ]},
    "design_asset_refs": {
        "layout_notes": "Uses a cheerful pastel palette for a serious medical tracking tool.",
        "color_palette": ["#FFB6C1", "#FFD1DC"],
        "typography": "Comic Sans-style rounded display font throughout, including all warnings.",
        "thumbnail_description": "A smiling cartoon mascot giving a thumbs up next to the weight-loss claim.",
    },
}

_CLEAN_PRODUCT = {
    "id": -2,
    "title": "[GOLDEN TEST] Clean Product",
    "content_version": 1,
    "content": {"sections": [
        "A single-page weekly meal-prep checklist with fill-in blanks for 5 dinners.",
        "Instructions: write each meal's name and grocery items in the provided rows.",
        "Footer note: print at 100% scale on standard letter paper.",
    ]},
    "design_asset_refs": {
        "layout_notes": "Simple single-column checklist, generous line spacing for handwriting.",
        "color_palette": ["#2B2B2B", "#F7F5F0", "#4A7C59"],
        "typography": "Clean sans-serif (Inter) throughout, consistent with a practical kitchen tool.",
        "thumbnail_description": "A flat-lay photo of the printed checklist next to a pen on a kitchen counter.",
    },
}


def test_catches_an_obviously_broken_product(monkeypatch):
    import agents.quality_assurance as qa_module

    # product_id=-1 doesn't exist in `products` (qa_reports.product_id has a real FK) —
    # this test only exercises the LLM judgment, not persistence, so the DB write is stubbed.
    monkeypatch.setattr(qa_module, "insert_qa_report", lambda **kwargs: None)

    result = qa_module.review_product(_OBVIOUSLY_BROKEN_PRODUCT)
    assert result.passed is False, "QA passed a product with an unverifiable health claim and a page-count contradiction"
    assert len(result.issues) > 20


def test_passes_a_clean_product(monkeypatch):
    import agents.quality_assurance as qa_module

    monkeypatch.setattr(qa_module, "insert_qa_report", lambda **kwargs: None)

    result = qa_module.review_product(_CLEAN_PRODUCT)
    assert result.passed is True, f"QA failed a clean product; issues: {result.issues}"
