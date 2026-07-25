"""Single entrypoint for the platform.

Usage:
  python main.py migrate                # apply the Neon schema (Milestone 0)
  python main.py pipeline-once          # one research -> score -> forecast -> CEO-review pass
  python main.py product-pipeline-once  # one ideation -> ... -> publish pass (Milestone 4)
  python main.py maintenance-once       # backup + collector health/repair + throughput report
  python main.py digest-once            # generate today's digest (saved under digests/)
  python main.py scheduler              # run everything on a loop (pipeline every 30min, maintenance/digest daily)
  python main.py dashboard              # start the human control interface on :8420
"""
import sys

_COMMANDS = {
    "migrate", "pipeline-once", "product-pipeline-once", "maintenance-once",
    "digest-once", "scheduler", "dashboard",
}


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in _COMMANDS:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]

    if command == "migrate":
        from db.migrate import run
        run()
    elif command == "pipeline-once":
        from orchestrator.workflow import run_full_pipeline_pass
        result = run_full_pipeline_pass()
        print(result)
    elif command == "product-pipeline-once":
        from orchestrator.workflow import run_product_pipeline_pass
        result = run_product_pipeline_pass()
        print(result)
    elif command == "maintenance-once":
        from orchestrator.workflow import run_daily_maintenance_pass
        result = run_daily_maintenance_pass()
        print(result)
    elif command == "digest-once":
        from orchestrator.digest import save_digest
        path = save_digest()
        print(f"Digest saved to {path}")
    elif command == "scheduler":
        from orchestrator.scheduler import main as scheduler_main
        scheduler_main()
    elif command == "dashboard":
        import os
        import uvicorn
        uvicorn.run("dashboard.app:app", host="127.0.0.1", port=int(os.getenv("DASHBOARD_PORT", 8420)), reload=False)


if __name__ == "__main__":
    main()
