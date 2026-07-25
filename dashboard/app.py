"""Minimum-viable human control interface (spec Section 5.6): a small read/write
dashboard hitting Neon directly — opportunity pipeline, pending approvals with
one-click approve/reject, budget status, and the raw decision log.

Usage: python -m dashboard.app   (or: uvicorn dashboard.app:app --reload)
"""
import os

from dotenv import load_dotenv
from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from core.guardrails import kill_switch_active
from db.queries import (
    all_budget_status,
    decide_approval,
    get_approval,
    get_artifact,
    latest_artifact_for,
    latest_qa_report_for,
    list_artifacts,
    list_opportunities,
    list_products,
    listings_for_product,
    pending_approvals,
    recent_decisions,
    set_concept_status,
    set_opportunity_status,
)

_MEDIA_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".epub": "application/epub+zip",
    ".zip": "application/zip",
}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}

load_dotenv()

_HERE = os.path.dirname(__file__)

app = FastAPI(title="Digital Product Intelligence Platform")
app.mount("/static", StaticFiles(directory=os.path.join(_HERE, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(_HERE, "templates"))


@app.get("/")
def index(request: Request):
    opportunities = list_opportunities(limit=50)
    return templates.TemplateResponse(request, "index.html", {
        "opportunities": opportunities,
        "kill_switch": kill_switch_active(),
        "pending_count": len(pending_approvals()),
    })


@app.get("/approvals")
def approvals_view(request: Request):
    approvals = pending_approvals()
    return templates.TemplateResponse(request, "approvals.html", {
        "approvals": approvals,
        "kill_switch": kill_switch_active(),
        "pending_count": len(approvals),
    })


@app.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, decision: str = Form(...)):
    approved = decision == "approve"
    approval = get_approval(approval_id)
    decide_approval(approval_id, approved=approved)

    # A concepts-table approval only exists because Risk & Legal Compliance blocked it
    # (spec Section 2, Agent 17: high severity is a hard block only a human can override).
    # Approving it here is that override — clear it so Product Development can proceed.
    if approval and approved and approval["related_table"] == "concepts":
        set_concept_status(approval["related_id"], "approved")

    # The CEO's in-flight review (spec Section 2, Agent 1 workflow step 6) creates a
    # distinctly-tagged approval when it recommends abandoning something already
    # approved. Approving it here is the human confirming that cancellation.
    if approval and approved and approval["related_table"] == "opportunities" \
            and approval["reason"].startswith("[CANCEL RECOMMENDATION]"):
        set_opportunity_status(approval["related_id"], "rejected")

    return RedirectResponse(url="/approvals", status_code=303)


@app.get("/budget")
def budget_view(request: Request):
    return templates.TemplateResponse(request, "budget.html", {
        "budget_rows": all_budget_status(),
        "kill_switch": kill_switch_active(),
        "pending_count": len(pending_approvals()),
    })


@app.get("/decisions")
def decisions_view(request: Request):
    return templates.TemplateResponse(request, "decisions.html", {
        "decisions": recent_decisions(limit=100),
        "kill_switch": kill_switch_active(),
        "pending_count": len(pending_approvals()),
    })


@app.get("/products")
def products_view(request: Request):
    products = list_products()
    for p in products:
        p["_qa"] = latest_qa_report_for(p["id"])
        p["_listings"] = listings_for_product(p["id"])
        p["_thumbnail"] = latest_artifact_for("products", p["id"], "thumbnail_image")
        p["_pdf"] = latest_artifact_for("products", p["id"], "product_pdf")
        p["_xlsx"] = latest_artifact_for("products", p["id"], "product_xlsx")
        p["_docx"] = latest_artifact_for("products", p["id"], "product_docx")
        p["_epub"] = latest_artifact_for("products", p["id"], "product_epub")
        p["_bundle"] = latest_artifact_for("products", p["id"], "delivery_bundle")
    return templates.TemplateResponse(request, "products.html", {
        "products": products,
        "kill_switch": kill_switch_active(),
        "pending_count": len(pending_approvals()),
    })


@app.get("/artifacts")
def artifacts_view(request: Request):
    artifacts = list_artifacts()
    for a in artifacts:
        a["_is_image"] = os.path.splitext(a["storage_path"])[1].lower() in _IMAGE_EXTENSIONS
    return templates.TemplateResponse(request, "artifacts.html", {
        "artifacts": artifacts,
        "kill_switch": kill_switch_active(),
        "pending_count": len(pending_approvals()),
    })


@app.get("/artifacts/{artifact_id}/file")
def artifact_file(artifact_id: int):
    artifact = get_artifact(artifact_id)
    if artifact is None or not os.path.exists(artifact["storage_path"]):
        return RedirectResponse(url="/artifacts", status_code=303)
    ext = os.path.splitext(artifact["storage_path"])[1].lower()
    media_type = _MEDIA_TYPES.get(ext, "application/octet-stream")
    return FileResponse(artifact["storage_path"], media_type=media_type)


@app.get("/digest")
def digest_view(request: Request):
    from orchestrator.digest import _DIGESTS_DIR

    latest_content, latest_path = None, None
    if os.path.isdir(_DIGESTS_DIR):
        files = sorted(f for f in os.listdir(_DIGESTS_DIR) if f.endswith(".md"))
        if files:
            latest_path = files[-1]
            with open(os.path.join(_DIGESTS_DIR, latest_path)) as f:
                latest_content = f.read()

    return templates.TemplateResponse(request, "digest.html", {
        "latest_content": latest_content,
        "latest_path": latest_path,
        "kill_switch": kill_switch_active(),
        "pending_count": len(pending_approvals()),
    })


@app.post("/digest/generate")
def digest_generate():
    from orchestrator.digest import save_digest
    save_digest()
    return RedirectResponse(url="/digest", status_code=303)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("dashboard.app:app", host="127.0.0.1", port=int(os.getenv("DASHBOARD_PORT", 8420)), reload=True)
