from __future__ import annotations
import json
import logging
from pathlib import Path
from uuid import UUID
from psycopg import sql
from backend.ap_db import get_connection
from backend.ap_config import settings
from backend.ap_artifacts import artifact_paths

_DELETE_LOG = logging.getLogger(__name__)
from backend.ap_file_delete_utils import stage_file_for_delete, permanently_delete_file, restore_staged_file, schedule_deferred_delete

def _delete_sql(conn, stage: str, query, params=None):
    """Run deletion SQL with stage-specific PostgreSQL diagnostics.

    Parameter values are never logged. UUID and JSONB casts are authored in
    each statement so legacy nullable metadata cannot leave PostgreSQL unable
    to infer a placeholder type.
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
        _DELETE_LOG.exception(
            "Registered invoice delete SQL failed at stage=%s sqlstate=%s query=%s",
            stage, sqlstate, rendered,
        )
        raise RuntimeError(
            f"Delete failed at database stage '{stage}' (SQLSTATE {sqlstate}): {primary}."
        ) from exc


def delete_invoice_record(invoice_id: str) -> dict:
    """Permanently delete one registered invoice and its directly linked records/files.

    The invoice UUID is the sole selector. Supplier names/amounts are never used
    to choose records. Files are quarantined until the PostgreSQL transaction commits.
    """
    invoice_uuid = UUID(str(invoice_id))
    staged: list[tuple[Path, Path]] = []
    deferred_files: list[Path] = []
    committed = False
    intake_uuid = None
    approved_archive = None
    invoice_snapshot = None
    try:
        with get_connection() as conn:
            invoice = _delete_sql(
                conn, "load_registered_invoice",
                "SELECT invoice_id, file_sha256,supplier_name,invoice_number,invoice_date,total_amount,vat_amount,subtotal,original_filename,approval_status,is_posted FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s::uuid FOR UPDATE",
                (invoice_uuid,),
            ).fetchone()
            if not invoice:
                raise ValueError("Invoice not found or already deleted.")

            # Approved invoices may be removed only before any journal is posted.
            # Posted accounting records are immutable and protected from deletion.
            approval_status = str(invoice.get("approval_status") or "").strip().upper()
            posted_flag = bool(invoice.get("is_posted"))
            posted_journal = _delete_sql(
                conn, "check_posted_journal",
                """SELECT 1 AS posted FROM public.AP_JOURNAL_HEADERS
                   WHERE invoice_id=%s::uuid AND UPPER(COALESCE(journal_status,''))='POSTED'
                   LIMIT 1""",
                (invoice_uuid,),
            ).fetchone()
            if posted_flag or posted_journal:
                raise ValueError("This invoice has a posted journal and is protected from deletion.")
            audit = _delete_sql(
                conn, "resolve_approved_intake_link",
                "SELECT event_details->>'intake_id' AS intake_id FROM public.AP_INVOICE_AUDIT_LOG "
                "WHERE invoice_id=%s::uuid AND event_type='INVOICE_APPROVED_AND_SAVED' "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE", (invoice_uuid,),
            ).fetchone()
            if audit and audit.get('intake_id'):
                intake_uuid = UUID(str(audit['intake_id']))
            # Older approvals may lack intake_id in the approval audit payload.
            # Recover only by the exact immutable file hash and original filename;
            # never use supplier name or invoice number as a deletion selector.
            if intake_uuid is None and invoice.get('file_sha256'):
                intake_match = _delete_sql(
                    conn, "recover_exact_intake_link",
                    "SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE "
                    "WHERE file_sha256=%s::text AND original_filename=%s::text ORDER BY uploaded_at DESC LIMIT 2 FOR UPDATE",
                    (str(invoice.get('file_sha256')), str(invoice.get('original_filename') or '')),
                ).fetchall()
                if len(intake_match) == 1:
                    intake_uuid = UUID(str(intake_match[0]['intake_id']))
                elif len(intake_match) > 1:
                    raise RuntimeError('Deletion stopped: multiple intake records match this exact file. Manual review is required.')
            if intake_uuid is None:
                raise RuntimeError(
                    "Deletion stopped safely: the invoice's unique upload ID could not be resolved. "
                    "No invoice rows or files were deleted; recover the original intake link before retrying."
                )
            invoice_snapshot = {k:(str(v) if v is not None else None) for k,v in dict(invoice).items()}
            approved_detail = _delete_sql(
                conn, "resolve_approved_document_path",
                "SELECT event_details->>'approved_document_path' AS path FROM public.AP_INVOICE_AUDIT_LOG "
                "WHERE invoice_id=%s::uuid AND event_type='INVOICE_APPROVED_AND_SAVED' "
                "ORDER BY created_at DESC LIMIT 1", (invoice_uuid,)
            ).fetchone()
            if approved_detail and approved_detail.get('path'):
                approved_archive = Path(approved_detail['path']).resolve()
                approved_root = (settings.DATA_DIR/'Approved-Documents').resolve()
                if approved_root not in approved_archive.parents:
                    raise ValueError('Deletion stopped: approved archive path is outside Approved-Documents.')

            files = []
            if intake_uuid:
                intake = _delete_sql(
                    conn, "resolve_original_upload_path",
                    "SELECT local_storage_path FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s::uuid FOR UPDATE",
                    (intake_uuid,),
                ).fetchone()
                if intake and intake.get('local_storage_path'):
                    original = Path(intake['local_storage_path']).resolve()
                    upload_root = settings.UPLOAD_DIR.resolve()
                    if upload_root not in original.parents:
                        raise ValueError("Deletion stopped: invoice document is outside Uploaded-Doc.")
                    files.append(original)
                artifacts = artifact_paths(str(intake_uuid))
                files.extend(Path(artifacts[k]).resolve() for k in ('header_csv','items_csv','text'))
                extracted_xlsx_root = (settings.DATA_DIR/'Extracted-XLSX').resolve()
                if extracted_xlsx_root.exists():
                    for candidate in extracted_xlsx_root.glob(f'{intake_uuid}*.xlsx'):
                        if candidate.is_file() and (candidate.stem == str(intake_uuid) or candidate.stem.startswith(str(intake_uuid)+'_')):
                            files.append(candidate.resolve())
                if approved_archive:
                    files.append(approved_archive)
                allowed = [settings.UPLOAD_DIR.resolve(), (settings.DATA_DIR/'Extracted-CSV').resolve(),
                           (settings.DATA_DIR/'Extracted-Text').resolve(), (settings.DATA_DIR/'Extracted-XLSX').resolve(), (settings.DATA_DIR/'Approved-Documents').resolve()]
                for p in files:
                    if not any(p == r or r in p.parents for r in allowed):
                        raise ValueError(f"Deletion stopped: file outside approved folders: {p.name}")
            for p in files:
                if p.exists():
                    q=p.with_name(p.name+f'.deletepending-{invoice_uuid}')
                    if stage_file_for_delete(p, q):
                        staged.append((p,q))
                    else:
                        deferred_files.append(p)

            # Remove only direct single-column FK children of this invoice.
            fk_rows = _delete_sql(conn, "discover_registered_invoice_foreign_keys", """SELECT cn.nspname child_schema, c.relname child_table,
                    ca.attname child_column, pa.attname parent_column, ca.attnotnull child_not_null,
                    cardinality(f.conkey) key_count
                FROM pg_constraint f JOIN pg_class c ON c.oid=f.conrelid
                JOIN pg_namespace cn ON cn.oid=c.relnamespace JOIN pg_class p ON p.oid=f.confrelid
                JOIN pg_namespace pn ON pn.oid=p.relnamespace
                JOIN LATERAL unnest(f.conkey) WITH ORDINALITY ck(attnum,ord) ON TRUE
                JOIN LATERAL unnest(f.confkey) WITH ORDINALITY pk(attnum,ord) ON pk.ord=ck.ord
                JOIN pg_attribute ca ON ca.attrelid=c.oid AND ca.attnum=ck.attnum
                JOIN pg_attribute pa ON pa.attrelid=p.oid AND pa.attnum=pk.attnum
                WHERE f.contype='f' AND pn.nspname='public' AND p.relname='ap_invoice_summary'
                  AND NOT (cn.nspname='public' AND c.relname IN (
                      'ap_invoice_audit_log','ap_reversal_cases','ap_invoice_summary',
                      'ap_expense_classification_audit'
                  ))
                ORDER BY cn.nspname,c.relname""").fetchall()
            # Keep other invoices that reference this one as a duplicate; detach their pointer rather than deleting them.
            _delete_sql(conn, "detach_duplicate_invoice_links",
                        "UPDATE public.AP_INVOICE_SUMMARY SET duplicate_of_invoice_id=NULL WHERE duplicate_of_invoice_id=%s::uuid", (invoice_uuid,))
            # Delete known item-level dependent records before deleting invoice line items.
            _delete_sql(conn, "delete_product_research_rows",
                        "DELETE FROM public.AP_PRODUCT_RESEARCH_LOG WHERE invoice_item_id IN (SELECT invoice_item_id FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s::uuid)", (invoice_uuid,))
            _delete_sql(conn, "delete_unidentified_item_reviews",
                        "DELETE FROM public.AP_UNIDENTIFIED_ITEMS_REVIEW WHERE invoice_item_id IN (SELECT invoice_item_id FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s::uuid)", (invoice_uuid,))
            # Preserve the invoice audit history as a detached snapshot before deleting the invoice.
            _delete_sql(conn, "detach_invoice_audit_history", """UPDATE public.AP_INVOICE_AUDIT_LOG
                         SET event_details=event_details || jsonb_build_object('deleted_invoice_snapshot',%s::jsonb,'detached_at',NOW()),
                             invoice_id=NULL WHERE invoice_id=%s::uuid""", (__import__('json').dumps(invoice_snapshot),invoice_uuid))
            _delete_sql(conn, "detach_reversal_case_history", """UPDATE public.AP_REVERSAL_CASES
                         SET invoice_snapshot=invoice_snapshot || jsonb_build_object('deleted_invoice_snapshot',%s::jsonb),
                             invoice_id=NULL,updated_at=NOW() WHERE invoice_id=%s::uuid""",
                         (__import__('json').dumps(invoice_snapshot),invoice_uuid))
            _delete_sql(
                conn, "write_invoice_deletion_audit",
                """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
                   VALUES('INVOICE_DELETED','SUCCESS','LOCAL_USER',%s::jsonb)""",
                (__import__('json').dumps({'invoice_id':str(invoice_uuid),'intake_id':str(intake_uuid) if intake_uuid else None,
                                           'invoice_snapshot':invoice_snapshot,'audit_history_preserved':True}),),
            )
            for fk in fk_rows:
                if int(fk['key_count']) != 1 or fk['parent_column'] != 'invoice_id':
                    raise RuntimeError(f"Unsupported FK prevents safe deletion: {fk['child_schema']}.{fk['child_table']}")
                # Classification audit is a retained audit trail, not a disposable
                # invoice child. Detach its nullable invoice reference rather than
                # attempting DELETE (the AP runtime role intentionally lacks DELETE).
                if fk['child_schema'] == 'public' and fk['child_table'] == 'ap_expense_classification_audit':
                    if fk['child_column'] != 'invoice_id' or bool(fk.get('child_not_null')):
                        raise RuntimeError(
                            "Cannot preserve expense classification audit: its invoice reference is not nullable. "
                            "No invoice rows were deleted."
                        )
                    detach_query = sql.SQL('UPDATE {} SET {}=NULL WHERE {}=%s::uuid').format(
                        sql.Identifier(fk['child_schema'], fk['child_table']),
                        sql.Identifier(fk['child_column']),
                        sql.Identifier(fk['child_column']),
                    )
                    _delete_sql(conn, "detach_expense_classification_audit", detach_query, (invoice_uuid,))
                    continue
                dynamic_query = sql.SQL('DELETE FROM {} WHERE {}=%s::uuid').format(
                    sql.Identifier(fk['child_schema'], fk['child_table']),
                    sql.Identifier(fk['child_column']),
                )
                _delete_sql(conn, f"delete_invoice_child_{fk['child_schema']}.{fk['child_table']}", dynamic_query, (invoice_uuid,))

            # Delete the registered summary row. Linked intake and its audit rows
            # are deleted only when the exact approval intake UUID is available.
            _delete_sql(conn, "delete_registered_invoice_summary",
                        "DELETE FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s::uuid", (invoice_uuid,))
            reversed_invoice_ids = purge_reversed_invoice_rows(conn, invoice.get('file_sha256'), str(invoice_uuid))
            if reversed_invoice_ids:
                _delete_sql(
                    conn, "write_reversed_versions_audit",
                    """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
                       VALUES('REVERSED_INVOICE_VERSIONS_PURGED','SUCCESS','LOCAL_USER',%s::jsonb)""",
                    (__import__('json').dumps({'invoice_id':str(invoice_uuid),'reversed_invoice_ids':reversed_invoice_ids,
                                               'audit_history_preserved':True}),),
                )
            if intake_uuid:
                classification_snapshot = json.dumps({
                    "deleted_intake_snapshot": {
                        "intake_id": str(intake_uuid),
                        "invoice_id": str(invoice_uuid),
                        "original_filename": invoice.get("original_filename"),
                    }
                }, ensure_ascii=False)
                _delete_sql(
                    conn, "detach_classification_audit_history",
                    """UPDATE public.AP_CLASSIFICATION_AUDIT
                       SET intake_snapshot=COALESCE(intake_snapshot,'{}'::jsonb) || %s::jsonb,
                           intake_id=NULL WHERE intake_id=%s::uuid""",
                    (classification_snapshot, intake_uuid),
                )
                intake_fks=_delete_sql(conn, "discover_linked_intake_foreign_keys", """SELECT cn.nspname child_schema,c.relname child_table,
                    ca.attname child_column,pa.attname parent_column,cardinality(f.conkey) key_count
                    FROM pg_constraint f JOIN pg_class c ON c.oid=f.conrelid JOIN pg_namespace cn ON cn.oid=c.relnamespace
                    JOIN pg_class p ON p.oid=f.confrelid JOIN pg_namespace pn ON pn.oid=p.relnamespace
                    JOIN LATERAL unnest(f.conkey) WITH ORDINALITY ck(attnum,ord) ON TRUE
                    JOIN LATERAL unnest(f.confkey) WITH ORDINALITY pk(attnum,ord) ON pk.ord=ck.ord
                    JOIN pg_attribute ca ON ca.attrelid=c.oid AND ca.attnum=ck.attnum
                    JOIN pg_attribute pa ON pa.attrelid=p.oid AND pa.attnum=pk.attnum
                    WHERE f.contype='f' AND pn.nspname='public' AND p.relname='ap_upload_intake_queue'
                      AND NOT (cn.nspname='public' AND c.relname IN ('ap_upload_intake_audit_log','ap_classification_audit'))
                    ORDER BY cn.nspname,c.relname""").fetchall()
                intake_audit_snapshot = json.dumps({
                    "deleted_intake_snapshot": {
                        "intake_id": str(intake_uuid),
                        "invoice_id": str(invoice_uuid),
                        "original_filename": invoice.get("original_filename"),
                    }
                }, ensure_ascii=False)
                _delete_sql(conn, "detach_upload_audit_history", """UPDATE public.AP_UPLOAD_INTAKE_AUDIT_LOG
                             SET event_details=COALESCE(event_details,'{}'::jsonb) || %s::jsonb
                                 || jsonb_build_object('detached_at',NOW()),
                                 intake_id=NULL WHERE intake_id=%s::uuid""", (intake_audit_snapshot,intake_uuid))
                for fk in intake_fks:
                    if int(fk['key_count']) != 1 or fk['parent_column'] != 'intake_id':
                        raise RuntimeError(f"Unsupported intake FK: {fk['child_schema']}.{fk['child_table']}")
                    dynamic_query = sql.SQL('DELETE FROM {} WHERE {}=%s::uuid').format(
                        sql.Identifier(fk['child_schema'], fk['child_table']),
                        sql.Identifier(fk['child_column']),
                    )
                    _delete_sql(conn, f"delete_linked_intake_{fk['child_schema']}.{fk['child_table']}", dynamic_query, (intake_uuid,))
                _delete_sql(conn, "delete_original_intake_row",
                            "DELETE FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s::uuid", (intake_uuid,))
        committed=True
        for locked_path in deferred_files:
            schedule_deferred_delete(locked_path)
        failures=[]
        for _,q in staged:
            try:permanently_delete_file(q)
            except OSError as e:failures.append(f'{q.name}: {e}')
        if failures: raise RuntimeError('Database deletion committed; file erase needs attention: '+'; '.join(failures))
        try:
            from backend.ap_excel_register import remove_invoice, refresh_views
            remove_invoice(intake_id=str(intake_uuid) if intake_uuid else None, invoice_id=str(invoice_uuid))
            refresh_views()
        except Exception as exc:
            raise RuntimeError('PostgreSQL and source files were deleted, but the Excel register could not be synchronized: '+str(exc))
        return {'invoice_id':str(invoice_uuid),'intake_id':str(intake_uuid) if intake_uuid else None,
                'deleted':True,'files_deleted':len(staged),'cleanup_warnings':[f'{p.name} is locked; automatic cleanup will retry in the background.' for p in deferred_files],'audit_history_preserved':True,
                'message':'Selected invoice and linked records deleted; locked generated files queued for automatic cleanup; audit history retained.'}
    except Exception:
        if not committed:
            for original,q in reversed(staged):
                try:
                    if q.exists() and not original.exists():q.replace(original)
                except OSError:pass
        raise


def purge_reversed_invoice_rows(conn, file_sha256: str, exclude_invoice_id: str | None = None) -> list[str]:
    """Remove soft-hidden prior approval versions for the same exact uploaded file.

    Their audit and reversal case snapshots are detached and retained. This is
    called only when the owner deletes the selected invoice/upload permanently.
    """
    # Build the optional exclusion as two explicit SQL shapes. Passing None to
    # a placeholder used only by IS NULL leaves PostgreSQL unable to infer its
    # type (the pending-upload Delete path calls this with no excluded invoice).
    # A missing hash cannot identify prior versions. Returning no matches is
    # safer than sending an untyped NULL parameter to PostgreSQL.
    if not file_sha256:
        return []
    base_query = """SELECT invoice_id,supplier_name,invoice_number,invoice_date,subtotal,vat_amount,total_amount,
                  original_filename,approval_status,reversal_reason
           FROM public.AP_INVOICE_SUMMARY
           WHERE file_sha256=%s::text AND COALESCE(deleted_flag,'N')='X'"""
    if exclude_invoice_id is None:
        rows = _delete_sql(conn, "find_reversed_invoice_versions", base_query + " FOR UPDATE", (str(file_sha256),)).fetchall()
    else:
        rows = _delete_sql(
            conn, "find_other_reversed_invoice_versions",
            base_query + " AND invoice_id<>%s::uuid FOR UPDATE",
            (str(file_sha256), UUID(str(exclude_invoice_id))),
        ).fetchall()
    removed=[]
    for row in rows:
        inv_id=row['invoice_id']
        snapshot={k:(str(v) if v is not None else None) for k,v in dict(row).items()}
        _delete_sql(
            conn, "detach_reversed_invoice_audit",
            """UPDATE public.AP_INVOICE_AUDIT_LOG
               SET event_details=event_details || jsonb_build_object('deleted_reversed_invoice_snapshot',%s::jsonb,'detached_at',NOW()),
                   invoice_id=NULL WHERE invoice_id=%s::uuid""",
            (__import__('json').dumps(snapshot), inv_id),
        )
        _delete_sql(
            conn, "detach_reversed_invoice_case",
            """UPDATE public.AP_REVERSAL_CASES
               SET invoice_snapshot=invoice_snapshot || jsonb_build_object('deleted_reversed_invoice_snapshot',%s::jsonb),
                   invoice_id=NULL,updated_at=NOW() WHERE invoice_id=%s::uuid""",
            (__import__('json').dumps(snapshot), inv_id),
        )
        _delete_sql(conn, "detach_reversed_duplicate_link",
                    "UPDATE public.AP_INVOICE_SUMMARY SET duplicate_of_invoice_id=NULL WHERE duplicate_of_invoice_id=%s::uuid", (inv_id,))
        _delete_sql(conn, "delete_reversed_product_research",
                    "DELETE FROM public.AP_PRODUCT_RESEARCH_LOG WHERE invoice_item_id IN (SELECT invoice_item_id FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s::uuid)", (inv_id,))
        _delete_sql(conn, "delete_reversed_unidentified_items",
                    "DELETE FROM public.AP_UNIDENTIFIED_ITEMS_REVIEW WHERE invoice_item_id IN (SELECT invoice_item_id FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s::uuid)", (inv_id,))
        fk_rows=_delete_sql(conn, "discover_reversed_invoice_foreign_keys",
            """SELECT cn.nspname child_schema,c.relname child_table,ca.attname child_column,
                      pa.attname parent_column,cardinality(f.conkey) key_count
               FROM pg_constraint f JOIN pg_class c ON c.oid=f.conrelid
               JOIN pg_namespace cn ON cn.oid=c.relnamespace JOIN pg_class p ON p.oid=f.confrelid
               JOIN pg_namespace pn ON pn.oid=p.relnamespace
               JOIN LATERAL unnest(f.conkey) WITH ORDINALITY ck(attnum,ord) ON TRUE
               JOIN LATERAL unnest(f.confkey) WITH ORDINALITY pk(attnum,ord) ON pk.ord=ck.ord
               JOIN pg_attribute ca ON ca.attrelid=c.oid AND ca.attnum=ck.attnum
               JOIN pg_attribute pa ON pa.attrelid=p.oid AND pa.attnum=pk.attnum
               WHERE f.contype='f' AND pn.nspname='public' AND p.relname='ap_invoice_summary'
                 AND NOT (cn.nspname='public' AND c.relname IN ('ap_invoice_audit_log','ap_reversal_cases','ap_invoice_summary'))
               ORDER BY cn.nspname,c.relname"""
        ).fetchall()
        for fk in fk_rows:
            if int(fk['key_count']) != 1 or fk['parent_column'] != 'invoice_id':
                raise RuntimeError(f"Unsupported FK prevents safe removal of reversed invoice version: {fk['child_schema']}.{fk['child_table']}")
            dynamic_query = sql.SQL('DELETE FROM {} WHERE {}=%s::uuid').format(
                sql.Identifier(fk['child_schema'], fk['child_table']),
                sql.Identifier(fk['child_column']),
            )
            _delete_sql(conn, f"delete_reversed_link_{fk['child_schema']}.{fk['child_table']}", dynamic_query, (inv_id,))
        _delete_sql(conn, "delete_reversed_invoice_summary",
                    "DELETE FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s::uuid", (inv_id,))
        removed.append(str(inv_id))
    return removed
