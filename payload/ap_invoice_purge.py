from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import os
import shutil
import subprocess
import zipfile

from flask import jsonify, request, session
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from backend import ap_config
settings = ap_config.settings
# PROJECT_ROOT is a module-level constant in ap_config, not a Settings attribute.
# The fallback keeps startup safe if an older config module omits that constant.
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


def _table_counts(conn):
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


def register_invoice_purge_routes(app):
    @app.get("/api/admin/invoice-purge/preview")
    def invoice_purge_preview():
        if not _admin_required():
            return jsonify({"error": "Administrator sign-in is required."}), 403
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

    @app.post("/api/admin/invoice-purge/backup")
    def invoice_purge_backup():
        if not _admin_required():
            return jsonify({"error": "Administrator sign-in is required."}), 403
        if not ap_action_security.consume("backup_invoice_data"):
            return jsonify({"error": "Password authorization is required for backup."}), 403
        stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
        backup_dir = BACKUP_ROOT / stamp
        try:
            backup_dir.mkdir(parents=True, exist_ok=False)
            dump_path = _pg_dump(backup_dir)
            files_path = backup_dir / "invoice-files.zip"
            file_count = 0
            with zipfile.ZipFile(files_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for root, path in _invoice_files():
                    try:
                        scope_name = root.relative_to(PROJECT_ROOT)
                    except ValueError:
                        scope_name = Path("external-data") / root.name
                    archive.write(path, Path("invoice-files") / scope_name / path.relative_to(root))
                    file_count += 1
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
            marker = {"path": str(backup_dir), "created": datetime.now(timezone.utc).isoformat(),
                      "dump": str(dump_path), "files_archive": str(files_path)}
            session["vryx_invoice_purge_backup"] = marker
            return jsonify({"success": True, "backup_dir": str(backup_dir), "database_backup": dump_path.name,
                            "file_backup": files_path.name, "files_backed_up": file_count,
                            "verified": True, "message": "Database and invoice-file backups created and verified."})
        except Exception as exc:
            session.pop("vryx_invoice_purge_backup", None)
            # Keep any partial backup for diagnosis; never delete it automatically.
            return jsonify({"error": "Backup failed. PURGE IS BLOCKED.", "detail": str(exc)}), 503

    @app.post("/api/admin/invoice-purge/execute")
    def invoice_purge_execute():
        if not _admin_required():
            return jsonify({"error": "Administrator sign-in is required."}), 403
        if not ap_action_security.consume("purge_invoice_data"):
            return jsonify({"error": "Password authorization is required for purge."}), 403
        marker = session.get("vryx_invoice_purge_backup") or {}
        backup_dir = Path(marker.get("path", "")) if marker.get("path") else None
        if not backup_dir or not backup_dir.is_dir() or not (backup_dir / "postgresql-invoice-database.dump").is_file() or not (backup_dir / "invoice-files.zip").is_file():
            return jsonify({"error": "A verified backup is required immediately before purge. Run BACKUP first."}), 409
        if (request.get_json(silent=True) or {}).get("confirmation") != "PURGE":
            return jsonify({"error": "Type PURGE exactly to confirm."}), 400
        try:
            with get_connection() as conn:
                before = _table_counts(conn)
                # Delete in explicit child-first order; any FK failure rolls back the entire DB transaction.
                for table in PURGE_TABLES:
                    exists = conn.execute("SELECT to_regclass(%s) AS rel", (f"public.{table}",)).fetchone()["rel"]
                    if exists:
                        conn.execute(f'DELETE FROM public."{table.lower()}"')
                after = _table_counts(conn)
                remaining = sum(x["rows"] for x in after)
                if remaining:
                    raise RuntimeError(f"Database verification failed: {remaining} invoice transaction rows remain.")
            deleted_files = 0
            file_errors = []
            # Only the five designated invoice working directories are eligible.
            for root in INVOICE_DIRS:
                root = root.resolve()
                if not root.exists():
                    continue
                for path in list(root.rglob("*")):
                    if path.is_file() and path.suffix.lower() in INVOICE_EXTENSIONS and not path.is_symlink():
                        try:
                            path.resolve(strict=True).relative_to(root)
                            path.unlink()
                            deleted_files += 1
                        except ValueError:
                            continue
                        except OSError as exc:
                            file_errors.append({"file": str(path), "error": str(exc)})
            session.pop("vryx_invoice_purge_backup", None)
            return jsonify({"success": not file_errors, "deleted_files": deleted_files,
                            "files_not_deleted": file_errors,
                            "database_rows_cleared": sum(x["rows"] for x in before),
                            "backup_dir": str(backup_dir), "message": "Invoice database transaction data purged. File cleanup completed with warnings." if file_errors else "Invoice transaction data and designated invoice files purged. Backup retained."})
        except Exception as exc:
            return jsonify({"error": "Purge failed. Database changes were rolled back if the database transaction had not committed.", "detail": str(exc)}), 500
