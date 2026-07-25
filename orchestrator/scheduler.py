"""Milestone 0-3 scheduler: a simple interval-based loop, not a distributed job queue
(spec Section 5.1 — this scale doesn't need Temporal/Celery/Airflow).

Usage: python -m orchestrator.scheduler
"""
import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv

from core.guardrails import kill_switch_active
from orchestrator.digest import save_digest
from orchestrator.workflow import run_daily_maintenance_pass, run_full_pipeline_pass, run_product_pipeline_pass

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

PIPELINE_INTERVAL_MINUTES = 30
DAILY_JOB_INTERVAL_HOURS = 24


def tick():
    if kill_switch_active():
        logger.warning("KILL_SWITCH_ENGAGED=true — skipping this pipeline pass entirely.")
        return

    logger.info("Running opportunity pipeline pass (research -> score -> forecast -> CEO review)...")
    result = run_full_pipeline_pass()
    logger.info(
        "Opportunity pass complete: %d new opportunities, %d scored, %d forecasted, "
        "%d CEO-reviewed, %d stalled workflows.",
        len(result["new_opportunities"]), len(result["newly_scored"]), len(result["newly_forecasted"]),
        len(result["ceo_reviewed"]), len(result["stalled_workflows"]),
    )

    logger.info("Running product pipeline pass (ideation -> risk screening -> ... -> publish)...")
    product_result = run_product_pipeline_pass()
    logger.info(
        "Product pass complete: %d concepts (%d risk-cleared, %d risk-blocked), %d products, "
        "%d designed, %d QA-passed (%d escalated), %d listings, %d priced, %d publish attempts.",
        len(product_result["new_concepts"]), len(product_result["risk"]["cleared"]),
        len(product_result["risk"]["blocked"]), len(product_result["new_products"]),
        len(product_result["newly_designed"]), len(product_result["qa"]["passed"]),
        len(product_result["qa"]["escalated"]), len(product_result["new_listings"]),
        len(product_result["newly_priced"]), len(product_result["publish_attempts"]),
    )


def daily_tick():
    """Spec Section 2 (Agent 18) + Section 5.6: backup, collector health/repair,
    throughput report, and the human digest — on a slower cadence than the main pipeline.
    """
    logger.info("Running daily maintenance pass (backup, collector health, throughput)...")
    maintenance = run_daily_maintenance_pass()
    logger.info("Daily maintenance complete: backup=%s, collector health=%s.",
                maintenance["maintenance"]["backup"]["status"],
                maintenance["maintenance"]["collector_health"]["health"])

    digest_path = save_digest()
    logger.info("Daily digest saved to %s", digest_path)


def main():
    scheduler = BlockingScheduler()
    scheduler.add_job(tick, "interval", minutes=PIPELINE_INTERVAL_MINUTES)
    scheduler.add_job(daily_tick, "interval", hours=DAILY_JOB_INTERVAL_HOURS)
    logger.info("Scheduler starting — pipeline pass every %d minutes, maintenance/digest every %d hours. "
                "Running one of each immediately.", PIPELINE_INTERVAL_MINUTES, DAILY_JOB_INTERVAL_HOURS)
    tick()
    daily_tick()
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


if __name__ == "__main__":
    main()
