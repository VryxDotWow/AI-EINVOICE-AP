from __future__ import annotations

from datetime import datetime, timezone, date
from pathlib import Path
import os
import shutil
import hashlib
import json
import threading
import time
import subprocess
import zipfile

from flask import jsonify, request, session
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from backend import ap_config
settings = ap_config.settings
PROJECT_ROOT = Path(getattr(ap_config, "PROJECT_ROOT", Path(__file__).resolve().parents[1])).resolve()
from backend.ap_db import get_connection
from backend import ap_auth, ap_action_security

# Deliberately restricted to invoice working directories. Never scan the project root.
# Include the five designated invoice folders whether this installation keeps
# them directly under the project root (as shown in the user's Explorer view)
# or under DATA_DIR. Never scan arbitrary project folders or Downloads.
_INVOICE_FOLDER_NAMES = (
    "Approved-Documents",
    "Extracted-CSV",
    "Extracted-Text",
    "Extracted-XLSX",
    "Uploaded-Doc",
)
INVOICE_DIRS = tuple(dict.fromkeys(
    [PROJECT_ROOT / name for name in _INVOICE_FOLDER_NAMES]
    + [settings.DATA_DIR / name for name in _INVOICE_FOLDER_NAMES]
    + [settings.UPLOAD_DIR]
))
INVOICE_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".xlsx", ".xls", ".txt", ".csv"}
BACKUP_ROOT = PROJECT_ROOT / "backups" / "invoice-purge"
# Explicit child-first allowlist. No master, user, configuration, or system tables.
PURGE_TABLES = (
    "AP_PRODUCT_RESEARCH_LOG",
    "AP_UNIDENTIFIED_ITEMS_REVIEW",
    "AP_INVOICE_AUDIT_LOG",
    "AP_INVOICE_ITEMS",
    "AP_INPUT_VAT",
    "AP_INVOICE_TOTAL_AMT",
    "AP_CLASSIFICATION_AUDIT",
    "AP_UPLOAD_INTAKE_AUDIT_LOG",
    "AP_REVERSAL_CASES",
    "AP_INVOICE_SUMMARY",
    "AP_UPLOAD_INTAKE_QUEUE",
)




# Live progress state is process-local and shared with the progress polling route.
_PROGRESS_LOCK = threading.Lock()
_PROGRESS = {"running": False, "stage": "Idle", "current": 0, "total": 0,
              "message": "No operation running.", "started": None, "updated": None}

def _set_progress(stage, current=0, total=0, message="", running=True):
    now = time.time()
    with _PROGRESS_LOCK:
        _PROGRESS.update({"running": bool(running), "stage": str(stage),
                          "current": int(current or 0), "total": int(total or 0),
                          "message": str(message), "updated": now})
        if running and not _PROGRESS.get("started"):
            _PROGRESS["started"] = now
        if not running:
            _PROGRESS["started"] = None

def _progress_snapshot():
    with _PROGRESS_LOCK:
        result = dict(_PROGRESS)
    started = result.get("started")
    result["elapsed_seconds"] = max(0, int(time.time() - started)) if started else 0
    return result

def _invoice_state_signature():
    """Fingerprint AP row counts plus designated invoice file paths and metadata."""
    with get_connection() as conn:
        rows = _table_counts(conn)
        database = conn.execute("SELECT current_database() AS name").fetchone()["name"]
    files = []
    for root, path in _invoice_files():
        try:
            stat = path.stat()
            files.append((str(path.resolve()), int(stat.st_size), int(stat.st_mtime_ns)))
        except OSError:
            raise RuntimeError("Invoice files changed while backup authorization was being checked.")
    payload = {"database": database, "tables": rows, "files": sorted(files)}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"database": database, "tables": rows, "files": len(files), "sha256": digest}


def _admin_required():
    user = ap_auth.current_user()
    return bool(user and int(user.get("user_level", 0)) >= 3 and user.get("is_admin"))


def _invoice_files():
    found = []
    for root in INVOICE_DIRS:
        root = root.resolve()
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in INVOICE_EXTENSIONS:
                # Reject symlinks and anything resolving outside its designated root.
                try:
                    resolved = path.resolve(strict=True)
                    resolved.relative_to(root)
                    if not path.is_symlink():
                        found.append((root, path))
                except (OSError, ValueError):
                    continue
    return found


def _archive_invoice_file(archive, source: Path, archive_name: Path, attempts: int = 8):
    """Archive one invoice file with bounded retries for transient Windows locks.

    A file is never silently omitted: persistent access denial raises a
    path-specific error so the backup cannot authorize PURGE with missing data.
    """
    source = Path(source)
    last_error = None
    delays = (0.25, 0.5, 1.0, 1.5, 2.0, 2.0, 2.0)
    for attempt in range(attempts):
        try:
            # Read through an explicit handle so access errors are attributed
            # to the source file, not hidden inside ZipFile.write().
            with source.open("rb") as stream:
                archive.writestr(archive_name, stream.read())
            return
        except PermissionError as exc:
            last_error = exc
            if attempt < attempts - 1:
                import time
                time.sleep(delays[min(attempt, len(delays) - 1)])
    raise PermissionError(
        f"BACKUP CANNOT READ INVOICE FILE: '{source}'. Windows denied access "
        f"after {attempts} attempts ({last_error}). Close Excel, File Explorer "
        f"Preview pane, or any program using this file, then retry BACKUP. "
        f"PURGE remains blocked; no files were intentionally skipped."
    ) from last_error



TARGET_DATABASE = "vryx_einvoice_ap"

def _assert_target_database(conn):
    current = conn.execute("SELECT current_database() AS name").fetchone()["name"]
    if current != TARGET_DATABASE:
        raise RuntimeError(f"Safety stop: connected database is '{current}', but this operation is restricted to '{TARGET_DATABASE}'. No changes were made.")
    return current

def _table_counts(conn):
    _assert_target_database(conn)
    rows = []
    for table in PURGE_TABLES:
        exists = conn.execute("SELECT to_regclass(%s) AS rel", (f"public.{table}",)).fetchone()["rel"]
        if exists:
            count = conn.execute(f'SELECT COUNT(*) AS n FROM public."{table.lower()}"').fetchone()["n"]
            rows.append({"table": table, "rows": int(count)})
    return rows


def _pg_dump(backup_dir: Path):
    if not settings.DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured; backup cannot continue.")
    info = conninfo_to_dict(settings.DATABASE_URL)
    if info.get("dbname") != TARGET_DATABASE:
        raise RuntimeError(f"Safety stop: DATABASE_URL targets '{info.get('dbname')}', not '{TARGET_DATABASE}'.")
    dump_path = backup_dir / "postgresql-invoice-database.dump"
    exe = shutil.which("pg_dump") or os.getenv("PG_DUMP_PATH")
    if not exe:
        # Windows PostgreSQL installers commonly keep pg_dump under Program Files\PostgreSQL\<version>\bin.
        candidates = sorted(Path(os.getenv("ProgramFiles", r"C:\Program Files" )).glob("PostgreSQL/*/bin/pg_dump.exe"), reverse=True)
        exe = str(candidates[0]) if candidates else None
    if not exe or not Path(exe).is_file():
        raise RuntimeError("pg_dump was not found. Add PostgreSQL\bin to PATH or set PG_DUMP_PATH in .env; no purge was performed.")
    safe_info = {k: v for k, v in info.items() if k != "password"}
    safe_conninfo = make_conninfo(**safe_info)
    args = [exe, "--format=custom", "--no-owner", "--file", str(dump_path), "--dbname", safe_conninfo]
    env = os.environ.copy()
    if info.get("password"):
        env["PGPASSWORD"] = str(info["password"])
    result = subprocess.run(args, capture_output=True, text=True, env=env, timeout=600)
    if result.returncode != 0 or not dump_path.exists() or dump_path.stat().st_size == 0:
        raise RuntimeError("PostgreSQL backup failed: " + (result.stderr.strip()[-1200:] or "pg_dump returned no usable file"))
    return dump_path


def _pg_dump_sql(backup_dir: Path):
    info = conninfo_to_dict(settings.DATABASE_URL)
    if info.get("dbname") != TARGET_DATABASE:
        raise RuntimeError(f"Safety stop: DATABASE_URL targets '{info.get('dbname')}', not '{TARGET_DATABASE}'.")
    exe = shutil.which("pg_dump") or os.getenv("PG_DUMP_PATH")
    if not exe:
        candidates = sorted(Path(os.getenv("ProgramFiles", r"C:\Program Files")).glob("PostgreSQL/*/bin/pg_dump.exe"), reverse=True)
        exe = str(candidates[0]) if candidates else None
    if not exe or not Path(exe).is_file():
        raise RuntimeError("pg_dump was not found; readable SQL backup cannot be created.")
    out = backup_dir / "postgresql-invoice-database.sql"
    safe = {k: v for k, v in info.items() if k != "password"}
    env = os.environ.copy()
    if info.get("password"): env["PGPASSWORD"] = str(info["password"])
    args = [exe, "--data-only", "--no-owner", "--file", str(out), "--dbname", make_conninfo(**safe)]
    r = subprocess.run(args, capture_output=True, text=True, env=env, timeout=600)
    if r.returncode or not out.exists() or out.stat().st_size == 0:
        raise RuntimeError("Readable SQL backup failed: " + (r.stderr.strip()[-1000:] or "pg_dump returned no usable SQL file"))
    return out


def _parse_candidate_date(value):
    if not value:
        return None
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _queue_invoice_number(row):
    result = row.get("extraction_result") or {}
    if isinstance(result, str):
        try: result = json.loads(result)
        except Exception: result = {}
    fields = result.get("fields") or {}
    return str(fields.get("invoice_number_candidate") or "").strip()


def _queue_transaction_date(row):
    result = row.get("extraction_result") or {}
    if isinstance(result, str):
        try: result = json.loads(result)
        except Exception: result = {}
    fields = result.get("fields") or {}
    return _parse_candidate_date(fields.get("transaction_date_candidate") or fields.get("invoice_date_candidate"))


def _queue_files(queue_rows, invoice_ids=()):
    paths = set()
    tokens = set(str(x).lower() for x in invoice_ids)
    for row in queue_rows:
        for key in ("local_storage_path", "original_filename"):
            value = row.get(key)
            if value:
                paths.add(str(value).lower())
                paths.add(Path(str(value)).name.lower())
        for key in ("intake_id", "file_sha256"):
            value = row.get(key)
            if value:
                tokens.add(str(value).lower())
                if key == "file_sha256": tokens.add(str(value)[:12].lower())
    files = []
    for root, path in _invoice_files():
        resolved = str(path.resolve()).lower()
        name = path.name.lower()
        if resolved in paths or str(path).lower() in paths or name in paths or any(t and t in name for t in tokens):
            files.append((root, path))
    return files


def _journal_linked_intake_ids(conn, intake_ids):
    """Return intake IDs whose VAT rows already reference a journal.

    Intake-only uploads must not be purged if an accounting journal is linked,
    even when AP_INVOICE_SUMMARY has no matching row. A NULL journal_id is
    eligible; a non-NULL journal_id is protected.
    """
    if not intake_ids:
        return set()
    exists = conn.execute(
        "SELECT to_regclass('public.ap_input_vat') AS rel"
    ).fetchone()["rel"]
    if not exists:
        return set()
    columns = {r["column_name"] for r in conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema='public' AND table_name='ap_input_vat'"
    ).fetchall()}
    if not {"intake_id", "journal_id"}.issubset(columns):
        return set()
    rows = conn.execute(
        """SELECT DISTINCT intake_id::text AS intake_id
           FROM public.ap_input_vat
           WHERE intake_id::text = ANY(%s)
             AND journal_id IS NOT NULL""",
        (intake_ids,),
    ).fetchall()
    return {str(r["intake_id"]) for r in rows}


def _find_invoice_purge_targets(conn, invoice_number: str, transaction_date: str):
    """Resolve exact invoice/date in the invoice register OR intake queue.

    Queue-only records (for example, a completed OCR intake that was blocked as
    a duplicate before registration) are valid purge targets when not posted or
    journal-linked.
    """
    tx_date = _parse_candidate_date(transaction_date)
    if not tx_date:
        raise ValueError("Transaction Date must be a valid YYYY-MM-DD date.")
    rows = conn.execute(
        """SELECT invoice_id, supplier_name, invoice_number, transaction_date, invoice_date,
                  original_filename, local_storage_path, is_posted, subtotal, vat_amount, total_amount
           FROM public.ap_invoice_summary
           WHERE lower(btrim(coalesce(invoice_number,''))) = lower(btrim(%s))
             AND transaction_date = %s::date
           ORDER BY invoice_id""", (invoice_number, tx_date)
    ).fetchall()
    queue_all = conn.execute("SELECT * FROM public.ap_upload_intake_queue ORDER BY uploaded_at").fetchall()
    queue_rows = [r for r in queue_all
                  if _queue_invoice_number(r).casefold() == invoice_number.casefold()
                  and _queue_transaction_date(r) == tx_date]
    if len(rows) > 1:
        raise ValueError(f"More than one registered invoice matches '{invoice_number}' and transaction date {tx_date}. Nothing was purged; refine the selection.")
    if not rows and not queue_rows:
        return {"invoices": [], "invoice_ids": [], "intake_ids": [], "queue_rows": [], "files": [], "target_count": 0}
    invoice_ids = [str(r["invoice_id"]) for r in rows]
    intake_ids = [str(r["intake_id"]) for r in queue_rows if r.get("intake_id")]
    if invoice_ids:
        audit_rows = conn.execute(
            """SELECT DISTINCT event_details->>'intake_id' AS intake_id
               FROM public.ap_invoice_audit_log WHERE invoice_id::text = ANY(%s)
                 AND coalesce(event_details->>'intake_id','') <> ''""", (invoice_ids,)
        ).fetchall()
        intake_ids.extend(str(r["intake_id"]) for r in audit_rows if r.get("intake_id"))
    intake_ids = sorted(set(intake_ids))
    protected = _protected_invoice_ids(conn, invoice_ids) if invoice_ids else set()
    journal_linked_intakes = _journal_linked_intake_ids(conn, intake_ids)
    # A queue-only intake can still belong to a posted invoice if the summary
    # transaction date differs or the queue date was extracted in another format.
    posted_match = conn.execute(
        """SELECT 1 FROM public.ap_invoice_summary
           WHERE lower(btrim(coalesce(invoice_number,''))) = lower(btrim(%s))
             AND coalesce(is_posted,FALSE) = TRUE LIMIT 1""",
        (invoice_number,),
    ).fetchone()
    posted = any(bool(r.get("is_posted")) for r in rows) or bool(posted_match)
    files = _build_invoice_targets(conn, rows)["files"] if rows else []
    files.extend(_queue_files(queue_rows, invoice_ids))
    files = list({str(path.resolve()): (root, path) for root, path in files}.values())
    return {"invoices": rows, "invoice_ids": invoice_ids, "intake_ids": intake_ids,
            "queue_rows": queue_rows, "files": files, "target_count": 1 if (rows or queue_rows) else 0,
            "protected_invoice_ids": sorted(protected), "is_posted": posted,
            "journal_linked_intake_ids": sorted(journal_linked_intakes),
            "is_protected": bool(posted or protected or journal_linked_intakes)}

def _protected_invoice_ids(conn, invoice_ids=None):
    """Return invoices whose item rows are referenced by journal lines.

    Journal rows are immutable accounting history. This routine never updates or
    deletes journal headers, lines, approval/audit records, or reversal links.
    """
    if invoice_ids is not None and not invoice_ids:
        return set()
    params = []
    where = ""
    if invoice_ids is not None:
        where = " AND i.invoice_id::text = ANY(%s)"
        params.append(invoice_ids)
    rows = conn.execute(
        """SELECT DISTINCT i.invoice_id::text AS invoice_id
           FROM public.ap_invoice_items i
           JOIN public.ap_journal_lines jl
             ON jl.source_invoice_item_id = i.invoice_item_id""" + where,
        tuple(params),
    ).fetchall()
    return {str(r["invoice_id"]) for r in rows}


def _build_invoice_targets(conn, invoice_rows):
    """Build deletion targets for a known set of unprotected invoice rows."""
    if not invoice_rows:
        return {"invoices": [], "invoice_ids": [], "intake_ids": [], "files": []}
    invoice_ids = [str(r["invoice_id"]) for r in invoice_rows]
    audit_rows = conn.execute(
        """SELECT DISTINCT event_details->>'intake_id' AS intake_id
           FROM public.ap_invoice_audit_log
           WHERE invoice_id::text = ANY(%s)
             AND coalesce(event_details->>'intake_id','') <> ''""",
        (invoice_ids,),
    ).fetchall()
    intake_ids = [str(r["intake_id"]) for r in audit_rows if r.get("intake_id")]
    linked_paths = {str(r["local_storage_path"]) for r in invoice_rows if r.get("local_storage_path")}
    linked_paths.update(str(r["original_filename"]) for r in invoice_rows if r.get("original_filename"))
    files = []
    for root, path in _invoice_files():
        resolved = str(path.resolve())
        if resolved in linked_paths or str(path) in linked_paths:
            files.append((root, path))
            continue
        name = path.name.lower()
        if any(i.lower() in name for i in invoice_ids + intake_ids):
            files.append((root, path))
    return {"invoices": invoice_rows, "invoice_ids": invoice_ids,
            "intake_ids": intake_ids, "files": files}


def _all_unprotected_invoice_targets(conn):
    """Resolve all non-posted, non-journal-linked invoices AND intake-only rows."""
    rows = conn.execute(
        """SELECT invoice_id, supplier_name, invoice_number, transaction_date, invoice_date,
                  original_filename, local_storage_path, is_posted, subtotal, vat_amount, total_amount
           FROM public.ap_invoice_summary ORDER BY invoice_id"""
    ).fetchall()
    protected_ids = _protected_invoice_ids(conn)
    posted_ids = {str(r["invoice_id"]) for r in rows if bool(r.get("is_posted"))}
    protected = protected_ids | posted_ids
    eligible = [r for r in rows if str(r["invoice_id"]) not in protected]
    targets = _build_invoice_targets(conn, eligible)

    queue_rows = conn.execute("SELECT * FROM public.ap_upload_intake_queue ORDER BY uploaded_at").fetchall()
    protected_numbers = {str(r.get("invoice_number") or "").casefold()
                         for r in rows if str(r["invoice_id"]) in protected}
    protected_intake_ids = set()
    if protected:
        audit_rows = conn.execute(
            """SELECT DISTINCT event_details->>'intake_id' AS intake_id
               FROM public.ap_invoice_audit_log
               WHERE invoice_id::text = ANY(%s)
                 AND coalesce(event_details->>'intake_id','') <> ''""",
            (sorted(protected),),
        ).fetchall()
        protected_intake_ids = {str(r["intake_id"]) for r in audit_rows if r.get("intake_id")}
    all_queue_intake_ids = [str(q["intake_id"]) for q in queue_rows if q.get("intake_id")]
    journal_linked_intakes = _journal_linked_intake_ids(conn, all_queue_intake_ids)
    protected_intake_ids.update(journal_linked_intakes)
    eligible_queue = []
    for q in queue_rows:
        q_number = _queue_invoice_number(q).casefold()
        q_intake_id = str(q.get("intake_id") or "")
        if q_intake_id in protected_intake_ids:
            continue
        if not q_number:
            eligible_queue.append(q)
        elif q_number not in protected_numbers:
            eligible_queue.append(q)
    queue_intake_ids = [str(q["intake_id"]) for q in eligible_queue if q.get("intake_id")]
    targets["intake_ids"] = sorted(set(targets.get("intake_ids", []) + queue_intake_ids))
    targets["queue_rows"] = eligible_queue
    targets["files"] = _queue_files(eligible_queue, targets.get("invoice_ids", []))
    # Include eligible invoice-linked files as well as queue-linked files.
    invoice_files = _build_invoice_targets(conn, eligible)["files"] if eligible else []
    targets["files"] = list({str(path.resolve()): (root, path) for root, path in invoice_files + targets["files"]}.values())

    protected_rows = [r for r in rows if str(r["invoice_id"]) in protected]
    protected_queue = []
    protected_invoice_numbers = {str(r.get("invoice_number") or "").casefold() for r in protected_rows}
    for q in queue_rows:
        if (_queue_invoice_number(q).casefold() in protected_invoice_numbers
                or str(q.get("intake_id") or "") in protected_intake_ids):
            protected_queue.append(q)
    protected_paths = {str(r.get("local_storage_path") or "").lower() for r in protected_rows}
    protected_paths.update(str(q.get("local_storage_path") or "").lower() for q in protected_queue)
    protected_paths.update(str(q.get("original_filename") or "").lower() for q in protected_queue)
    protected_tokens = set(protected)
    for q in protected_queue:
        protected_tokens.update(str(q.get(k) or "").lower() for k in ("intake_id", "file_sha256"))
        if q.get("file_sha256"): protected_tokens.add(str(q["file_sha256"])[:12].lower())
    purge_files = []
    for root, path in _invoice_files():
        resolved, name = str(path.resolve()).lower(), path.name.lower()
        if resolved in protected_paths or str(path).lower() in protected_paths or name in protected_paths:
            continue
        if any(t and t in name for t in protected_tokens):
            continue
        purge_files.append((root, path))
    targets["files"] = purge_files
    targets["protected_invoice_ids"] = sorted(protected)
    targets["protected_invoice_count"] = len(protected)
    targets["designated_file_count"] = len(purge_files)
    return targets

def _delete_selected_invoice_records(conn, targets):
    """Delete eligible invoice lifecycle rows; never mutate journal history."""
    invoice_ids = targets.get("invoice_ids", [])
    intake_ids = targets.get("intake_ids", [])
    if not invoice_ids and not intake_ids:
        return 0

    # Safety gate: posted invoices and any journal-linked invoice are immutable.
    if invoice_ids:
        posted_rows = conn.execute(
            "SELECT invoice_id::text AS invoice_id FROM public.ap_invoice_summary WHERE invoice_id::text = ANY(%s) AND coalesce(is_posted,FALSE) = TRUE",
            (invoice_ids,),
        ).fetchall()
        protected = _protected_invoice_ids(conn, invoice_ids) | {str(r["invoice_id"]) for r in posted_rows}
    else:
        protected = set()
    if protected:
        raise RuntimeError(
            "PURGE BLOCKED: this invoice has journal-line references. "
            "The invoice and its files were retained; journal history was not changed."
        )

    item_ids = [str(r["invoice_item_id"]) for r in conn.execute(
        "SELECT invoice_item_id FROM public.ap_invoice_items WHERE invoice_id::text = ANY(%s)",
        (invoice_ids,),
    ).fetchall()] if invoice_ids else []
    deleted = 0

    def delete_ids(table, column, values):
        nonlocal deleted
        if not values:
            return
        relation_name = table.lower()
        exists = conn.execute(
            "SELECT to_regclass(%s) AS rel", (f"public.{relation_name}",)
        ).fetchone()["rel"]
        if not exists:
            return
        cols = {r["column_name"] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=%s",
            (relation_name,),
        ).fetchall()}
        if column not in cols:
            return
        result = conn.execute(
            f'DELETE FROM public.{relation_name} WHERE "{column}"::text = ANY(%s)',
            (values,),
        )
        deleted += max(0, result.rowcount or 0)

    # Delete only invoice lifecycle children. Journal tables are deliberately absent.
    delete_ids("AP_PRODUCT_RESEARCH_LOG", "invoice_item_id", item_ids)
    delete_ids("AP_UNIDENTIFIED_ITEMS_REVIEW", "invoice_item_id", item_ids)
    delete_ids("AP_INVOICE_AUDIT_LOG", "invoice_id", invoice_ids)
    delete_ids("AP_INVOICE_ITEMS", "invoice_id", invoice_ids)
    delete_ids("AP_REVERSAL_CASES", "invoice_id", invoice_ids)
    delete_ids("AP_INVOICE_SUMMARY", "invoice_id", invoice_ids)

    # Intake-only duplicate/blocked uploads are removed by deleting the exact
    # parent queue row, even when AP_INVOICE_SUMMARY never received an invoice.
    # PostgreSQL then applies the verified FK rules: CASCADE removes dependent
    # AP_INPUT_VAT / AP_INVOICE_TOTAL_AMT / intake-item rows, while SET NULL
    # preserves AP_UPLOAD_INTAKE_AUDIT_LOG and AP_CLASSIFICATION_AUDIT history.
    # Never delete those audit rows directly and never touch journal tables.
    if intake_ids:
        journal_linked = _journal_linked_intake_ids(conn, intake_ids)
        if journal_linked:
            raise RuntimeError(
                "PURGE BLOCKED: one or more intake records have VAT rows linked "
                "to a journal. The intake and its files were retained."
            )
        delete_ids("AP_UPLOAD_INTAKE_QUEUE", "intake_id", intake_ids)
    return deleted


def _purge_database_scope(conn, targets=None):
    """Purge only explicitly resolved, unprotected invoice targets."""
    if targets is None:
        targets = _all_unprotected_invoice_targets(conn)
    deleted = _delete_selected_invoice_records(conn, targets)
    return deleted


def register_invoice_purge_routes(app):
    @app.get("/api/admin/invoice-purge/progress")
    def invoice_purge_progress():
        response = jsonify(_progress_snapshot())
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response

    @app.get("/api/admin/invoice-purge/preview")
    def invoice_purge_preview():
        try:
            with get_connection() as conn:
                tables = _table_counts(conn)
            files = _invoice_files()
            return jsonify({
                "tables": tables,
                "total_rows": sum(x["rows"] for x in tables),
                "files": len(files),
                "file_types": sorted({p.suffix.lower() for _, p in files}),
                "scope": [str(p) for p in INVOICE_DIRS],
            })
        except Exception as exc:
            return jsonify({"error": "Could not prepare purge preview.", "detail": str(exc)}), 503

    @app.post("/api/admin/invoice-purge/target-preview")
    def invoice_purge_target_preview():
        payload = request.get_json(silent=True) or {}
        reference = str(payload.get("invoice_number") or "").strip()
        tx_date = str(payload.get("transaction_date") or "").strip()
        if not reference or not tx_date:
            return jsonify({"error": "Enter both Invoice Reference Number and Transaction Date."}), 400
        try:
            with get_connection() as conn:
                _assert_target_database(conn)
                targets = _find_invoice_purge_targets(conn, reference, tx_date)
            return jsonify({
                "matches": targets.get("target_count", len(targets["invoices"])),
                "invoices": [{"invoice_id": str(r["invoice_id"]), "invoice_number": r["invoice_number"],
                              "transaction_date": str(r["transaction_date"] or ""),
                              "invoice_date": str(r["invoice_date"] or ""),
                              "supplier": r.get("supplier_name", ""),
                              "filename": r.get("original_filename", ""),
                              "total": str(r.get("total_amount") or ""),
                              "posted": bool(r.get("is_posted"))}
                             for r in targets["invoices"]],
                "intake_records": [{"intake_id": str(r.get("intake_id") or ""),
                                    "filename": r.get("original_filename", ""),
                                    "processing_status": r.get("processing_status", ""),
                                    "invoice_number": _queue_invoice_number(r)} for r in targets.get("queue_rows", [])],
                "protected": bool(targets.get("is_protected")),
                "files": len(targets["files"]),
            })
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except Exception as exc:
            return jsonify({"error": "Could not resolve the selected invoice.", "detail": str(exc)}), 503

    @app.post("/api/admin/invoice-purge/backup")
    def invoice_purge_backup():
        if not ap_action_security.consume("backup_invoice_data"):
            return jsonify({"error": "Password authorization is required for backup."}), 403
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        backup_dir = BACKUP_ROOT / stamp
        try:
            _set_progress("Preparing backup", 0, 4, "Checking approved AP database and invoice files.")
            state_before = _invoice_state_signature()
            backup_dir.mkdir(parents=True, exist_ok=False)
            _set_progress("PostgreSQL database backup", 1, 4, "Creating PostgreSQL custom-format dump; progress is indeterminate while pg_dump runs.")
            dump_path = _pg_dump(backup_dir)
            files_path = backup_dir / "invoice-files.zip"
            invoice_files = _invoice_files()
            file_count = 0
            _set_progress("Archiving invoice files", 0, len(invoice_files), "Archiving designated invoice files.")
            with zipfile.ZipFile(files_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for root, path in invoice_files:
                    try:
                        scope_name = root.relative_to(PROJECT_ROOT)
                    except ValueError:
                        scope_name = Path("external-data") / root.name
                    _archive_invoice_file(archive, path, Path("invoice-files") / scope_name / path.relative_to(root))
                    file_count += 1
                    _set_progress("Archiving invoice files", file_count, len(invoice_files),
                                  f"Archived {file_count} of {len(invoice_files)} invoice files.")
            _set_progress("Verifying database backup", 2, 4, "Checking PostgreSQL dump readability and ZIP integrity.")
            # Verify the database dump and archive are readable before granting purge.
            with dump_path.open("rb") as f:
                if f.read(5) != b"PGDMP":
                    raise RuntimeError("PostgreSQL dump verification failed.")
            pg_restore = shutil.which("pg_restore") or str(Path(shutil.which("pg_dump") or os.getenv("PG_DUMP_PATH") or "").with_name("pg_restore.exe"))
            if not pg_restore or not Path(pg_restore).is_file():
                raise RuntimeError("pg_restore was not found to validate the database backup. No purge is permitted.")
            check = subprocess.run([pg_restore, "--list", str(dump_path)], capture_output=True, text=True, timeout=120)
            if check.returncode != 0 or "; Archive created" not in check.stdout:
                raise RuntimeError("PostgreSQL backup could not be read by pg_restore: " + (check.stderr.strip()[-1000:] or "archive validation failed"))
            with zipfile.ZipFile(files_path, "r") as archive:
                if archive.testzip() is not None:
                    raise RuntimeError("Invoice-file backup archive verification failed.")
            _set_progress("Creating readable SQL backup", 3, 4, "Creating the readable SQL export.")
            sql_path = _pg_dump_sql(backup_dir)
            combined_path = BACKUP_ROOT / f"einvoice-ap-{stamp}.zip"
            _set_progress("Building combined backup ZIP", 3, 4, "Packaging database dump, SQL export and invoice files.")
            with zipfile.ZipFile(combined_path, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
                bundle.write(dump_path, dump_path.name)
                bundle.write(sql_path, sql_path.name)
                for root, path in _invoice_files():
                    try: scope_name = root.relative_to(PROJECT_ROOT)
                    except ValueError: scope_name = Path("external-data") / root.name
                    _archive_invoice_file(bundle, path, Path("invoice-files") / scope_name / path.relative_to(root))
            with zipfile.ZipFile(combined_path, "r") as bundle:
                if bundle.testzip() is not None: raise RuntimeError("Combined backup ZIP verification failed.")
            state_after = _invoice_state_signature()
            if state_before["sha256"] != state_after["sha256"]:
                raise RuntimeError("AP database counts or designated invoice files changed during backup. The backup cannot authorize PURGE; run BACKUP again.")
            marker = {"path": str(backup_dir), "created": datetime.now(timezone.utc).isoformat(),
                      "dump": str(dump_path), "files_archive": str(files_path),
                      "combined_zip": str(combined_path), "database": TARGET_DATABASE,
                      "state_sha256": state_after["sha256"], "verified": True}
            session["vryx_invoice_purge_backup"] = marker
            _set_progress("Backup verified", 4, 4, f"Verified database backup and {file_count} invoice files.", running=False)
            return jsonify({"success": True, "backup_dir": str(backup_dir), "database_backup": dump_path.name,
                            "file_backup": files_path.name, "sql_backup": sql_path.name, "zip_backup": combined_path.name, "files_backed_up": file_count,
                            "verified": True, "message": "Database and invoice-file backups created and verified."})
        except Exception as exc:
            session.pop("vryx_invoice_purge_backup", None)
            _set_progress("Backup failed", 0, 0, str(exc), running=False)
            # Keep any partial backup for diagnosis; never delete it automatically.
            return jsonify({"error": "BACKUP VERIFICATION FAILED — PURGE BLOCKED.", "detail": str(exc)}), 503

    @app.get("/api/admin/invoice-purge/backups")
    def invoice_purge_backups():
        try:
            with get_connection() as conn: _assert_target_database(conn)
            BACKUP_ROOT.mkdir(parents=True, exist_ok=True)
            items = sorted(BACKUP_ROOT.glob("einvoice-ap-*.zip"), key=lambda x: x.stat().st_mtime, reverse=True)
            return jsonify({"backups": [{"name": p.name, "size": p.stat().st_size, "modified": datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat()} for p in items]})
        except Exception as exc:
            return jsonify({"error": "Could not list verified backups.", "detail": str(exc)}), 503

    @app.post("/api/admin/invoice-purge/restore")
    def invoice_purge_restore():
        if not ap_action_security.consume("restore_invoice_data"):
            return jsonify({"error": "Password authorization is required for restore."}), 403
        name = str((request.get_json(silent=True) or {}).get("filename", ""))
        if not name or Path(name).name != name or not name.startswith("einvoice-ap-") or not name.endswith(".zip"):
            return jsonify({"error": "Select a valid invoice backup ZIP."}), 400
        archive_path = BACKUP_ROOT / name
        if not archive_path.is_file(): return jsonify({"error": "Selected backup ZIP was not found."}), 404
        work = BACKUP_ROOT / ("restore-" + datetime.now().astimezone().strftime("%Y%m%d-%H%M%S"))
        try:
            _set_progress("Checking restore target", 0, 4, "Confirming approved database and empty invoice tables.")
            with get_connection() as conn:
                _assert_target_database(conn)
                counts = _table_counts(conn)
                if sum(x["rows"] for x in counts):
                    _set_progress("Restore blocked", 0, 0, "Invoice transaction tables are not empty.", running=False)
                    return jsonify({"error": "RESTORE BLOCKED: invoice transaction tables are not empty. Purge them only after a verified backup, then retry restore."}), 409
            work.mkdir(parents=True, exist_ok=False)
            _set_progress("Verifying selected backup", 1, 4, "Checking backup ZIP integrity and required contents.")
            with zipfile.ZipFile(archive_path, "r") as z:
                if z.testzip() is not None: raise RuntimeError("Selected ZIP failed integrity verification.")
                names = z.namelist()
                required = {"postgresql-invoice-database.dump", "postgresql-invoice-database.sql"}
                if not required.issubset(set(names)): raise RuntimeError("ZIP is missing the database dump or readable SQL file.")
                for member in names:
                    target = (work / member).resolve()
                    target.relative_to(work.resolve())
                z.extractall(work)
            dump_path = work / "postgresql-invoice-database.dump"
            pg_restore = shutil.which("pg_restore")
            if not pg_restore:
                exe = shutil.which("pg_dump") or os.getenv("PG_DUMP_PATH")
                if exe: pg_restore = str(Path(exe).with_name("pg_restore.exe"))
            if not pg_restore or not Path(pg_restore).is_file(): raise RuntimeError("pg_restore was not found.")
            info = conninfo_to_dict(settings.DATABASE_URL)
            if info.get("dbname") != TARGET_DATABASE: raise RuntimeError("Safety stop: DATABASE_URL does not target the approved AP database.")
            safe = {k:v for k,v in info.items() if k != "password"}
            env = os.environ.copy()
            if info.get("password"): env["PGPASSWORD"] = str(info["password"])
            args = [pg_restore, "--data-only", "--disable-triggers", "--single-transaction", "--no-owner", "--dbname", make_conninfo(**safe)]
            for table in PURGE_TABLES: args += ["--table", f"public.{table.lower()}"]
            args.append(str(dump_path))
            _set_progress("Restoring AP database records", 2, 4, "Restoring allowlisted AP invoice lifecycle tables.")
            result = subprocess.run(args, capture_output=True, text=True, env=env, timeout=900)
            if result.returncode: raise RuntimeError("Selective AP data restore failed: " + result.stderr.strip()[-1500:])
            files_restored = 0
            file_root = work / "invoice-files"
            restore_sources = [x for x in file_root.rglob("*") if x.is_file()] if file_root.exists() else []
            _set_progress("Restoring invoice files", 3, len(restore_sources), "Restoring invoice files that do not already exist.")
            if file_root.exists():
                allowed_roots = {p.resolve() for p in INVOICE_DIRS}
                for source_index, source in enumerate(restore_sources, start=1):
                    if not source.is_file():
                        _set_progress("Restoring invoice files", source_index, len(restore_sources),
                                      f"Checked {source_index} of {len(restore_sources)} archived files.")
                        continue
                    rel = source.relative_to(file_root).as_posix()
                    matched = False
                    for root in INVOICE_DIRS:
                        root = root.resolve()
                        try: label = root.relative_to(PROJECT_ROOT).as_posix()
                        except ValueError: label = (Path("external-data") / root.name).as_posix()
                        prefix = label + "/"
                        if rel.startswith(prefix):
                            relative_file = Path(rel[len(prefix):])
                            if relative_file.suffix.lower() not in INVOICE_EXTENSIONS: break
                            dest = (root / relative_file).resolve()
                            dest.relative_to(root)
                            dest.parent.mkdir(parents=True, exist_ok=True)
                            if not dest.exists(): shutil.copy2(source, dest); files_restored += 1
                            _set_progress("Restoring invoice files", source_index, len(restore_sources),
                                          f"Checked {source_index} of {len(restore_sources)} archived files; restored {files_restored} new files.")
                            matched = True
                            break
                    if not matched:
                        _set_progress("Restoring invoice files", source_index, len(restore_sources),
                                      f"Checked {source_index} of {len(restore_sources)} archived files; restored {files_restored} new files.")
                        continue
            with get_connection() as conn:
                after = _table_counts(conn)
            _set_progress("Restore completed", 4, 4, f"Restored {files_restored} invoice files.", running=False)
            return jsonify({"success": True, "source": name, "restored_rows": sum(x["rows"] for x in after), "files_restored": files_restored, "message": "Selective invoice AP lifecycle restore completed. Masters, users, settings, schema and unrelated audit records were not restored."})
        except Exception as exc:
            _set_progress("Restore failed", 0, 0, str(exc), running=False)
            return jsonify({"error": "RESTORE FAILED.", "detail": str(exc)}), 500
        finally:
            shutil.rmtree(work, ignore_errors=True)

    @app.post("/api/admin/invoice-purge/execute")
    def invoice_purge_execute():
        if not ap_action_security.consume("purge_invoice_data"):
            return jsonify({"error": "Password authorization is required for purge."}), 403
        payload = request.get_json(silent=True) or {}
        if payload.get("confirmation") != "PURGE":
            return jsonify({"error": "Type PURGE exactly to confirm."}), 400
        raw_mode = payload.get("mode")
        if raw_mode not in ("all", "invoice"):
            return jsonify({"error": "Explicitly select Purge All or Purge by Invoice. No default purge scope is allowed."}), 400
        purge_mode = str(raw_mode).lower()
        selected_targets = None
        if purge_mode == "invoice":
            reference = str(payload.get("invoice_number") or "").strip()
            tx_date = str(payload.get("transaction_date") or "").strip()
            if not reference or not tx_date:
                return jsonify({"error": "Invoice Reference Number and Transaction Date are both required."}), 400
            try:
                with get_connection() as preview_conn:
                    _assert_target_database(preview_conn)
                    selected_targets = _find_invoice_purge_targets(preview_conn, reference, tx_date)
                match_count = selected_targets.get("target_count", len(selected_targets.get("invoices", [])))
                if match_count == 0:
                    return jsonify({"error": "No invoice or intake-queue record matches that exact reference number and transaction date. Nothing was purged."}), 404
                if match_count != 1:
                    return jsonify({"error": "More than one invoice or intake record matches that reference number and transaction date. Nothing was purged; refine the selection."}), 409
                if selected_targets.get("is_protected"):
                    return jsonify({"error": "This invoice is POSTED or journal-linked. It and its documents must be retained; nothing was purged."}), 409
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
        # Password authorization is required; backup is optional and is not a purge gate.
        _set_progress("Preparing purge", 0, 3, "Checking authorization and AP target database.")
        try:
            with get_connection() as conn:
                _assert_target_database(conn)
                locked_targets = None
                if purge_mode == "all":
                    locked_targets = _all_unprotected_invoice_targets(conn)
                if purge_mode == "invoice":
                    locked_targets = _find_invoice_purge_targets(conn, reference, tx_date)
                    if locked_targets.get("target_count", len(locked_targets.get("invoices", []))) != 1:
                        raise RuntimeError("The selected reference/date no longer identifies exactly one invoice or intake record. Nothing was purged.")
                    if locked_targets.get("is_protected"):
                        raise RuntimeError("The selected invoice is POSTED or journal-linked. Nothing was purged.")
                    if locked_targets.get("invoice_ids") != selected_targets.get("invoice_ids") or locked_targets.get("intake_ids") != selected_targets.get("intake_ids"):
                        raise RuntimeError("The matching invoice/intake record changed after preview. Refresh and try again.")
                _set_progress("Deleting AP invoice database records", 0, len(PURGE_TABLES),
                              "Using the common purge routine for the selected record scope.")
                database_rows_cleared = _purge_database_scope(conn, locked_targets)
                _set_progress("AP invoice database records deleted", len(PURGE_TABLES), len(PURGE_TABLES),
                              f"Deleted {database_rows_cleared} AP lifecycle rows.")
            deleted_files = 0
            file_errors = []
            # Purge All retains its existing complete folder scope. Per-invoice mode
            # only deletes exact linked files resolved from the selected invoice/upload IDs.
            purge_files = locked_targets["files"] if locked_targets else []
            _set_progress("Deleting designated invoice files", 0, len(purge_files),
                          f"Deleting {len(purge_files)} eligible invoice files.")
            for file_index, (root, path) in enumerate(purge_files, start=1):
                root = root.resolve()
                try:
                    if path.is_file() and not path.is_symlink():
                        path.resolve(strict=True).relative_to(root)
                        path.unlink()
                        deleted_files += 1
                except ValueError:
                    continue
                except OSError as exc:
                    file_errors.append({"file": str(path), "error": str(exc)})
                _set_progress("Deleting designated invoice files", file_index, len(purge_files),
                              f"Deleted {deleted_files} of {len(purge_files)} eligible invoice files.")
            register_rows_cleared = 0
            register_sync = {"pending_rows_synced": 0, "approved_rows_synced": 0}
            register_refresh_ok = False
            register_error = None
            try:
                from backend.ap_excel_register import remove_invoice, sync_from_database, refresh_views
                if purge_mode == "invoice":
                    for row in locked_targets["invoices"]:
                        register_rows_cleared += remove_invoice(invoice_id=str(row["invoice_id"]))
                _set_progress("Reindexing / synchronizing Invoice Register", 0, 2,
                              "Reconciling the register with PostgreSQL after purge.")
                register_sync = sync_from_database()
                _set_progress("Refreshing Invoice Register views", 1, 2,
                              "Refreshing Invoice Register views after purge.")
                refresh_views()
                register_refresh_ok = True
            except Exception as register_exc:
                register_error = f"{type(register_exc).__name__}: {register_exc}"
            with get_connection() as conn:
                final_tables = _table_counts(conn)
            _set_progress("Purge completed", 3, 3,
                          f"Database rows cleared: {database_rows_cleared}; files deleted: {deleted_files}; register refresh: {'completed' if register_refresh_ok else 'needs attention'}.",
                          running=False)
            success = not file_errors and register_error is None and register_refresh_ok
            return jsonify({"success": success, "deleted_files": deleted_files,
                            "files_not_deleted": file_errors,
                            "database_rows_cleared": database_rows_cleared,
                            "database_rows_remaining": sum(x["rows"] for x in final_tables),
                            "protected_invoices_retained": (locked_targets or {}).get("protected_invoice_count", 0),
                            "register_rows_cleared": register_rows_cleared,
                            "register_sync": register_sync,
                            "register_refresh_completed": register_refresh_ok,
                            "register_error": register_error,
                            "message": "Purge completed; Invoice Register reindexed and views refreshed." if success else "Purge completed with file or register maintenance warnings."})
        except Exception as exc:
            _set_progress("Purge failed", 0, 0, str(exc), running=False)
            return jsonify({"error": "Purge failed. Database changes were rolled back if the database transaction had not committed.", "detail": str(exc)}), 500
