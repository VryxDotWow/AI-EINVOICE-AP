from __future__ import annotations
import json
import logging
import traceback
import re
from flask import has_request_context, request, session
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from backend.ap_db import get_connection


def _jsonable(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    return value



def _safe_error_text(value: str) -> str:
    """Remove common credential forms before retaining diagnostic text."""
    text = str(value or "")
    text = re.sub(r"(?i)(password|pwd|token|secret|api[_-]?key)(\s*[=:]\s*)([^\s,;]+)", r"\1\2[REDACTED]", text)
    text = re.sub(r"(?i)(postgres(?:ql)?://[^:/\s]+:)[^@/\s]+@", r"\1[REDACTED]@", text)
    return text[:24000]


def record_system_event(event_type: str, event_status: str, actor: str = "System", details: dict | None = None) -> bool:
    """Persist an audit event using a fresh connection, independent of a failed transaction."""
    payload = dict(details or {})
    try:
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
                   VALUES (%s,%s,%s,%s::jsonb)""",
                (str(event_type)[:100], str(event_status)[:30], str(actor or "System")[:160],
                 json.dumps(payload, default=_jsonable)),
            )
        return True
    except Exception:
        # Do not recursively log from this fallback. The caller's normal
        # application logger/console remains the fallback diagnostic channel.
        return False


class DatabaseAuditErrorHandler(logging.Handler):
    """Copy application ERROR/CRITICAL records into the Audit Trail."""
    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = _safe_error_text(record.getMessage())
            trace = ""
            if record.exc_info:
                trace = _safe_error_text("".join(traceback.format_exception(*record.exc_info)))
            details = {
                "logger": record.name,
                "level": record.levelname,
                "message": message,
                "exception_type": record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else None,
                "traceback": trace or None,
                "source_file": record.pathname,
                "source_line": record.lineno,
                "function": record.funcName,
            }
            actor = "System"
            if has_request_context():
                details.update({"http_method": request.method, "request_path": request.path,
                                "remote_addr": request.remote_addr})
                user = session.get("vryx_user") if session else None
                if isinstance(user, dict):
                    actor = str(user.get("display_name") or user.get("username") or "System")
            record_system_event("APPLICATION_ERROR", "ERROR", actor, details)
        except Exception:
            # Never allow audit persistence failures to break application handling.
            return


def install_database_error_audit(logger: logging.Logger) -> None:
    """Install the DB audit handler once on the Flask application logger."""
    if not any(isinstance(h, DatabaseAuditErrorHandler) for h in logger.handlers):
        handler = DatabaseAuditErrorHandler(level=logging.ERROR)
        logger.addHandler(handler)


def list_audit_events(limit: int = 200, event_type: str = "", invoice_number: str = "", date_from: str = "", date_to: str = ""):
    limit = max(1, min(int(limit or 200), 500))
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT * FROM (
                 SELECT a.audit_id::text AS event_id, a.invoice_id::text AS invoice_id,
                        COALESCE(a.event_details->>'invoice_number','') AS invoice_number,
                        COALESCE(a.event_details->>'supplier_name','') AS supplier_name,
                        a.event_type, a.event_status, a.event_details, a.created_at,
                        'INVOICE' AS source
                 FROM public.AP_INVOICE_AUDIT_LOG a
                 UNION ALL
                 SELECT ('UPLOAD-' || u.intake_audit_id::text), NULL,
                        COALESCE(u.event_details->>'invoice_number',''),
                        COALESCE(u.event_details->>'supplier_name',''),
                        u.event_type, 'RECORDED', u.event_details, u.created_at,
                        'UPLOAD' AS source
                 FROM public.AP_UPLOAD_INTAKE_AUDIT_LOG u
                 UNION ALL
                 SELECT ('CLASS-' || c.audit_id::text), NULL, '', '',
                        c.action_type, 'RECORDED',
                        jsonb_build_object('intake_snapshot',c.intake_snapshot,
                          'old_classification',c.old_classification,'new_classification',c.new_classification,
                          'changed_by_username',c.changed_by_username,'changed_by_level',c.changed_by_level,
                          'action_type',c.action_type,'reason',c.reason), c.created_at,
                        'CLASSIFICATION' AS source
                 FROM public.AP_CLASSIFICATION_AUDIT c
                 UNION ALL
                 SELECT ('SYSTEM-' || s.system_audit_id::text), NULL,
                        COALESCE(s.event_details->>'invoice_number',''),
                        COALESCE(s.event_details->>'supplier_name',''),
                        s.event_type, s.event_status, s.event_details, s.created_at,
                        'SYSTEM' AS source
                 FROM public.AP_SYSTEM_AUDIT_LOG s
               ) events
               WHERE (%s='' OR event_type ILIKE %s)
                 AND (%s='' OR invoice_number ILIKE %s OR supplier_name ILIKE %s)
                 AND (%s='' OR created_at >= %s::date)
                 AND (%s='' OR created_at < (%s::date + INTERVAL '1 day'))
               ORDER BY created_at DESC LIMIT %s""",
            (event_type, f"%{event_type}%", invoice_number, f"%{invoice_number}%", f"%{invoice_number}%",
             date_from, date_from, date_to, date_to, limit),
        ).fetchall()
    output=[]
    for row in rows:
        d=dict(row)
        d['created_at']=_jsonable(d.get('created_at'))
        d['event_details']=d.get('event_details') or {}
        output.append(d)
    return output


def clear_audit_history(actor: str = "Administrator"):
    with get_connection() as conn:
        invoice_count=conn.execute("SELECT COUNT(*) AS n FROM public.AP_INVOICE_AUDIT_LOG").fetchone()['n']
        upload_count=conn.execute("SELECT COUNT(*) AS n FROM public.AP_UPLOAD_INTAKE_AUDIT_LOG").fetchone()['n']
        system_count=conn.execute("SELECT COUNT(*) AS n FROM public.AP_SYSTEM_AUDIT_LOG").fetchone()['n']
        classification_count=conn.execute("SELECT COUNT(*) AS n FROM public.AP_CLASSIFICATION_AUDIT").fetchone()['n']
        conn.execute("DELETE FROM public.AP_INVOICE_AUDIT_LOG")
        conn.execute("DELETE FROM public.AP_UPLOAD_INTAKE_AUDIT_LOG")
        conn.execute("DELETE FROM public.AP_SYSTEM_AUDIT_LOG")
        conn.execute("DELETE FROM public.AP_CLASSIFICATION_AUDIT")
        # Testing-only cleanup: do not write a new event into the same history
        # that the administrator just asked to empty. This makes the clear
        # operation idempotent and leaves the audit list genuinely empty.
    return {'invoice_audit_events_cleared': int(invoice_count), 'upload_audit_events_cleared': int(upload_count), 'system_audit_events_cleared': int(system_count), 'classification_audit_events_cleared': int(classification_count)}
