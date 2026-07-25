"""One-off CLI to encrypt and store a marketplace credential (spec Section 5.4).
Never put marketplace tokens directly in .env for anything beyond local dev — this
is the real destination once you have Etsy/Gumroad OAuth tokens in hand.

Usage: python scripts/store_credential.py etsy '{"access_token": "...", "refresh_token": "..."}'
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.crypto import encrypt  # noqa: E402
from db.connection import get_conn  # noqa: E402


def store(service_name: str, payload_json: str, expires_at: str | None = None):
    encrypted = encrypt(payload_json)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            """INSERT INTO credentials (service_name, encrypted_payload, expires_at)
               VALUES (%s,%s,%s)
               ON CONFLICT (service_name)
               DO UPDATE SET encrypted_payload=EXCLUDED.encrypted_payload,
                             expires_at=EXCLUDED.expires_at, updated_at=now()""",
            (service_name, encrypted, expires_at),
        )
        cur.close()
    print(f"Stored encrypted credentials for '{service_name}'.")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    store(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
