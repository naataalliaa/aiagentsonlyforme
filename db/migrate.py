"""Milestone 0: apply schema.sql to Neon. Idempotent — safe to re-run.

Usage: python -m db.migrate
"""
import os

from db.connection import get_conn

_SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "schema.sql")


def run():
    with open(_SCHEMA_PATH) as f:
        ddl = f.read()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(ddl)
        cur.close()
    print("Schema applied successfully.")


if __name__ == "__main__":
    run()
