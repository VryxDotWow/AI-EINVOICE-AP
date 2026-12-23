from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import UUID


def load_project_functions():
    """Load backend modules from the project root, even when this script is run from scripts\\."""
    project_root = Path(__file__).resolve().parents[1]
    root_text = str(project_root)
    if root_text not in sys.path:
        sys.path.insert(0, root_text)
    try:
        from backend.ap_db import get_connection
        from backend.ap_intake import clear_intake
        from backend.ap_artifacts import artifact_paths
    except Exception as exc:
        raise RuntimeError(
            "Could not load the AP backend modules. Place this script inside the "
            "AI-E-INVOICING-AP project and confirm backend/ap_db.py, "
            "backend/ap_intake.py, and backend/ap_artifacts.py are present. "
            f"Underlying import error: {type(exc).__name__}: {exc}"
        ) from exc
    return get_connection, clear_intake, artifact_paths


def find_target(get_connection, intake_id: str | None, filename: str | None):
    with get_connection() as conn:
        if intake_id:
            row = conn.execute(
                """SELECT intake_id, original_filename, processing_status,
                          local_storage_path, file_sha256
                   FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE intake_id = %s""",
                (UUID(intake_id),),
            ).fetchone()
            return [dict(row)] if row else []

        rows = conn.execute(
            """SELECT intake_id, original_filename, processing_status,
                      local_storage_path, file_sha256
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE LOWER(original_filename) = LOWER(%s)
               ORDER BY uploaded_at DESC""",
            (filename,),
        ).fetchall()
        return [dict(row) for row in rows]


def registered_guard(get_connection, file_sha256: str | None) -> bool:
    if not file_sha256:
        return False
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM public.AP_INVOICE_SUMMARY WHERE file_sha256=%s LIMIT 1",
            (file_sha256,),
        ).fetchone()
        return row is not None


def list_fk_children(get_connection):
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT child_ns.nspname AS child_schema,
                      child.relname AS child_table,
                      child_col.attname AS child_column,
                      cardinality(fk.conkey) AS key_count
               FROM pg_constraint fk
               JOIN pg_class child ON child.oid=fk.conrelid
               JOIN pg_namespace child_ns ON child_ns.oid=child.relnamespace
               JOIN pg_class parent ON parent.oid=fk.confrelid
               JOIN pg_namespace parent_ns ON parent_ns.oid=parent.relnamespace
               JOIN LATERAL unnest(fk.conkey) WITH ORDINALITY AS ck(attnum, ord) ON TRUE
               JOIN LATERAL unnest(fk.confkey) WITH ORDINALITY AS pk(attnum, ord) ON pk.ord=ck.ord
               JOIN pg_attribute child_col ON child_col.attrelid=child.oid AND child_col.attnum=ck.attnum
               WHERE fk.contype='f'
                 AND parent_ns.nspname='public'
                 AND parent.relname='ap_upload_intake_queue'
               ORDER BY child_ns.nspname, child.relname"""
        ).fetchall()
        return [dict(row) for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Remove one unregistered AP upload, its PostgreSQL intake/dependent "
            "rows, original document, extracted TXT, and generated CSV files. "
            "Dry-run is the default."
        )
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--intake-id", help="Exact UUID from AP_UPLOAD_INTAKE_QUEUE")
    target.add_argument("--filename", help="Exact original_filename stored in PostgreSQL")
    parser.add_argument(
        "--execute", action="store_true",
        help="Actually perform permanent deletion. Without this flag, only preview."
    )
    args = parser.parse_args()

    if args.intake_id:
        try:
            args.intake_id = str(UUID(args.intake_id))
        except ValueError:
            parser.error("--intake-id must be a valid UUID")

    try:
        get_connection, clear_intake, artifact_paths = load_project_functions()
        matches = find_target(get_connection, args.intake_id, args.filename)
        if not matches:
            print("NOT FOUND: No matching unregistered upload was found in AP_UPLOAD_INTAKE_QUEUE.")
            return 2
        if len(matches) > 1:
            print("MORE THAN ONE MATCH. Nothing was deleted. Re-run with --intake-id:")
            for row in matches:
                print(
                    f"  intake_id={row['intake_id']} | status={row['processing_status']} "
                    f"| filename={row['original_filename']}"
                )
            return 3

        row = matches[0]
        intake_id = str(row["intake_id"])
        if registered_guard(get_connection, row.get("file_sha256")) or str(row["processing_status"]) == "COMPLETED":
            print("BLOCKED: This upload appears to be registered. No data or files were deleted.")
            print("Registered invoices must be handled through the AP register's retention controls.")
            return 4

        artifacts = artifact_paths(intake_id)
        paths = [
            ("Original document", Path(row["local_storage_path"])),
            ("Extracted TXT", artifacts["text"]),
            ("Invoice header CSV", artifacts["header_csv"]),
            ("Invoice items CSV", artifacts["items_csv"]),
        ]
        fk_children = list_fk_children(get_connection)

        print("TARGET UPLOAD")
        print(f"  Intake ID : {intake_id}")
        print(f"  Filename  : {row['original_filename']}")
        print(f"  Status    : {row['processing_status']}")
        print("FILES THAT WILL BE REMOVED")
        for label, path in paths:
            print(f"  [{ 'FOUND' if path.exists() else 'not present' }] {label}: {path}")
        print("POSTGRESQL DEPENDENT TABLES REFERENCING AP_UPLOAD_INTAKE_QUEUE")
        if fk_children:
            for child in fk_children:
                print(f"  {child['child_schema']}.{child['child_table']} ({child['child_column']})")
        else:
            print("  No declared foreign-key child tables found.")
        print("  Parent row: public.AP_UPLOAD_INTAKE_QUEUE")

        if not args.execute:
            print("\nDRY RUN ONLY — nothing has been deleted.")
            print("After checking the target, re-run the same command with --execute to delete it.")
            return 0

        result = clear_intake(intake_id)
        print("\nDELETION RESULT")
        for key, value in result.items():
            print(f"  {key}: {value}")
        print("\nFinished. Refresh the AP dashboard to reload the intake queue.")
        return 0

    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 10


if __name__ == "__main__":
    raise SystemExit(main())
