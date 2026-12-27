from __future__ import annotations
import json
import logging
from typing import Any
from decimal import Decimal, InvalidOperation
import re
from backend.ap_db import get_connection
from backend.ap_artifacts import delete_extraction_artifacts


_DELETE_LOG = logging.getLogger(__name__)
from backend.ap_file_delete_utils import stage_file_for_delete, permanently_delete_file, restore_staged_file

def _delete_sql(conn, stage: str, query, params=None):
    """Execute one deletion query with explicit stage diagnostics.

    Parameter values are deliberately not logged; only SQL and PostgreSQL
    diagnostics are recorded so invoice data and credentials are not exposed.
    """
    try:
        return conn.execute(query) if params is None else conn.execute(query, params)
    except Exception as exc:
        try:
            rendered = query.as_string(conn)
        except Exception:
            rendered = str(query)
        sqlstate = getattr(exc, "sqlstate", None) or "unknown"
        primary = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
        _DELETE_LOG.exception("Invoice delete SQL failed at stage=%s sqlstate=%s query=%s", stage, sqlstate, rendered)
        raise RuntimeError(
            f"Delete failed at database stage '{stage}' (SQLSTATE {sqlstate}): {primary}. "
            f"The invoice and linked files were not reported as successfully deleted."
        ) from exc


def enqueue_upload(*, filename: str, mime_type: str, size_bytes: int,
                   sha256: str, storage_path: str, batch_id: str | None = None,
                   batch_uploaded_at=None, allow_reversed_duplicate: bool = False) -> dict[str, Any]:
    """Register an upload. Reversed invoices receive a new intake row; original
    intake and invoice history are retained. OCR/worker behavior is unchanged.
    """
    with get_connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (sha256,))
        queued = conn.execute(
            """SELECT intake_id, processing_status, uploaded_at, batch_id, batch_uploaded_at
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE file_sha256 = %s
                 AND upper(coalesce(processing_status,'')) IN ('PENDING_AGENT','PROCESSING','TEXT_READY','CSV_PROCESSING','PENDING_REVIEW')
               ORDER BY uploaded_at DESC
               LIMIT 1 FOR UPDATE""",
            (sha256,),
        ).fetchone()
        if queued:
            return {"intake_id": str(queued["intake_id"]),
                    "processing_status": queued["processing_status"],
                    "uploaded_at": queued["uploaded_at"], "batch_id": queued.get("batch_id"),
                    "batch_uploaded_at": queued.get("batch_uploaded_at"),
                    "is_duplicate_upload": True, "was_requeued": False}

        existing_invoices = conn.execute(
            """SELECT invoice_id, processing_status, approval_status, pending, uploaded_at
               FROM public.AP_INVOICE_SUMMARY
               WHERE file_sha256=%s AND COALESCE(deleted_flag,'N')<>'X'
               ORDER BY uploaded_at DESC NULLS LAST""",
            (sha256,),
        ).fetchall()
        if existing_invoices:
            from backend.ap_upload import is_invoice_reversed_posted
            all_matches_reversed = bool(allow_reversed_duplicate) and all(
                is_invoice_reversed_posted(conn, row["invoice_id"])
                for row in existing_invoices
            )
            if not all_matches_reversed:
                existing_invoice = existing_invoices[0]
                return {"intake_id": str(existing_invoice["invoice_id"]),
                        "processing_status": existing_invoice.get("processing_status"),
                        "uploaded_at": existing_invoice.get("uploaded_at"),
                        "is_duplicate_upload": True, "was_requeued": False}

        # A CLEARED queue row is historical evidence. Do not update/recycle it;
        # insert a new intake row for this upload attempt.

        row = conn.execute(
            """INSERT INTO public.AP_UPLOAD_INTAKE_QUEUE
               (original_filename, mime_type, file_size_bytes, file_sha256,
                local_storage_path, batch_id, batch_uploaded_at, processing_status)
               VALUES (%s,%s,%s,%s,%s,%s,COALESCE(%s,NOW()),'PENDING_AGENT')
               RETURNING intake_id, processing_status, uploaded_at, batch_id, batch_uploaded_at""",
            (filename, mime_type, size_bytes, sha256, storage_path, batch_id, batch_uploaded_at),
        ).fetchone()
        return {"intake_id": str(row["intake_id"]),
                "processing_status": row["processing_status"],
                "uploaded_at": row["uploaded_at"], "batch_id": row["batch_id"],
                "batch_uploaded_at": row["batch_uploaded_at"],
                "is_duplicate_upload": False, "was_requeued": False}



def _amount_as_decimal(value: Any) -> Decimal | None:
    """Parse an extracted monetary value without changing the stored OCR result."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    text = str(value).strip()
    if not text:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").replace(",", "").replace(" ", "")
    # Remove currency labels/symbols while retaining digits, decimal point and sign.
    text = re.sub(r"[^0-9.+-]", "", text)
    if not text or text in {".", "+", "-", "+.", "-."}:
        return None
    try:
        amount = Decimal(text)
        return -abs(amount) if negative else amount
    except InvalidOperation:
        return None


def _reconcile_pending_vat(fields: Any) -> dict[str, Any]:
    """Preserve PDF/TXT-extracted VAT and use net/gross arithmetic for validation only.

    The extracted VAT is the source value displayed to the user. A reconciliation
    difference is flagged for review; it never replaces the extracted VAT.
    """
    if not isinstance(fields, dict):
        return {}

    display_fields = dict(fields)

    def first_amount(*keys: str) -> Decimal | None:
        for key in keys:
            parsed = _amount_as_decimal(display_fields.get(key))
            if parsed is not None:
                return parsed
        return None

    document_type = str(
        display_fields.get("document_type_candidate")
        or display_fields.get("document_type")
        or ""
    ).strip().upper()

    # Prefer the explicit VAT candidate produced by PDF/TXT extraction.
    # Keep the extracted value and its original representation unchanged.
    extracted_vat_value = display_fields.get("vat_amount_candidate")
    if extracted_vat_value in (None, ""):
        extracted_vat_value = display_fields.get("vat_amount")
    if extracted_vat_value in (None, ""):
        extracted_vat_value = display_fields.get("input_vat_candidate")
    if extracted_vat_value in (None, ""):
        extracted_vat_value = display_fields.get("input_vat")

    if extracted_vat_value not in (None, ""):
        display_fields["display_vat_amount"] = extracted_vat_value
    else:
        display_fields.pop("display_vat_amount", None)

    # Credit notes/returns use their own return VAT fields.
    if document_type == "TAX_CREDIT_NOTE":
        return display_fields

    net = first_amount(
        "net_amount_candidate", "subtotal_candidate", "subtotal", "net_amount"
    )
    gross = first_amount(
        "total_amount_candidate", "total_amount",
        "gross_amount_candidate", "gross_amount"
    )
    extracted_vat = _amount_as_decimal(extracted_vat_value)

    if net is not None and gross is not None and gross >= net and extracted_vat is not None:
        expected_vat = (gross - net).quantize(Decimal("0.01"))
        difference = (expected_vat - extracted_vat).quantize(Decimal("0.01"))
        if abs(difference) > Decimal("0.01"):
            display_fields["vat_reconciliation_status"] = "REVIEW_REQUIRED"
            display_fields["vat_reconciliation_difference"] = float(difference)
        else:
            display_fields["vat_reconciliation_status"] = "RECONCILED"
            display_fields["vat_reconciliation_difference"] = 0.0
    elif extracted_vat is None:
        display_fields["vat_reconciliation_status"] = "VAT_NOT_EXTRACTED_REVIEW_REQUIRED"

    return display_fields

def list_upload_intake(limit: int = 50) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, original_filename, mime_type, file_size_bytes,
                      processing_status, uploaded_at, batch_id, batch_uploaded_at, updated_at, extraction_method,
                      extraction_confidence, failure_reason, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE processing_status <> 'CLEARED'
               ORDER BY uploaded_at DESC LIMIT %s""",
            (max(1, min(limit, 200)),),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["intake_id"] = str(item["intake_id"])
            item["batch_id"] = str(item["batch_id"]) if item.get("batch_id") else None
            # Do not return extracted invoice text in the dashboard queue response.
            result = item.pop("extraction_result", None)
            extracted_fields = (result or {}).get("fields", {}) if isinstance(result, dict) else {}
            item["extracted_fields"] = _reconcile_pending_vat(extracted_fields)
            item["extracted_items"] = (result or {}).get("items", []) if isinstance(result, dict) else []
            items.append(item)
        return items


def get_upload_file_path(intake_id: str) -> tuple[str, str]:
    """Return the preserved source path and MIME type for one intake record."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT local_storage_path, mime_type FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id = %s",
            (intake_id,),
        ).fetchone()
        if not row:
            raise ValueError("Upload record was not found.")
        return str(row["local_storage_path"]), str(row["mime_type"])



def clear_intake(intake_id: str, reason: str = "Permanently removed before AP registration") -> dict[str, Any]:
    """Delete one selected unregistered upload and exclusively linked records/files.

    The intake UUID is the only selector. Every UUID/JSON/text SQL parameter is
    explicitly typed to avoid PostgreSQL's "could not determine data type of
    parameter $1" error on legacy rows with nullable metadata.
    """
    from pathlib import Path
    from uuid import UUID
    from psycopg import sql
    from backend.ap_config import settings
    from backend.ap_artifacts import artifact_paths

    intake_uuid = UUID(str(intake_id))
    intake_key = str(intake_uuid)
    staged: list[tuple[Path, Path]] = []
    original_name = None
    db_committed = False
    batch_metadata_repaired = 0  # Deletion must not update unrelated queue rows.

    try:
        with get_connection() as conn:
            current = _delete_sql(
                conn, "load_selected_upload",
                """SELECT intake_id, original_filename, processing_status,
                          file_sha256, local_storage_path, batch_id,
                          batch_uploaded_at, uploaded_at, extraction_method,
                          extraction_result
                   FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE intake_id=%s::uuid FOR UPDATE""",
                (intake_uuid,),
            ).fetchone()

            if not current:
                # Complete cleanup after an earlier database commit whose file or
                # Excel cleanup was interrupted. All matches are UUID-specific.
                paths = artifact_paths(intake_key)
                cleanup_errors = []
                cleanup_warnings = []
                directly_linked = [paths["header_csv"], paths["items_csv"], paths["text"]]
                for path in directly_linked:
                    try:
                        permanently_delete_file(path)
                    except OSError:
                        # The database record is already gone. Queue this exact,
                        # UUID-derived artifact for background cleanup instead of
                        # reporting the completed Delete action as a failure.
                        schedule_deferred_delete(path)
                        cleanup_warnings.append(
                            f"{path.name} is temporarily locked; automatic cleanup is retrying."
                        )

                quarantine_roots = [
                    settings.UPLOAD_DIR.resolve(),
                    (settings.DATA_DIR / "Extracted-Text").resolve(),
                    (settings.DATA_DIR / "Extracted-CSV").resolve(),
                    (settings.DATA_DIR / "Extracted-XLSX").resolve(),
                ]
                tombstone_suffix = f".deletepending-{intake_key}"
                for root in quarantine_roots:
                    if not root.exists():
                        continue
                    for candidate in root.rglob(f"*{tombstone_suffix}"):
                        if not candidate.is_file():
                            continue
                        try:
                            permanently_delete_file(candidate)
                        except OSError:
                            schedule_deferred_delete(candidate)
                            cleanup_warnings.append(
                                f"{candidate.name} is temporarily locked; automatic cleanup is retrying."
                            )

                try:
                    from backend.ap_excel_register import remove_invoice, refresh_views
                    remove_invoice(intake_id=intake_key)
                    refresh_views()
                except Exception as exc:
                    cleanup_errors.append(f"Excel register: {exc}")

                if cleanup_errors:
                    raise RuntimeError(
                        "The upload record was already deleted, but linked cleanup remains incomplete: "
                        + "; ".join(cleanup_errors)
                    )
                return {
                    "intake_id": intake_key,
                    "processing_status": "DELETED",
                    "already_deleted": True,
                    "original_file_deleted": "checked by intake-specific quarantine cleanup",
                    "txt_deleted": True,
                    "csv_deleted": not any("csv" in warning.lower() or "_header" in warning.lower() for warning in cleanup_warnings),
                    "cleanup_warnings": cleanup_warnings,
                    "excel_register_synchronized": True,
                    "audit_history_deleted": False,
                    "audit_history_preserved": True,
                    "batch_metadata_repaired": 0,
                    "message": (
                        "The upload record was already deleted. Remaining linked files were cleaned "
                        "or queued for automatic retry; audit history was preserved."
                    ),
                }

            file_hash = current.get("file_sha256")
            saved = None
            if file_hash:
                saved = _delete_sql(
                    conn, "protect_registered_invoice_by_file_hash",
                    """SELECT invoice_id FROM public.AP_INVOICE_SUMMARY
                       WHERE file_sha256=%s::text AND COALESCE(deleted_flag,'N')<>'X' LIMIT 1""",
                    (str(file_hash),),
                ).fetchone()

            if not (str(current["processing_status"]) == "COMPLETED" or saved):
                if file_hash:
                    from backend.ap_invoice_delete import purge_reversed_invoice_rows
                    reversed_invoice_ids = purge_reversed_invoice_rows(conn, str(file_hash))
                else:
                    reversed_invoice_ids = []
            else:
                reversed_invoice_ids = []

            if str(current["processing_status"]) == "COMPLETED" or saved:
                raise ValueError(
                    "This invoice has already been registered. It remains in Invoices and cannot be removed here."
                )

            original_name = current["original_filename"]
            original_path = Path(current["local_storage_path"]).resolve()
            upload_root = settings.UPLOAD_DIR.resolve()
            if upload_root not in original_path.parents:
                raise ValueError("Deletion stopped: original file is outside the configured Uploaded-Doc folder.")

            artifact_map = artifact_paths(intake_key)
            files_to_remove = [
                ("original", original_path),
                ("invoice_header_csv", artifact_map["header_csv"].resolve()),
                ("invoice_items_csv", artifact_map["items_csv"].resolve()),
                ("extracted_txt", artifact_map["text"].resolve()),
            ]
            extracted_xlsx_root = (settings.DATA_DIR / "Extracted-XLSX").resolve()
            if extracted_xlsx_root.exists():
                for candidate in extracted_xlsx_root.glob(f"{intake_key}*.xlsx"):
                    if candidate.is_file() and (candidate.stem == intake_key or candidate.stem.startswith(intake_key + "_")):
                        files_to_remove.append(("extracted_xlsx", candidate.resolve()))

            allowed_roots = [
                settings.UPLOAD_DIR.resolve(),
                (settings.DATA_DIR / "Extracted-CSV").resolve(),
                (settings.DATA_DIR / "Extracted-Text").resolve(),
                (settings.DATA_DIR / "Extracted-XLSX").resolve(),
            ]
            for label, path in files_to_remove:
                if not any(path == allowed or allowed in path.parents for allowed in allowed_roots):
                    raise ValueError(f"Deletion stopped: {label} path is outside its approved data folder.")

            # Quarantine files first. If PostgreSQL fails, restore their original names.
            for label, path in files_to_remove:
                if path.exists():
                    quarantine = path.with_name(path.name + f".deletepending-{intake_key}")
                    stage_file_for_delete(path, quarantine)
                    staged.append((path, quarantine))

            classification_snapshot = json.dumps({
                "deleted_intake_snapshot": {
                    "intake_id": intake_key,
                    "original_filename": current["original_filename"],
                    "file_sha256": current.get("file_sha256"),
                    "local_storage_path": current.get("local_storage_path"),
                    "reason": reason,
                }
            }, ensure_ascii=False)
            _delete_sql(
                conn, "preserve_classification_audit",
                """UPDATE public.AP_CLASSIFICATION_AUDIT
                   SET intake_snapshot=COALESCE(intake_snapshot,'{}'::jsonb) || %s::jsonb,
                       intake_id=NULL WHERE intake_id=%s::uuid""",
                (classification_snapshot, intake_uuid),
            )

            upload_audit_snapshot = json.dumps({
                "deleted_intake_snapshot": {
                    "intake_id": intake_key,
                    "original_filename": current["original_filename"],
                    "file_sha256": current.get("file_sha256"),
                    "local_storage_path": current.get("local_storage_path"),
                    "processing_status": current["processing_status"],
                    "reason": reason,
                }
            }, ensure_ascii=False)
            _delete_sql(
                conn, "preserve_upload_audit",
                """UPDATE public.AP_UPLOAD_INTAKE_AUDIT_LOG
                   SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                       || jsonb_build_object('detached_at',NOW()),
                       intake_id=NULL
                   WHERE intake_id=%s::uuid""",
                (upload_audit_snapshot, intake_uuid),
            )
            system_audit_payload = json.dumps({
                "intake_id": intake_key,
                "original_filename": current["original_filename"],
                "reason": reason,
                "reversed_invoice_ids": reversed_invoice_ids,
                "audit_history_preserved": True,
            }, ensure_ascii=False)
            _delete_sql(
                conn, "write_deletion_system_audit",
                """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
                   VALUES('PENDING_UPLOAD_DELETED','SUCCESS','LOCAL_USER',%s::jsonb)""",
                (system_audit_payload,),
            )

            fk_rows = _delete_sql(
                conn, "discover_intake_foreign_keys",
                """SELECT fk.conname AS constraint_name,
                          child_ns.nspname AS child_schema,
                          child.relname AS child_table,
                          child_col.attname AS child_column,
                          parent_col.attname AS parent_column,
                          child_col.attnotnull AS child_not_null,
                          fk.confdeltype AS delete_action,
                          cardinality(fk.conkey) AS key_count
                   FROM pg_constraint fk
                   JOIN pg_class child ON child.oid=fk.conrelid
                   JOIN pg_namespace child_ns ON child_ns.oid=child.relnamespace
                   JOIN pg_class parent ON parent.oid=fk.confrelid
                   JOIN pg_namespace parent_ns ON parent_ns.oid=parent.relnamespace
                   JOIN LATERAL unnest(fk.conkey) WITH ORDINALITY AS ck(attnum, ord) ON TRUE
                   JOIN LATERAL unnest(fk.confkey) WITH ORDINALITY AS pk(attnum, ord) ON pk.ord=ck.ord
                   JOIN pg_attribute child_col ON child_col.attrelid=child.oid AND child_col.attnum=ck.attnum
                   JOIN pg_attribute parent_col ON parent_col.attrelid=parent.oid AND parent_col.attnum=pk.attnum
                   WHERE fk.contype='f'
                     AND parent_ns.nspname='public'
                     AND parent.relname='ap_upload_intake_queue'
                     AND NOT (child_ns.nspname='public' AND child.relname IN ('ap_upload_intake_audit_log','ap_classification_audit'))
                   ORDER BY child_ns.nspname, child.relname""",
            ).fetchall()

            for fk in fk_rows:
                if int(fk["key_count"]) != 1 or fk["parent_column"] != "intake_id":
                    raise RuntimeError(
                        f"Cannot safely remove upload: unsupported foreign key on "
                        f"{fk['child_schema']}.{fk['child_table']}."
                    )
                # Expense classification audit is a retained audit trail.
                # Prefer the FK's native ON DELETE SET NULL action: PostgreSQL
                # performs that RI action without requiring this runtime role to
                # have direct UPDATE permission on the audit table.
                if fk["child_schema"] == "public" and fk["child_table"] == "ap_expense_classification_audit":
                    if fk["child_column"] != "intake_id" or bool(fk.get("child_not_null")):
                        raise RuntimeError(
                            "Cannot preserve expense-classification audit: its intake reference is not nullable. "
                            "No upload rows or files were deleted."
                        )
                    if fk.get("delete_action") != "n":  # PostgreSQL: ON DELETE SET NULL
                        # Never issue a direct UPDATE against retained audit data.
                        # If the FK differs, report the exact DB and constraint.
                        identity = conn.execute(
                            "SELECT current_database() AS db, current_user AS db_user, "
                            "inet_server_addr()::text AS server_addr, inet_server_port() AS server_port"
                        ).fetchone()
                        raise RuntimeError(
                            "Expense-classification audit FK is not ON DELETE SET NULL. "
                            f"Constraint={fk.get('constraint_name')}; "
                            f"delete_action={fk.get('delete_action')}; "
                            f"database={identity.get('db')}; "
                            f"server={identity.get('server_addr')}:{identity.get('server_port')}. "
                            "Apply the SET NULL migration to this exact database, then restart the AP backend. "
                            "No upload rows or files were deleted."
                        )
                    # PostgreSQL preserves the audit row and nulls intake_id itself.
                    continue

                # A foreign key to AP_UPLOAD_INTAKE_QUEUE.intake_id must share its UUID type.
                dynamic_delete = sql.SQL("DELETE FROM {} WHERE {} = %s::uuid").format(
                    sql.Identifier(fk["child_schema"], fk["child_table"]),
                    sql.Identifier(fk["child_column"]),
                )
                _delete_sql(
                    conn, f"delete_linked_table_{fk['child_schema']}.{fk['child_table']}",
                    dynamic_delete, (intake_uuid,),
                )

            deleted = _delete_sql(
                conn, "delete_intake_queue_row",
                """DELETE FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE intake_id=%s::uuid RETURNING intake_id""",
                (intake_uuid,),
            ).fetchone()
            if not deleted:
                raise RuntimeError("PostgreSQL did not confirm deletion of the upload record.")

        db_committed = True
        cleanup_errors = []
        for _, quarantine in staged:
            try:
                permanently_delete_file(quarantine)
            except OSError as exc:
                cleanup_errors.append(f"{quarantine.name}: {exc}")

        if cleanup_errors:
            raise RuntimeError(
                "PostgreSQL deleted the upload, but Windows could not permanently erase: "
                + "; ".join(cleanup_errors)
            )

        try:
            from backend.ap_excel_register import remove_invoice, refresh_views
            remove_invoice(intake_id=intake_key)
            refresh_views()
        except Exception as exc:
            raise RuntimeError(
                "PostgreSQL and source files were deleted, but the Excel register could not be synchronized: "
                + str(exc)
            ) from exc

        return {
            "intake_id": intake_key,
            "original_filename": original_name,
            "processing_status": "DELETED",
            "already_deleted": False,
            "original_file_deleted": True,
            "txt_deleted": True,
            "csv_deleted": True,
            "excel_register_synchronized": True,
            "audit_history_deleted": False,
            "audit_history_preserved": True,
            "batch_metadata_repaired": 0,
            "reversed_invoice_ids_removed": reversed_invoice_ids,
            "message": "Selected original document, TXT, CSV files, PostgreSQL records and Excel register rows deleted; audit history retained.",
        }

    except Exception:
        if not db_committed:
            for original, quarantine in reversed(staged):
                try:
                    if quarantine.exists() and not original.exists():
                        restore_staged_file(original, quarantine)
                except OSError:
                    _DELETE_LOG.exception("Delete rollback could not restore file %s", original)
        raise
