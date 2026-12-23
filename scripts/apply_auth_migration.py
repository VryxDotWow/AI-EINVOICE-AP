from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATABASE_URL = os.getenv("DATABASE_URL", "")
MIGRATION = ROOT / "database" / "core" / "004_user_classification_workflow.sql"


def main() -> int:
    if not DATABASE_URL:
        print("ERROR: DATABASE_URL is missing from the existing project .env.")
        return 2
    if not MIGRATION.is_file():
        print(f"ERROR: Migration file not found: {MIGRATION}")
        return 2
    try:
        sql = MIGRATION.read_text(encoding="utf-8")
        with psycopg.connect(DATABASE_URL) as conn:
            with conn.transaction():
                conn.execute(sql)
            check = conn.execute(
                "SELECT to_regclass('public.ap_app_users') AS users_table, "
                "to_regclass('public.ap_classification_audit') AS audit_table"
            ).fetchone()
        if not check or not check["users_table"] or not check["audit_table"]:
            print("ERROR: Migration ran but required tables were not confirmed.")
            return 1
        print("SUCCESS: VRYX AP authentication and classification schema is ready.")
        print("Confirmed: public.AP_APP_USERS")
        print("Confirmed: public.AP_CLASSIFICATION_AUDIT")
        print("Existing invoice records were not modified.")
        return 0
    except Exception as exc:
        print(f"MIGRATION FAILED: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
