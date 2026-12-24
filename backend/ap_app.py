from __future__ import annotations
from pathlib import Path
import csv
import io
from flask import Flask, jsonify, request, send_from_directory, send_file, Response, session
from backend.ap_config import settings
from backend.ap_db import database_ready, get_connection
from backend.ap_repositories import (list_recent_invoices, dashboard_summary,
                                  search_product_catalog, add_catalog_product,
                                  recover_missing_credit_note_references,
                                  recover_missing_pending_credit_note_numbers,
                                  dashboard_financial_charts)
from backend.ap_intake import enqueue_upload, list_upload_intake, get_upload_file_path
from backend.ap_upload import validate_upload_duplicate, build_storage_filename
from backend.ap_validation import safe_upload_name, validate_upload, sha256_bytes
from backend.ap_worker import start_worker
from backend.ap_review import approve_intake, reject_intake
from backend.ap_artifacts import artifact_paths
from uuid import UUID
from datetime import datetime, timezone
from backend.ap_accounting_exports import build_total_amt_workbook, build_input_vat_workbook
from decimal import Decimal, InvalidOperation
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from io import BytesIO
import re
import os, json, ipaddress
from backend import ap_auth
from backend import ap_action_security
from backend.ap_excel_register import mark_approved, refresh_views
from backend.ap_audit import (list_audit_events, clear_audit_history,
                              record_system_event, install_database_error_audit)
from backend.ap_reversals import undo_approval, analyze_financial_impact
from backend.ap_journal_reversal import reverse_posted_invoice_journal, JournalReversalError
from backend.ap_delete_app import register_delete_app
from backend.ap_invoice_purge import register_invoice_purge_routes
from backend.ap_file_register import get_file_register, build_file_register_workbook
from backend.ap_payment_terms_engine import parse_payment_terms, calculate_discount
from backend.ap_post_to_jv_action import execute_post_to_jv_action, PostToJVActionError

app = Flask(__name__)

# Register the read-only JE and AP VAT blueprints on the canonical Flask app.
from backend.journal_entries import journal_entries_bp
from backend.vat_tax import vat_tax_bp
from backend.ap_gl_drilldown import ap_gl_drilldown_bp
app.register_blueprint(journal_entries_bp)
app.register_blueprint(vat_tax_bp)
app.register_blueprint(ap_gl_drilldown_bp)

@app.get("/api/accounting/je-vat-route-status")
def je_vat_route_status():
    rules = {rule.rule for rule in app.url_map.iter_rules()}
    required = {
        "journal_entries": "/api/accounting/entries" in rules,
        "journal_entry_pdf": any(rule.startswith("/api/accounting/entries/<") and rule.endswith("/pdf") for rule in rules),
        "journal_entry_batch_pdf": "/api/accounting/entries/pdf-batch" in rules,
        "vat_report": "/api/accounting/vat-tax/report" in rules,
        "vat_csv": "/api/accounting/vat-tax/export.csv" in rules,
    }
    return jsonify({"registered": all(required.values()), "routes": required})
install_database_error_audit(app.logger)

@app.errorhandler(Exception)
def _vryx_unhandled_error(error):
    """Log unexpected backend failures and return structured JSON to the dashboard."""
    status_code = getattr(error, "code", None)
    if status_code is not None:
        return jsonify({"error": str(error)}), int(status_code)
    app.logger.exception(
        "UNHANDLED VRYX AP BACKEND ERROR: %s %s",
        request.method,
        request.path,
    )
    return jsonify({
        "error": "VRYX AP backend encountered an unhandled error.",
        "detail": f"{type(error).__name__}: {error}",
        "path": request.path,
    }), 500

app.secret_key = os.getenv("FLASK_SECRET_KEY") or os.urandom(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1")

# Shared Delete/Remove button and API are provided by backend.ap_delete_app.
register_delete_app(app)
register_invoice_purge_routes(app)

@app.get("/dashboard")
def dashboard():
    """Serve the Vryx AP dashboard frontend."""
    frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
    response = send_from_directory(frontend_dir, "index.html", max_age=0)
    # Ensure a replaced dashboard is not hidden by a stale browser cache.
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response

app.config["MAX_CONTENT_LENGTH"] = settings.MAX_UPLOAD_MB * 10 * 1024 * 1024  # batch request cap; each file is checked separately


@app.get("/")
def index():
    """Return backend service information and API endpoints."""
    return jsonify({
        "service": "Vryx AP Backend",
        "status": "running",
        "message": (
            "The Vryx Accounts Payable backend and dashboard are available. "
            "Use /dashboard to open the canonical frontend."
        ),
        "health": "/api/health",
        "endpoints": [
            "/api/health",
            "/api/dashboard/summary",
            "/api/invoices",
            "/api/invoices/upload",
            "/api/uploads",
            "/api/catalog/products",
        ],
    })



@app.get("/api/auth/setup-status")
def auth_setup_status():
    try: return jsonify(ap_auth.setup_status())
    except Exception as exc: return jsonify({"error":"Could not read user setup status","detail":str(exc)}),503

@app.post("/api/auth/bootstrap-owner")
def auth_bootstrap_owner():
    if not app.secret_key: return jsonify({"error":"Set FLASK_SECRET_KEY in .env before enabling authentication."}),503
    try:
        user=ap_auth.bootstrap_owner(request.get_json(silent=True) or {})
        session['vryx_user']=user
        return jsonify({"user":user,"message":"System Owner account created."}),201
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc: return jsonify({"error":"Owner setup failed","detail":str(exc)}),503

@app.post("/api/auth/login")
def auth_login():
    if not app.secret_key: return jsonify({"error":"Set FLASK_SECRET_KEY in .env before enabling authentication."}),503
    try: return jsonify({"user":ap_auth.login(request.get_json(silent=True) or {})})
    except ValueError as exc: return jsonify({"error":str(exc)}),401
    except Exception as exc: return jsonify({"error":"Login unavailable","detail":str(exc)}),503

@app.post("/api/security/authorize-action")
def authorize_sensitive_action():
    data=request.get_json(silent=True) or {}
    try:
        ok=ap_action_security.authorize(data.get('action',''),data.get('password',''),data.get('uses',1))
        if not ok: return jsonify({"error":"Incorrect authorization password."}),401
        return jsonify({"authorized":True,"action":str(data.get('action'))})
    except ValueError as exc: return jsonify({"error":str(exc)}),400

@app.get("/api/audit-trail")
def audit_trail():
    # Audit history is private: a successful Vryx password authorization is required.
    if not ap_action_security.consume("audit_view"):
        return jsonify({"error": "Password authorization is required to view the Audit Trail."}), 403
    try:
        return jsonify({"items":list_audit_events(request.args.get('limit',200,type=int),
            request.args.get('event',''),request.args.get('q',''),request.args.get('date_from',''),request.args.get('date_to',''))})
    except Exception as exc:
        app.logger.exception("Could not load VRYX audit trail")
        return jsonify({"error":"Could not load audit trail","detail":str(exc)}),503

@app.post("/api/audit-trail/clear")
def clear_audit_trail():
    if not ap_action_security.consume('clear_audit'):
        return jsonify({"error":"Password authorization is required."}),403
    try:
        user=ap_auth.current_user() or {}
        result=clear_audit_history(user.get('username','Local Administrator'))
        return jsonify({"cleared":True,**result})
    except Exception as exc:
        app.logger.exception("Audit trail cleanup failed")
        return jsonify({"error":"Could not clear audit trail","detail":str(exc)}),503

@app.post("/api/auth/logout")
def auth_logout():
    session.pop('vryx_user',None); return jsonify({"message":"Signed out."})

@app.get("/api/auth/me")
def auth_me():
    return jsonify({"user":ap_auth.current_user(),"setup":ap_auth.setup_status()})

@app.get("/api/admin/users")
@ap_auth.require_user(3, admin=True)
def admin_users():
    try: return jsonify({"items":ap_auth.list_users()})
    except Exception as exc: return jsonify({"error":"Could not list users","detail":str(exc)}),503

@app.post("/api/admin/users")
@ap_auth.require_user(3, admin=True)
def admin_create_user():
    try: return jsonify({"user":ap_auth.create_user(request.get_json(silent=True) or {},ap_auth.current_user())}),201
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc: return jsonify({"error":"Could not create user","detail":str(exc)}),503

@app.patch("/api/admin/users/<int:user_id>")
@ap_auth.require_user(3, admin=True)
def admin_update_user(user_id):
    try: return jsonify({"user":ap_auth.update_user(user_id,request.get_json(silent=True) or {},ap_auth.current_user())})
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc: return jsonify({"error":"Could not update user","detail":str(exc)}),503

@app.post("/api/admin/users/<int:user_id>/reset-password")
@ap_auth.require_user(3, admin=True)
def admin_reset_user_password(user_id):
    try: return jsonify(ap_auth.reset_user_password(user_id,(request.get_json(silent=True) or {}).get('password',''),ap_auth.current_user()))
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc: return jsonify({"error":"Could not reset password","detail":str(exc)}),503





# SEQ327: Company-specific Accounting Settings UI API.
# Prefixes and last-used numbers are system-managed/read-only in the UI.
@app.get("/api/accounting/settings")
def accounting_settings_get():
    try:
        company_code = request.args.get("company_code", type=int)
        if not company_code or company_code <= 0:
            return jsonify({"error": "A valid company_code is required."}), 400
        with get_connection() as conn:
            company = conn.execute(
                """SELECT company_code, company_name
                   FROM public.AP_ACCOUNTING_COMPANY
                   WHERE company_code=%s""",
                (company_code,),
            ).fetchone()
            if not company:
                return jsonify({"error": "Company Code not found."}), 404

            numbering = conn.execute(
                """SELECT company_code, document_type, document_name,
                          current_prefix, last_number_used, last_sequence,
                          calendar_year, is_enabled
                   FROM public.V_AP_DOCUMENT_NUMBER_SETTINGS
                   WHERE company_code=%s
                   ORDER BY CASE document_type WHEN 'JV' THEN 1 WHEN 'JE' THEN 2 ELSE 3 END""",
                (company_code,),
            ).fetchall()
            approval = conn.execute(
                """SELECT company_code, document_type, approval_required,
                          minimum_approvals, is_enabled
                   FROM public.AP_JOURNAL_APPROVAL_CONFIG
                   WHERE company_code=%s AND document_type IN ('JV','JE')
                   ORDER BY CASE document_type WHEN 'JV' THEN 1 ELSE 2 END""",
                (company_code,),
            ).fetchall()
            fy = conn.execute(
                """SELECT company_code, financial_year_type, year_start_month,
                          year_start_day, is_enabled
                   FROM public.AP_FINANCIAL_YEAR_CONFIG
                   WHERE company_code=%s""",
                (company_code,),
            ).fetchone()

        return jsonify({
            "company": dict(company),
            "numbering": [dict(x) for x in numbering],
            "approval": [dict(x) for x in approval],
            "financial_year": dict(fy) if fy else None,
        })
    except Exception as exc:
        app.logger.exception("Could not read SEQ327 accounting settings")
        return jsonify({"error": "Could not load Accounting Settings.", "detail": str(exc)}), 503


@app.put("/api/accounting/settings/approval")
def accounting_settings_update_approval():
    # Match the application's existing password-grant security model.
    if not ap_action_security.consume("financial_correction"):
        return jsonify({"error": "Password authorization is required to change accounting settings."}), 403
    data = request.get_json(silent=True) or {}
    company_code = data.get("company_code")
    approvals = data.get("approval")
    if not isinstance(company_code, int) or company_code <= 0:
        return jsonify({"error": "A valid company_code is required."}), 400
    if not isinstance(approvals, list):
        return jsonify({"error": "Approval settings must be supplied as a list."}), 400
    normalized = {}
    for item in approvals:
        if not isinstance(item, dict) or item.get("document_type") not in {"JV", "JE"}:
            return jsonify({"error": "Only JV and JE approval settings can be changed here."}), 400
        required = item.get("approval_required")
        if not isinstance(required, bool):
            return jsonify({"error": "approval_required must be true or false."}), 400
        normalized[item["document_type"]] = required
    if set(normalized) != {"JV", "JE"}:
        return jsonify({"error": "Provide both JV and JE approval settings."}), 400
    try:
        with get_connection() as conn:
            exists = conn.execute(
                "SELECT 1 FROM public.AP_ACCOUNTING_COMPANY WHERE company_code=%s",
                (company_code,),
            ).fetchone()
            if not exists:
                return jsonify({"error": "Company Code not found."}), 404
            for doc_type, required in normalized.items():
                conn.execute(
                    """UPDATE public.AP_JOURNAL_APPROVAL_CONFIG
                       SET approval_required=%s, updated_at=NOW()
                       WHERE company_code=%s AND document_type=%s""",
                    (required, company_code, doc_type),
                )
        return jsonify({"message": "JV and JE approval settings saved.", "company_code": company_code})
    except Exception as exc:
        app.logger.exception("Could not update SEQ327 approval settings")
        return jsonify({"error": "Could not save approval settings.", "detail": str(exc)}), 503


# Company Master: dedicated table created by the supplied additive migration SQL.
# This feature does not read or modify invoice/OCR tables.
_COMPANY_MASTER_FIELDS = (
    "legal_name", "trade_name", "legal_form", "licence_number", "issuing_authority",
    "issue_date", "expiry_date", "business_activities", "owner_shareholder", "sponsor",
    "authorized_representative", "representative_designation", "trn", "vat_status",
    "vat_effective_date", "country", "emirate_city", "street_building", "postal_code",
    "po_box", "official_email", "contact_phone", "mobile", "website",
)

def _company_master_payload(data):
    values = {key: (str(data.get(key) or "").strip() or None) for key in _COMPANY_MASTER_FIELDS}
    values["legal_name"] = values["legal_name"] or ""
    trn = values["trn"]
    if trn and not re.fullmatch(r"\d{15}", trn):
        raise ValueError("TRN must contain exactly 15 digits.")
    for key in ("issue_date", "expiry_date", "vat_effective_date"):
        if values[key]:
            try:
                datetime.strptime(values[key], "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"{key.replace('_', ' ').title()} must be a valid date.")
    if values["issue_date"] and values["expiry_date"] and values["expiry_date"] < values["issue_date"]:
        raise ValueError("Expiry Date cannot be earlier than Issue Date.")
    if not values["legal_name"]:
        raise ValueError("Legal Company Name is required.")
    if values["vat_status"] not in {"Registered", "Not Registered", "Pending"}:
        raise ValueError("Select a valid VAT Registration Status.")
    values["is_default"] = bool(data.get("is_default"))
    return values

def _company_master_item(row):
    item = dict(row)
    for key in ("issue_date", "expiry_date", "vat_effective_date"):
        if item.get(key): item[key] = item[key].isoformat()
    return item

@app.get("/api/company-master")
def company_master_list():
    try:
        q = request.args.get("q", "").strip()
        with get_connection() as conn:
            rows = conn.execute(
                """SELECT * FROM public.AP_COMPANY_MASTER
                   WHERE (%s = '' OR legal_name ILIKE %s OR COALESCE(trade_name,'') ILIKE %s OR COALESCE(trn,'') ILIKE %s)
                   ORDER BY is_default DESC, legal_name, company_id""",
                (q, f"%{q}%", f"%{q}%", f"%{q}%"),
            ).fetchall()
        return jsonify({"items": [_company_master_item(row) for row in rows], "fta_status": "Not Connected – Demo"})
    except Exception as exc:
        app.logger.exception("Could not read Company Master")
        return jsonify({"error": "Company Master storage is not ready. Apply the supplied AP_COMPANY_MASTER migration in the existing PostgreSQL database.", "detail": str(exc)}), 503

@app.post("/api/company-master")
def company_master_create():
    try:
        values = _company_master_payload(request.get_json(silent=True) or {})
        columns = list(_COMPANY_MASTER_FIELDS) + ["is_default"]
        with get_connection() as conn:
            if values["is_default"]:
                conn.execute("UPDATE public.AP_COMPANY_MASTER SET is_default=FALSE WHERE is_default=TRUE")
            row = conn.execute(
                "INSERT INTO public.AP_COMPANY_MASTER (" + ",".join(columns) + ") VALUES (" + ",".join(["%s"] * len(columns)) + ") RETURNING *",
                tuple(values[c] for c in columns),
            ).fetchone()
        return jsonify({"message": "Company created and saved to PostgreSQL.", "item": _company_master_item(row)}), 201
    except ValueError as exc: return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        app.logger.exception("Could not create Company Master record")
        return jsonify({"error": "Could not create company. Confirm the AP_COMPANY_MASTER migration is installed.", "detail": str(exc)}), 503

@app.put("/api/company-master/<int:company_id>")
def company_master_update(company_id):
    try:
        values = _company_master_payload(request.get_json(silent=True) or {})
        columns = list(_COMPANY_MASTER_FIELDS)
        with get_connection() as conn:
            exists = conn.execute("SELECT company_id FROM public.AP_COMPANY_MASTER WHERE company_id=%s", (company_id,)).fetchone()
            if not exists: return jsonify({"error": "Company record not found."}), 404
            if values["is_default"]:
                conn.execute("UPDATE public.AP_COMPANY_MASTER SET is_default=FALSE WHERE is_default=TRUE AND company_id<>%s", (company_id,))
            assignments = ",".join(f"{c}=%s" for c in columns) + ",is_default=%s,updated_at=NOW()"
            row = conn.execute("UPDATE public.AP_COMPANY_MASTER SET " + assignments + " WHERE company_id=%s RETURNING *",
                               tuple(values[c] for c in columns) + (values["is_default"], company_id)).fetchone()
        return jsonify({"message": "Company updated in PostgreSQL.", "item": _company_master_item(row)})
    except ValueError as exc: return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        app.logger.exception("Could not update Company Master record %s", company_id)
        return jsonify({"error": "Could not update company.", "detail": str(exc)}), 503

@app.delete("/api/company-master/<int:company_id>")
def company_master_delete(company_id):
    try:
        with get_connection() as conn:
            row = conn.execute("DELETE FROM public.AP_COMPANY_MASTER WHERE company_id=%s RETURNING company_id", (company_id,)).fetchone()
        if not row: return jsonify({"error": "Company record not found."}), 404
        return jsonify({"message": "Company deleted from PostgreSQL."})
    except Exception as exc:
        app.logger.exception("Could not delete Company Master record %s", company_id)
        return jsonify({"error": "Could not delete company.", "detail": str(exc)}), 503


@app.get("/api/health")
def health():
    ready = database_ready()
    return jsonify({"service":"Vryx AP Backend", "status":"ready" if ready else "database_not_ready",
                    "postgresql_connected":ready, "scope":"Accounts Payable only",
                    "agent_stage":"OCR_EXTRACTION_WITH_HUMAN_REVIEW"}), (200 if ready else 503)

@app.get("/api/dashboard/summary")
def summary():
    try:
        return jsonify(dashboard_summary())
    except Exception as exc:
        return jsonify({"error":"Could not read dashboard summary", "detail":str(exc)}), 503

@app.get("/api/dashboard/financial-charts")
def financial_charts():
    period = request.args.get("period", "month")
    date_from = request.args.get("from")
    date_to = request.args.get("to")
    try:
        return jsonify(dashboard_financial_charts(period, date_from, date_to))
    except Exception as exc:
        app.logger.exception("Could not calculate dashboard financial charts")
        return jsonify({"error": "Could not calculate dashboard financial charts", "detail": str(exc)}), 503

@app.get("/api/reports/file-register")
def file_register():
    try:
        return jsonify({"items": get_file_register(request.args)})
    except Exception as exc:
        app.logger.exception("Could not build PostgreSQL File Register")
        return jsonify({"error":"Could not build File Register", "detail":str(exc)}), 503

@app.get("/api/reports/file-register.xlsx")
def file_register_excel():
    try:
        rows = get_file_register(request.args)
        stream = build_file_register_workbook(rows)
        return send_file(stream, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True, download_name="VRYX-AP-File-Register.xlsx")
    except Exception as exc:
        app.logger.exception("Could not export PostgreSQL File Register")
        return jsonify({"error":"Could not export File Register", "detail":str(exc)}), 503

@app.get("/api/payment-terms/invoices")
def payment_terms_invoice_options():
    """List approved invoices for payment-term review without changing their status."""
    try:
        with get_connection() as conn:
            rows=conn.execute("""SELECT s.invoice_id,s.supplier_name,s.invoice_number,s.invoice_date,
                s.transaction_date,s.subtotal,s.vat_amount,s.total_amount,s.currency,s.payment_method,
                t.payment_terms_text,t.final_due_date,t.terms_confirmed
                FROM public.AP_INVOICE_SUMMARY s LEFT JOIN public.AP_INVOICE_PAYMENT_TERMS t ON t.invoice_id=s.invoice_id
                WHERE COALESCE(s.deleted_flag,'N')<>'X' AND COALESCE(s.approval_status,'')='APPROVED'
                ORDER BY s.invoice_date DESC NULLS LAST,s.supplier_name LIMIT 500""").fetchall()
        return jsonify({"items":[{k:(v.isoformat() if hasattr(v,'isoformat') else str(v) if hasattr(v,'as_tuple') else v) for k,v in dict(r).items()} for r in rows]})
    except Exception as exc:
        app.logger.exception("Could not load invoices for payment-term review")
        return jsonify({"error":"Could not load invoice payment terms","detail":str(exc)}),503

@app.get("/api/calendar/payment-reminders")
def payment_calendar_reminders():
    """Read-only calendar events from approved AP invoices and confirmed terms."""
    try:
        year = request.args.get("year", type=int)
        month = request.args.get("month", type=int)
        if not year or not month or month < 1 or month > 12:
            return jsonify({"error":"A valid year and month are required."}), 400
        with get_connection() as conn:
            rows = conn.execute("""
                SELECT s.invoice_id, s.supplier_name, s.invoice_number, s.invoice_date,
                       COALESCE(s.subtotal, s.total_amount-COALESCE(s.vat_amount,0)) AS taxable_amount,
                       s.vat_amount, s.total_amount, s.currency, s.approval_status,
                       t.payment_terms_text, t.payment_term_start_date,
                       t.discount_expiry_date, t.final_due_date, t.discount_rate,
                       t.discount_amount, t.discount_vat_adjustment,
                       t.potential_net_settlement, t.discount_status, t.terms_confirmed,
                       t.payment_method
                FROM public.AP_INVOICE_SUMMARY s
                LEFT JOIN public.AP_INVOICE_PAYMENT_TERMS t ON t.invoice_id=s.invoice_id
                WHERE COALESCE(s.deleted_flag,'N') <> 'X'
                  AND COALESCE(s.approval_status,'')='APPROVED'
                  AND COALESCE(t.terms_confirmed,FALSE)=TRUE
                  AND ( (t.final_due_date >= make_date(%s,%s,1)
                         AND t.final_due_date < (make_date(%s,%s,1) + INTERVAL '1 month'))
                     OR (t.discount_expiry_date >= make_date(%s,%s,1)
                         AND t.discount_expiry_date < (make_date(%s,%s,1) + INTERVAL '1 month')) )
                ORDER BY COALESCE(t.final_due_date,t.discount_expiry_date), s.supplier_name
            """, (year,month,year,month,year,month,year,month)).fetchall()
        return jsonify({"items":[{k:(v.isoformat() if hasattr(v,'isoformat') else str(v) if hasattr(v,'as_tuple') else v) for k,v in dict(r).items()} for r in rows]})
    except Exception as exc:
        app.logger.exception("Could not load AP payment calendar")
        return jsonify({"error":"Could not load payment calendar. Confirm SEQ333 migration is installed.","detail":str(exc)}),503

@app.put("/api/invoices/<invoice_id>/payment-terms")
def update_invoice_payment_terms(invoice_id):
    """Save reviewed payment terms for an existing invoice; never changes posting state."""
    data=request.get_json(silent=True) or {}
    try:
        terms=str(data.get('payment_terms_text') or '').strip()
        start=data.get('payment_term_start_date') or data.get('transaction_date') or data.get('invoice_date')
        if not terms:
            raise ValueError('Payment terms are required.')
        parsed=parse_payment_terms(terms)
        if not parsed['recognized']:
            raise ValueError('Payment terms were not recognized. Enter or confirm the supplier terms manually.')
        if not start:
            raise ValueError('Confirm the payment-term start date.')
        with get_connection() as conn:
            inv=conn.execute("SELECT invoice_id,subtotal,vat_amount,total_amount,invoice_date,transaction_date,payment_method FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s::uuid AND COALESCE(deleted_flag,'N')<>'X'",(invoice_id,)).fetchone()
            if not inv: raise ValueError('Invoice not found.')
            calc=calculate_discount(taxable_amount=inv['subtotal'] if inv['subtotal'] is not None else inv['total_amount']- (inv['vat_amount'] or 0),vat_amount=inv['vat_amount'] or 0,terms=terms,start_date=start)
            due=data.get('final_due_date') or calc.get('final_due_date')
            conn.execute("""INSERT INTO public.AP_INVOICE_PAYMENT_TERMS
              (invoice_id,payment_terms_text,discount_rate,discount_days,net_days,payment_term_start_date,
               discount_expiry_date,final_due_date,discount_amount,discount_vat_adjustment,
               potential_net_settlement,discount_status,payment_method,terms_source,terms_confirmed,updated_at)
              VALUES (%s::uuid,%s,%s,%s,%s,%s::date,%s::date,%s::date,%s,%s,%s,%s,%s,'MANUAL',TRUE,NOW())
              ON CONFLICT(invoice_id) DO UPDATE SET payment_terms_text=EXCLUDED.payment_terms_text,
               discount_rate=EXCLUDED.discount_rate,discount_days=EXCLUDED.discount_days,net_days=EXCLUDED.net_days,
               payment_term_start_date=EXCLUDED.payment_term_start_date,discount_expiry_date=EXCLUDED.discount_expiry_date,
               final_due_date=EXCLUDED.final_due_date,discount_amount=EXCLUDED.discount_amount,
               discount_vat_adjustment=EXCLUDED.discount_vat_adjustment,potential_net_settlement=EXCLUDED.potential_net_settlement,
               discount_status=EXCLUDED.discount_status,payment_method=COALESCE(EXCLUDED.payment_method,AP_INVOICE_PAYMENT_TERMS.payment_method),
               terms_source='MANUAL',terms_confirmed=TRUE,updated_at=NOW()""",
              (invoice_id,terms,calc.get('discount_rate'),calc.get('discount_days'),calc.get('net_days'),start,
               calc.get('discount_expiry_date'),due,calc.get('discount_amount'),calc.get('discount_vat_adjustment'),
               calc.get('potential_net_settlement'),calc.get('discount_status'),inv.get('payment_method')))
        return jsonify({"saved":True,"calculation":calc,"final_due_date":due})
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc:
        app.logger.exception("Could not save payment terms for invoice %s",invoice_id)
        return jsonify({"error":"Could not save payment terms","detail":str(exc)}),503

@app.get("/api/invoices")
def invoices():
    # Reversal-status lookup shares this established route so it also works
    # when deployments do not yet have the newer dedicated status endpoint.
    reversal_status_for = request.args.get("reversal_status_for")
    if reversal_status_for:
        try:
            invoice_uuid = str(UUID(str(reversal_status_for)))
            with get_connection() as conn:
                row = conn.execute(
                    """SELECT original.journal_id AS original_journal_id,
                              original.journal_number AS original_journal_number,
                              reversal.journal_id AS reversal_journal_id,
                              reversal.journal_number AS reversal_journal_number,
                              reversal.journal_status AS reversal_status
                       FROM public.AP_JOURNAL_HEADERS original
                       LEFT JOIN LATERAL (
                           SELECT journal_id, journal_number, journal_status
                           FROM public.AP_JOURNAL_HEADERS
                           WHERE reversal_of_journal_id = original.journal_id
                           LIMIT 1
                       ) reversal ON TRUE
                       WHERE original.invoice_id = %s
                         AND original.journal_status = 'POSTED'
                         AND original.reversal_of_journal_id IS NULL
                       LIMIT 1""",
                    (invoice_uuid,),
                ).fetchone()
            if not row:
                return jsonify({"reversed":False,"reversal_exists":False})
            data = dict(row)
            exists = bool(data.get("reversal_journal_id"))
            posted = exists and str(data.get("reversal_status") or "").upper() == "POSTED"
            return jsonify({
                "reversed": bool(posted),
                "reversal_exists": bool(exists),
                "original_journal_number": data.get("original_journal_number"),
                "reversal_journal_number": data.get("reversal_journal_number"),
                "reversal_status": data.get("reversal_status")
            })
        except Exception:
            app.logger.exception("Could not read reversal status for invoice %s", reversal_status_for)
            return jsonify({"error":"Could not check whether this journal was already reversed."}), 503
    try:
        return jsonify({"items":list_recent_invoices(request.args.get("limit", 50, type=int))})
    except Exception as exc:
        return jsonify({"error":"Could not read invoices", "detail":str(exc)}), 503


@app.get("/api/invoices/<invoice_id>/reversal-status")
def invoice_reversal_status(invoice_id):
    """Read-only check used by the Invoice Register to show an existing reversal."""
    try:
        from uuid import UUID
        invoice_uuid = str(UUID(str(invoice_id)))
        with get_connection() as conn:
            row = conn.execute(
                """SELECT original.journal_id AS original_journal_id,
                          original.journal_number AS original_journal_number,
                          reversal.journal_id AS reversal_journal_id,
                          reversal.journal_number AS reversal_journal_number,
                          reversal.journal_status AS reversal_status
                   FROM public.AP_JOURNAL_HEADERS original
                   LEFT JOIN LATERAL (
                       SELECT journal_id, journal_number, journal_status
                       FROM public.AP_JOURNAL_HEADERS
                       WHERE reversal_of_journal_id = original.journal_id
                       ORDER BY created_at DESC NULLS LAST
                       LIMIT 1
                   ) reversal ON TRUE
                   WHERE original.invoice_id = %s
                     AND original.journal_status = 'POSTED'
                     AND original.reversal_of_journal_id IS NULL
                   ORDER BY original.posted_at DESC NULLS LAST,
                            original.created_at DESC
                   LIMIT 1""",
                (invoice_uuid,),
            ).fetchone()
        if not row:
            return jsonify({"reversed":False,"reversal_exists":False})
        data = dict(row)
        exists = bool(data.get("reversal_journal_id"))
        posted = exists and str(data.get("reversal_status") or "").upper() == "POSTED"
        return jsonify({
            "reversed": bool(posted),
            "reversal_exists": bool(exists),
            "original_journal_number": data.get("original_journal_number"),
            "reversal_journal_number": data.get("reversal_journal_number"),
            "reversal_status": data.get("reversal_status")
        })
    except Exception:
        app.logger.exception("Could not read reversal status for invoice %s", invoice_id)
        return jsonify({"error":"Could not check whether this journal was already reversed."}), 503

@app.post("/api/uploads/recover-missing-credit-note-numbers")
def recover_pending_credit_note_numbers():
    try:
        return jsonify(recover_missing_pending_credit_note_numbers()), 200
    except Exception as exc:
        app.logger.exception("Could not recover pending credit-note numbers")
        return jsonify({"error":"Could not recover pending credit-note numbers","detail":str(exc)}), 503

@app.post("/api/invoices/recover-missing-credit-note-references")
def recover_credit_note_references():
    try:
        return jsonify(recover_missing_credit_note_references()), 200
    except Exception as exc:
        app.logger.exception("Could not recover missing credit-note references")
        return jsonify({"error":"Could not recover credit-note references","detail":str(exc)}), 503

@app.post("/api/invoices/<invoice_id>/undo-approval")
def undo_invoice_approval(invoice_id):
    if not ap_action_security.consume('undo_approval'):
        return jsonify({"error":"Password authorization is required."}),403
    data=request.get_json(silent=True) or {}
    user=ap_auth.current_user() or {}
    try:
        result=undo_approval(invoice_id,data.get('reason',''),user.get('username','Local Administrator'))
        return jsonify({"message":"Approval reversed. Invoice returned to Pending Review.","result":result})
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc:
        app.logger.exception("Could not undo approval for invoice %s",invoice_id)
        return jsonify({"error":"Could not reverse approval","detail":str(exc)}),503

@app.post("/api/invoices/<invoice_id>/reversal-analysis")
def invoice_reversal_analysis(invoice_id):
    if not ap_action_security.consume('financial_correction'):
        return jsonify({"error":"Password authorization is required."}),403
    data=request.get_json(silent=True) or {}
    user=ap_auth.current_user() or {}
    try:
        return jsonify({"analysis":analyze_financial_impact(invoice_id,data.get('reason',''),user.get('username','Local Administrator'))})
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc:
        app.logger.exception("Reversal analysis failed for invoice %s",invoice_id)
        return jsonify({"error":"Could not analyze reversal impact","detail":str(exc)}),503

@app.post("/api/invoices/<invoice_id>/post-to-jv")
def post_invoice_to_jv(invoice_id):
    """Post one approved AP invoice as a balanced JV/JE in PostgreSQL."""
    from backend.ap_post_to_jv import post_invoice, AccountingPostingError

    actor_user = ap_auth.current_user()
    if actor_user:
        actor = str(actor_user.get("display_name") or actor_user.get("username") or "").strip()
        if not actor:
            return jsonify({"error": "A valid posting user could not be identified.", "posted": False}), 401
    else:
        setup = ap_auth.setup_status()
        if not setup.get("setup_required"):
            return jsonify({"error": "Please sign in before posting a journal voucher.", "posted": False}), 401
        actor = "Local Administrator"

    if not ap_action_security.consume("post_invoice"):
        return jsonify({"error": "Posting authorization is required. Re-authorize and try again.", "posted": False}), 401

    try:
        result = post_invoice(invoice_id, actor)
        return jsonify({
            "message": "Journal voucher and journal entries posted successfully to the General Ledger.",
            "posting": result,
            "posted": True,
        }), 200
    except AccountingPostingError as exc:
        app.logger.warning("POST TO J/V blocked for invoice %s: %s", invoice_id, exc)
        return jsonify({"error": str(exc), "posted": False}), 409
    except Exception as exc:
        app.logger.exception("POST TO J/V failed for invoice %s", invoice_id)
        return jsonify({"error": f"Journal posting failed: {type(exc).__name__}: {exc}", "posted": False}), 500


def _accounting_rows(rows):
    from datetime import date, datetime
    from decimal import Decimal
    from uuid import UUID
    def clean(value):
        if isinstance(value, (date, datetime)): return value.isoformat()
        if isinstance(value, Decimal): return str(value)
        if isinstance(value, UUID): return str(value)
        return value
    return [{k: clean(v) for k, v in dict(row).items()} for row in rows]

@app.get("/api/accounting/journals")
def api_accounting_journals():
    try:
        from datetime import date
        raw_from=(request.args.get('date_from') or '').strip()
        raw_to=(request.args.get('date_to') or '').strip()
        try:
            date_from=date.fromisoformat(raw_from) if raw_from else None
            date_to=date.fromisoformat(raw_to) if raw_to else None
        except ValueError:
            return jsonify({"error":"Invalid date range. Use YYYY-MM-DD."}),400
        if date_from and date_to and date_from > date_to:
            return jsonify({"error":"Date From cannot be later than Date To."}),400
        # Build only the date predicates that are actually supplied. This avoids
        # PostgreSQL's IndeterminateDatatype error for untyped NULL parameters.
        sql = """SELECT journal_id,journal_number,posting_date,invoice_id,
            source_invoice_number AS invoice_number,supplier_name,currency,total_debit,total_credit,
            journal_status,posted_by,posted_at FROM public.AP_JOURNAL_HEADERS
            WHERE journal_status='POSTED'"""
        params = []
        if date_from is not None:
            sql += " AND posting_date >= %s"
            params.append(date_from)
        if date_to is not None:
            sql += " AND posting_date <= %s"
            params.append(date_to)
        sql += " ORDER BY posting_date DESC,created_at DESC LIMIT 1000"
        with get_connection() as conn:
            rows=conn.execute(sql, tuple(params)).fetchall()
        return jsonify({"items":_accounting_rows(rows),"date_from":raw_from or None,"date_to":raw_to or None})
    except Exception:
        app.logger.exception("JV register read failed")
        return jsonify({"error":"Could not load Journal Voucher Register. Verify database connectivity and Sequence 222."}),503

@app.get("/api/accounting/journals/<journal_id>/pdf")
def api_accounting_journal_pdf(journal_id):
    """Render a read-only PDF for an already-posted AP journal."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

        with get_connection() as conn:
            headers = conn.execute("""SELECT journal_id,journal_number,posting_date,
                source_invoice_number AS invoice_number,supplier_name,currency,total_debit,total_credit,
                journal_status,posted_by,posted_at FROM public.AP_JOURNAL_HEADERS
                WHERE journal_id=%s AND journal_status='POSTED'""", (journal_id,)).fetchall()
            if not headers:
                return jsonify({"error": "Posted journal voucher was not found."}), 404
            rows = conn.execute("""SELECT line_number,account_code,
                account_name_snapshot AS account_name,line_description,debit,credit,vat_code,vat_amount
                FROM public.AP_JOURNAL_LINES WHERE journal_id=%s ORDER BY line_number""", (journal_id,)).fetchall()

        header = dict(headers[0])
        lines = [dict(row) for row in rows]
        if not lines:
            return jsonify({"error": "No journal lines were found for this posted voucher."}), 404

        def text_value(obj, key, default=""):
            value = obj.get(key, default)
            return "" if value is None else str(value)
        def pdf_text(value):
            return str(value or "").encode("latin-1", "replace").decode("latin-1")
        def money(value):
            try: return f"{float(value or 0):,.2f}"
            except (TypeError, ValueError): return "0.00"

        output = BytesIO()
        doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=16*mm, leftMargin=16*mm,
                                topMargin=14*mm, bottomMargin=16*mm,
                                title="Journal Voucher " + text_value(header, "journal_number"),
                                author="VRYX Accounts Payable")
        styles = getSampleStyleSheet()
        styles.add(ParagraphStyle(name="JVTitle", parent=styles["Title"], fontName="Helvetica-Bold",
                                  fontSize=18, leading=22, alignment=TA_CENTER,
                                  textColor=colors.HexColor("#8A6717"), spaceAfter=3))
        styles.add(ParagraphStyle(name="JVSub", parent=styles["Normal"], fontSize=9,
                                  alignment=TA_CENTER, textColor=colors.HexColor("#555555"), spaceAfter=12))
        styles.add(ParagraphStyle(name="JVLabel", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8,
                                  textColor=colors.HexColor("#555555")))
        styles.add(ParagraphStyle(name="JVValue", parent=styles["Normal"], fontSize=9, leading=12))
        styles.add(ParagraphStyle(name="JVCell", parent=styles["Normal"], fontSize=7.5, leading=9))

        story = [Paragraph("JOURNAL VOUCHER", styles["JVTitle"]),
                 Paragraph("ACCOUNTS PAYABLE  |  POSTED JOURNAL", styles["JVSub"])]
        meta = [
            [Paragraph("JV NUMBER", styles["JVLabel"]), Paragraph("POSTING DATE", styles["JVLabel"]), Paragraph("STATUS", styles["JVLabel"])],
            [Paragraph(pdf_text(text_value(header,"journal_number")), styles["JVValue"]),
             Paragraph(pdf_text(text_value(header,"posting_date")), styles["JVValue"]),
             Paragraph(pdf_text(text_value(header,"journal_status")), styles["JVValue"])],
            [Paragraph("SUPPLIER", styles["JVLabel"]), Paragraph("INVOICE NUMBER", styles["JVLabel"]), Paragraph("CURRENCY", styles["JVLabel"])],
            [Paragraph(pdf_text(text_value(header,"supplier_name")), styles["JVValue"]),
             Paragraph(pdf_text(text_value(header,"invoice_number")), styles["JVValue"]),
             Paragraph(pdf_text(text_value(header,"currency","AED")), styles["JVValue"])]]
        meta_table = Table(meta, colWidths=[58*mm,58*mm,58*mm])
        meta_table.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,-1),colors.HexColor("#F7F4EA")),
            ("BOX",(0,0),(-1,-1),0.6,colors.HexColor("#B99A4A")),
            ("INNERGRID",(0,0),(-1,-1),0.35,colors.HexColor("#D8CCAA")),
            ("LEFTPADDING",(0,0),(-1,-1),7),("RIGHTPADDING",(0,0),(-1,-1),7),
            ("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6),
            ("VALIGN",(0,0),(-1,-1),"MIDDLE")]))
        story += [meta_table, Spacer(1,8*mm)]

        table_data = [["LINE","ACCOUNT CODE","ACCOUNT NAME","DESCRIPTION","DEBIT","CREDIT"]]
        for line in lines:
            table_data.append([
                pdf_text(text_value(line,"line_number")), pdf_text(text_value(line,"account_code")),
                Paragraph(pdf_text(text_value(line,"account_name")),styles["JVCell"]),
                Paragraph(pdf_text(text_value(line,"line_description")),styles["JVCell"]),
                money(line.get("debit")), money(line.get("credit"))])
        table_data.append(["","","","TOTAL",money(header.get("total_debit")),money(header.get("total_credit"))])
        ledger = Table(table_data, repeatRows=1,
                       colWidths=[10*mm,23*mm,39*mm,50*mm,24*mm,24*mm])
        ledger.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#302918")),
            ("TEXTCOLOR",(0,0),(-1,0),colors.white),
            ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),("FONTSIZE",(0,0),(-1,0),8),
            ("ALIGN",(0,0),(1,-1),"CENTER"),("ALIGN",(4,1),(-1,-1),"RIGHT"),
            ("BACKGROUND",(0,-1),(-1,-1),colors.HexColor("#F7F4EA")),
            ("FONTNAME",(0,-1),(-1,-1),"Helvetica-Bold"),
            ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#B9B9B9")),
            ("VALIGN",(0,0),(-1,-1),"MIDDLE"),
            ("LEFTPADDING",(0,0),(-1,-1),5),("RIGHTPADDING",(0,0),(-1,-1),5),
            ("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
        story += [ledger, Spacer(1,5*mm)]

        vat_lines = [x for x in lines if x.get("vat_code") or float(x.get("vat_amount") or 0) != 0]
        if vat_lines:
            story.append(Paragraph("VAT DETAILS", styles["Heading3"]))
            vat_data = [["LINE","VAT CODE","VAT AMOUNT"]]
            vat_data += [[pdf_text(text_value(x,"line_number")),pdf_text(text_value(x,"vat_code")),money(x.get("vat_amount"))] for x in vat_lines]
            vat_table = Table(vat_data, colWidths=[25*mm,70*mm,40*mm])
            vat_table.setStyle(TableStyle([
                ("BACKGROUND",(0,0),(-1,0),colors.HexColor("#EDE6D2")),
                ("FONTNAME",(0,0),(-1,0),"Helvetica-Bold"),
                ("GRID",(0,0),(-1,-1),0.4,colors.HexColor("#B9B9B9")),
                ("ALIGN",(2,1),(2,-1),"RIGHT"),("FONTSIZE",(0,0),(-1,-1),8),
                ("TOPPADDING",(0,0),(-1,-1),5),("BOTTOMPADDING",(0,0),(-1,-1),5)]))
            story += [vat_table, Spacer(1,5*mm)]

        story += [Paragraph("Posted by: " + pdf_text(text_value(header,"posted_by","—")) +
                            "    Posted at: " + pdf_text(text_value(header,"posted_at","—")), styles["JVCell"]),
                  Spacer(1,13*mm)]
        signatures = Table([["Prepared By: __________________________", "Reviewed / Approved By: __________________________"]],
                           colWidths=[88*mm,88*mm])
        signatures.setStyle(TableStyle([("FONTSIZE",(0,0),(-1,-1),8),("TOPPADDING",(0,0),(-1,-1),12)]))
        story += [signatures, Spacer(1,7*mm),
                  Paragraph("Read-only printout of an existing posted journal. This document does not create or modify accounting entries.",styles["JVCell"])]

        def footer(canvas, document):
            canvas.saveState(); canvas.setFont("Helvetica",7); canvas.setFillColor(colors.HexColor("#777777"))
            canvas.drawString(16*mm,9*mm,"VRYX Accounts Payable | Journal Voucher")
            canvas.drawRightString(A4[0]-16*mm,9*mm,f"Page {document.page}"); canvas.restoreState()
        doc.build(story,onFirstPage=footer,onLaterPages=footer)
        output.seek(0)
        filename = text_value(header,"journal_number","Journal-Voucher").replace("/","-") + ".pdf"
        return send_file(output,mimetype="application/pdf",as_attachment=False,download_name=filename,max_age=0)
    except Exception:
        app.logger.exception("JV PDF generation failed")
        return jsonify({"error":"Could not generate the Journal Voucher PDF. Check the backend log for details."}),500

@app.get("/api/accounting/journals/<journal_id>/lines")
def api_accounting_journal_lines(journal_id):
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows=conn.execute("""SELECT h.journal_id,h.journal_number,h.posting_date,
                h.source_invoice_number AS invoice_number,h.supplier_name,l.line_number,l.account_code,
                l.account_name_snapshot AS account_name,l.line_description,l.debit,l.credit,l.vat_code,l.vat_amount
                FROM public.AP_JOURNAL_HEADERS h JOIN public.AP_JOURNAL_LINES l ON l.journal_id=h.journal_id
                WHERE h.journal_id=%s AND h.journal_status='POSTED' ORDER BY l.line_number""",(journal_id,)).fetchall()
        if not rows: return jsonify({"error":"Posted journal or journal lines were not found."}),404
        return jsonify({"items":_accounting_rows(rows)})
    except Exception:
        app.logger.exception("JE detail read failed")
        return jsonify({"error":"Could not load Journal Entry details. Verify Sequence 222."}),503

@app.get("/api/accounting/trial-balance")
def api_accounting_trial_balance():
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows=conn.execute("""SELECT account_code,account_name,account_type,normal_balance,
                total_debit,total_credit,balance FROM public.V_AP_TRIAL_BALANCE ORDER BY account_code""").fetchall()
        return jsonify({"items":_accounting_rows(rows)})
    except Exception:
        app.logger.exception("AP Trial Balance read failed")
        return jsonify({"error":"Could not load AP Trial Balance. Verify Sequence 223 and its view."}),503


@app.get("/api/accounting/general-ledger")
def api_accounting_general_ledger():
    """Read-only AP General Ledger register sourced from the existing reporting view."""
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM public.v_ap_general_ledger"
            ).fetchall()
        return jsonify({"items": _accounting_rows(rows)})
    except Exception:
        app.logger.exception("AP General Ledger read failed")
        return jsonify({"error":"Could not load General Ledger. Verify that public.v_ap_general_ledger exists (SEQ350)."}),503


@app.get("/api/accounting/supplier-ledger/suppliers")
def api_accounting_supplier_ledger_suppliers():
    """Return suppliers present in the posted supplier subsidiary ledger."""
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows = conn.execute(
                """SELECT DISTINCT supplier_name
                   FROM public.ap_supplier_subsidiary_ledger
                   WHERE NULLIF(BTRIM(supplier_name::text),'') IS NOT NULL
                   ORDER BY supplier_name"""
            ).fetchall()
        return jsonify({"items": _accounting_rows(rows)})
    except Exception:
        app.logger.exception("Supplier subsidiary ledger supplier list failed")
        return jsonify({"error":"Could not load supplier list. Verify public.ap_supplier_subsidiary_ledger (SEQ350)."}),503


@app.get("/api/accounting/supplier-ledger")
def api_accounting_supplier_ledger():
    """Read-only supplier subsidiary ledger, optionally filtered by supplier_name."""
    supplier = (request.args.get("supplier") or "").strip()
    if not supplier:
        return jsonify({"error":"Select a supplier to view its subsidiary ledger."}),400
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows = conn.execute(
                """SELECT * FROM public.ap_supplier_subsidiary_ledger
                   WHERE supplier_name::text = %s
                   ORDER BY 1""",
                (supplier,),
            ).fetchall()
        return jsonify({"items": _accounting_rows(rows), "supplier": supplier})
    except Exception:
        app.logger.exception("Supplier subsidiary ledger read failed")
        return jsonify({"error":"Could not load this supplier ledger. Verify public.ap_supplier_subsidiary_ledger (SEQ350)."}),503


@app.get("/api/accounting/coa")
def api_accounting_coa():
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows=conn.execute("""SELECT account_code,account_name,account_type,normal_balance,
                financial_statement,statement_section,is_active,approval_status
                FROM public.AP_GL_ACCOUNT_MASTER ORDER BY account_code""").fetchall()
        return jsonify({"items":_accounting_rows(rows)})
    except Exception:
        app.logger.exception("COA read failed")
        return jsonify({"error":"Could not load Chart of Accounts. Verify Sequence 222."}),503

@app.get("/api/accounting/posting-config")
def api_accounting_posting_config():
    try:
        from backend.ap_db import get_connection
        with get_connection() as conn:
            rows=conn.execute("""SELECT config_key,config_value,approval_status,approved_by,approved_at
                FROM public.AP_ACCOUNTING_RULE_CONFIG ORDER BY config_key""").fetchall()
        return jsonify({"items":_accounting_rows(rows)})
    except Exception:
        app.logger.exception("Posting configuration read failed")
        return jsonify({"error":"Could not load posting configuration. Verify Sequence 222."}),503


@app.post("/api/invoices/<invoice_id>/reverse-posting")
def reverse_invoice_posting(invoice_id):
    if not ap_action_security.consume('reverse_posting'):
        return jsonify({"error":"Password authorization is required."}),403
    data = request.get_json(silent=True) or {}
    user = ap_auth.current_user() or {}
    actor = str(user.get("display_name") or user.get("username") or "").strip()
    if not actor:
        try:
            setup = ap_auth.setup_status()
        except Exception:
            app.logger.exception("Could not verify user setup before journal reversal")
            return jsonify({"error":"Could not verify user setup. Sign in and try again."}),503
        if not setup.get("setup_required"):
            return jsonify({"error":"Please sign in before reversing a journal."}),401
        actor = "Local Administrator"
    try:
        result = reverse_posted_invoice_journal(invoice_id, data.get("reason", ""), actor)
        return jsonify({"message":"A separate reversal journal was posted successfully. The original journal remains POSTED.","result":result})
    except JournalReversalError as exc:
        return jsonify({"error":str(exc)}),400
    except Exception:
        app.logger.exception("Journal reversal failed for invoice %s", invoice_id)
        return jsonify({"error":"Could not complete journal reversal. The transaction was rolled back; check the backend log."}),503

def _guarded_upload_request(field_name: str):
    """Catch failures while Flask parses multipart data or dispatches the upload helper."""
    try:
        incoming = request.files.getlist(field_name)
        return _receive_upload_batch(incoming)
    except Exception as exc:
        # This outer guard covers failures that happen before the per-file handler,
        # including multipart parsing and request.files access.
        app.logger.exception("Unhandled AP upload request failure (field=%s)", field_name)
        return jsonify({
            "error": "The upload request failed before the invoice could be registered.",
            "detail": str(exc),
            "stage": "UPLOAD_REQUEST_DISPATCH",
        }), 500


@app.post("/api/uploads")
@app.post("/api/invoices/upload")
def upload_invoice():
    """Backward-compatible single-file upload; receives its own timestamp batch."""
    return _guarded_upload_request("file")


@app.post("/api/uploads/batch")
def upload_invoice_batch():
    """Upload many documents as one timestamp-controlled AP batch."""
    return _guarded_upload_request("files")


def _is_local_uninitialized_upload_allowed():
    """Allow temporary upload-only access from loopback while no owner exists."""
    if os.getenv("VRYX_LOCAL_UPLOAD_MODE", "1").strip().lower() not in {"1", "true", "yes", "on"}:
        return False
    try:
        remote = ipaddress.ip_address(request.remote_addr or "")
    except ValueError:
        return False
    if not remote.is_loopback:
        return False

    host = (request.host or "").split("/", 1)[0].strip().lower()
    if host.startswith("["):
        host_name = host.split("]", 1)[0].strip("[]")
    else:
        host_name = host.rsplit(":", 1)[0] if ":" in host else host
    if host_name not in {"localhost", "127.0.0.1", "::1"}:
        return False

    # This mode is available only before the first System Owner is created.
    setup = ap_auth.setup_status()
    return bool(setup.get("setup_required"))


def _receive_upload_batch(files):
    """Receive AP documents only after an all-files duplicate preflight succeeds.

    Duplicate detection is based on SHA-256 content, not filename. If any selected
    file already exists in the active intake queue or registered invoice summary,
    the entire selected batch is rejected before writing files or inserting queue rows.
    """
    actor = None
    try:
        actor = ap_auth.current_user()
        if not actor and not _is_local_uninitialized_upload_allowed():
            return jsonify({"error": "Sign in before proceeding with selected documents."}), 401
    except Exception as exc:
        app.logger.exception("Could not verify AP upload session or local setup state")
        return jsonify({"error": "Could not verify upload authorization.", "detail": str(exc)}), 503

    incoming = [item for item in files if item and item.filename]
    if not incoming:
        return jsonify({"error": "Select at least one PDF, JPG or PNG invoice."}), 400

    # Read and validate every selected file first. No file is saved and no queue
    # record is created until the entire batch passes duplicate preflight.
    prepared = []
    errors = []
    seen_hashes = {}
    duplicates = []

    for uploaded_file in incoming:
        filename = getattr(uploaded_file, "filename", "") or "unnamed-upload"
        try:
            filename = safe_upload_name(filename)
            valid, message = validate_upload(filename, uploaded_file.mimetype or "")
            if not valid:
                errors.append({"filename": filename, "error": message})
                continue

            data = uploaded_file.read()
            if not data:
                errors.append({"filename": filename, "error": "The uploaded file is empty."})
                continue
            if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
                errors.append({"filename": filename, "error": f"File exceeds {settings.MAX_UPLOAD_MB} MB."})
                continue

            digest = sha256_bytes(data)
            if digest in seen_hashes:
                duplicates.append({
                    "filename": filename,
                    "duplicate_of": seen_hashes[digest],
                    "reason": "Same document content appears more than once in the selected batch.",
                    "is_duplicate_upload": True,
                })
                continue
            seen_hashes[digest] = filename
            prepared.append({
                "uploaded_file": uploaded_file,
                "filename": filename,
                "data": data,
                "digest": digest,
            })
        except Exception as exc:
            app.logger.exception("Could not inspect selected AP file %s", filename)
            errors.append({"filename": filename, "error": str(exc)})

    if errors:
        return jsonify({
            "error": "The selected batch contains invalid or unreadable files. Nothing was added.",
            "errors": errors,
        }), 400

    if duplicates:
        return jsonify({
            "error": "Duplicate document detected in the selected batch. Nothing was uploaded.",
            "duplicates": duplicates,
            "uploads": [],
            "invoice_created": False,
        }), 409

    # Check existing production records before writing any source file. A cleared
    # intake remains eligible for the existing explicit requeue behavior.
    try:
        with get_connection() as conn:
            for item in prepared:
                digest = item["digest"]
                validation = validate_upload_duplicate(conn, digest)
                if validation["decision"] == "REJECT":
                    duplicates.append({
                        "filename": item["filename"],
                        **validation,
                        "is_duplicate_upload": True,
                    })
                else:
                    item["allow_reversed_duplicate"] = validation["decision"] == "ALLOW_REVERSED"
                    item["reversed_invoice_id"] = validation.get("invoice_id")
    except Exception as exc:
        app.logger.exception("AP upload duplicate preflight failed")
        return jsonify({
            "error": "Could not verify whether the selected documents already exist. Nothing was uploaded.",
            "detail": str(exc),
        }), 503

    if duplicates:
        return jsonify({
            "error": "Duplicate invoice document detected. The entire batch was rejected; no files were added.",
            "duplicates": duplicates,
            "uploads": [],
            "invoice_created": False,
        }), 409

    batch_time = datetime.now(timezone.utc)
    batch_id = "APB-" + batch_time.strftime("%Y%m%d-%H%M%S-%fZ")
    accepted = []

    for item in prepared:
        uploaded_file = item["uploaded_file"]
        filename = item["filename"]
        data = item["data"]
        digest = item["digest"]
        stored_name = build_storage_filename(
            filename, digest, settings.UPLOAD_DIR,
            is_reupload=bool(item.get("allow_reversed_duplicate")),
        )
        target = settings.UPLOAD_DIR / stored_name

        try:
            settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise FileExistsError(f"Refusing to overwrite an existing invoice document: {target.name}")
            temp_target = target.with_name(target.name + "." + batch_id + ".tmp")
            temp_target.write_bytes(data)
            temp_target.replace(target)

            intake = enqueue_upload(
                filename=filename,
                mime_type=uploaded_file.mimetype or "application/octet-stream",
                size_bytes=len(data),
                sha256=digest,
                storage_path=str(target),
                batch_id=batch_id,
                batch_uploaded_at=batch_time,
                allow_reversed_duplicate=bool(item.get("allow_reversed_duplicate")),
            )

            # A concurrent request may have inserted the same hash after preflight.
            # In that race, stop and report it rather than treating it as accepted.
            if intake.get("is_duplicate_upload"):
                return jsonify({
                    "error": "A duplicate was registered while this batch was being processed. Stop and refresh the upload queue.",
                    "duplicates": [{"filename": filename, **intake}],
                    "uploads": [],
                    "invoice_created": False,
                }), 409

            classifications = request.form.get("classifications", "{}")
            try:
                classification_map = json.loads(classifications)
            except Exception:
                classification_map = {}
            chosen = classification_map.get(filename, {}) if isinstance(classification_map, dict) else {}
            if chosen and actor:
                ap_auth.set_classification(
                    intake["intake_id"],
                    {
                        "classification": chosen.get("classification"),
                        "reason": "First-stage classification before processing",
                    },
                    actor,
                )

            accepted.append({"filename": filename, **intake})

        except Exception as exc:
            app.logger.exception("Could not receive/register AP file %s", filename)
            return jsonify({
                "error": "The batch could not be fully registered. Check the upload queue before retrying.",
                "detail": str(exc),
                "uploads": accepted,
            }), 503

    return jsonify({
        "message": f"{len(accepted)} file(s) added to timestamped batch.",
        "batch": {
            "batch_id": batch_id,
            "batch_uploaded_at": batch_time.isoformat(),
            "uploaded_count": len(accepted),
            "duplicate_count": 0,
            "error_count": 0,
        },
        "uploads": accepted,
        "duplicates": [],
        "errors": [],
        "agent_stage": "OCR_EXTRACTION_WITH_HUMAN_REVIEW",
        "invoice_created": False,
    }), 202


@app.post("/api/uploads/<intake_id>/approve")
def approve_upload(intake_id):
    if not ap_action_security.consume('approve'):
        return jsonify({"error":"Password authorization is required."}),403
    data = request.get_json(silent=True) or {}
    try:
        user = ap_auth.current_user() or {}
        actor = user.get('username', 'LOCAL_USER') if isinstance(user, dict) else 'LOCAL_USER'
        invoice = approve_intake(intake_id, data, actor)
        excel_warning = None
        try:
            mark_approved(intake_id, invoice['invoice_id'], invoice.get('approved_at'), posted=False, approved_by=actor)
            refresh_views()
        except Exception as excel_exc:
            excel_warning = str(excel_exc)
            app.logger.exception("Invoice approved in PostgreSQL but Excel register sync failed for %s", intake_id)
        return jsonify({"message":"Invoice approved and saved to PostgreSQL. It is not posted to a general ledger.", "invoice":invoice,
                        "excel_sync_warning":excel_warning}), 201
    except ValueError as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception as exc:
        app.logger.exception("Could not approve AP intake %s", intake_id)
        return jsonify({"error":"Could not save invoice", "detail":str(exc)}), 503


@app.post("/api/uploads/<intake_id>/classification")
@ap_auth.require_user(1)
def update_upload_classification(intake_id):
    try:
        result=ap_auth.set_classification(intake_id,request.get_json(silent=True) or {},ap_auth.current_user())
        return jsonify({"classification":result})
    except ValueError as exc: return jsonify({"error":str(exc)}),400
    except Exception as exc: return jsonify({"error":"Classification update failed","detail":str(exc)}),503

@app.post("/api/uploads/<intake_id>/reject")
def reject_upload(intake_id):
    data = request.get_json(silent=True) or {}
    try:
        result = reject_intake(intake_id, str(data.get("reason") or "Rejected during human review"))
        return jsonify({"message":"Upload rejected; original file remains preserved.", "upload":result})
    except ValueError as exc:
        return jsonify({"error":str(exc)}), 400
    except Exception as exc:
        app.logger.exception("Could not reject AP intake %s", intake_id)
        return jsonify({"error":"Could not reject upload", "detail":str(exc)}), 503

def _send_invoice_document(path: Path, filename: str, stored_mime: str, download: bool = False):
    """Serve an uploaded invoice with a reliable inline PDF content type."""
    # Some older intake rows store application/octet-stream even for PDFs.
    # Detect PDF by its signature first, then use the filename as fallback.
    mime_type = (stored_mime or "").split(";", 1)[0].strip().lower()
    try:
        with path.open("rb") as source:
            signature = source.read(5)
    except OSError:
        return jsonify({"error": "Original invoice document cannot be read."}), 404
    if signature == b"%PDF-" or Path(filename or path.name).suffix.lower() == ".pdf":
        mime_type = "application/pdf"
    elif not mime_type or mime_type == "application/octet-stream":
        import mimetypes
        mime_type = mimetypes.guess_type(filename or path.name)[0] or "application/octet-stream"
    response = send_file(
        path,
        mimetype=mime_type,
        as_attachment=bool(download),
        download_name=Path(filename or path.name).name,
        conditional=True,
    )
    if not download:
        response.headers["Content-Disposition"] = f'inline; filename="{Path(filename or path.name).name.replace(chr(34), "")}"'
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store, max-age=0"
    return response


@app.post("/api/uploads/<intake_id>/reprocess-ocr")
def reprocess_upload_ocr(intake_id):
    """Restart OCR from the preserved original, then let the worker rebuild TXT/CSV."""
    try:
        intake_uuid = UUID(str(intake_id))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid upload reference."}), 400

    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT q.intake_id, q.processing_status, q.local_storage_path,
                          q.original_filename,
                          EXISTS (
                              SELECT 1 FROM public.AP_INVOICE_AUDIT_LOG a
                              WHERE a.event_type='INVOICE_APPROVED_AND_SAVED'
                                AND a.event_details->>'intake_id'=q.intake_id::text
                          ) AS already_approved
                   FROM public.AP_UPLOAD_INTAKE_QUEUE q
                   WHERE q.intake_id=%s::uuid
                   FOR UPDATE""",
                (intake_uuid,),
            ).fetchone()
            if not row:
                return jsonify({"error": "Upload record was not found."}), 404
            if row["already_approved"]:
                return jsonify({"error": "OCR reprocessing is blocked because this upload has already been saved as an approved invoice."}), 409

            status = str(row["processing_status"] or "").upper()
            if status in {"PROCESSING", "CSV_PROCESSING"}:
                return jsonify({"error": "This invoice is already being processed. Wait for the current worker stage to finish."}), 409
            if status in {"CLEARED", "DELETED", "REJECTED", "COMPLETED"}:
                return jsonify({"error": f"OCR reprocessing is not allowed from status {status}."}), 409

            source_path = Path(row["local_storage_path"]).resolve()
            upload_root = settings.UPLOAD_DIR.resolve()
            if upload_root not in source_path.parents or not source_path.is_file():
                return jsonify({"error": "The preserved original upload is missing or outside Uploaded-Doc. No record was changed."}), 404

            updated = conn.execute(
                """UPDATE public.AP_UPLOAD_INTAKE_QUEUE
                   SET processing_status='PENDING_AGENT',
                       extracted_text=NULL,
                       extraction_method=NULL,
                       extraction_confidence=NULL,
                       extraction_result=NULL,
                       failure_reason=NULL,
                       updated_at=NOW()
                   WHERE intake_id=%s::uuid
                   RETURNING intake_id, original_filename, processing_status""",
                (intake_uuid,),
            ).fetchone()

        return jsonify({
            "message": "OCR reprocessing queued from the preserved original. TXT and parsed fields will be regenerated by the existing worker.",
            "intake_id": str(updated["intake_id"]),
            "original_filename": updated["original_filename"],
            "processing_status": updated["processing_status"],
        }), 202
    except Exception as exc:
        app.logger.exception("Could not queue OCR reprocessing for intake %s", intake_id)
        return jsonify({"error": "Could not queue OCR reprocessing.", "detail": str(exc)}), 503


@app.get("/api/uploads/<intake_id>/file")
def upload_file(intake_id):
    """Stream the preserved original document to the browser for per-invoice review."""
    try:
        with get_connection() as conn:
            record = conn.execute(
                "SELECT original_filename, local_storage_path, mime_type FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",
                (intake_id,),
            ).fetchone()
        if not record:
            return jsonify({"error": "Original upload record was not found."}), 404
        path = Path(record["local_storage_path"]).resolve()
        mime_type = record["mime_type"]
        upload_root = settings.UPLOAD_DIR.resolve()
        if upload_root not in path.parents or not path.is_file():
            return jsonify({"error": "Original upload file is unavailable."}), 404
        return _send_invoice_document(
            path, record["original_filename"], mime_type,
            download=request.args.get("download") == "1",
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        app.logger.exception("Could not preview AP upload %s", intake_id)
        return jsonify({"error": "Could not open original upload", "detail": str(exc)}), 503


def _invoice_workbook(filename, header_values, items):
    """Build a per-invoice review workbook with separate header and line-item sheets."""
    wb = Workbook()
    ws = wb.active
    ws.title = "INVOICE_HEADER"
    ws.append(["FIELD", "VALUE"])
    for key, value in header_values.items():
        ws.append([key, value if value is not None else ""])
    lines = wb.create_sheet("INVOICE_ITEMS")
    columns = ["LINE_NO", "DESCRIPTION", "QUANTITY", "UNIT_PRICE_INCL_VAT",
               "UNIT_PRICE_EXCL_VAT", "LINE_NET_AMOUNT", "VAT_RATE_PERCENT",
               "VAT_AMOUNT", "LINE_TOTAL_INCL_VAT", "RAW_LINE"]
    lines.append(columns)
    for index, item in enumerate(items or [], 1):
        item = item if isinstance(item, dict) else {}
        lines.append([item.get("line_number", index), item.get("description", ""),
                      item.get("quantity", ""), item.get("unit_price_incl_vat", ""),
                      item.get("unit_price_excl_vat", ""), item.get("line_net_amount", ""),
                      item.get("vat_rate_percent", ""), item.get("vat_amount", ""),
                      item.get("line_total_incl_vat", ""), item.get("raw_line", "")])
    for sheet in wb.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="8A651B")
            cell.alignment = Alignment(horizontal="center")
        for column in sheet.columns:
            width = min(max(max((len(str(c.value or "")) for c in column), default=10) + 2, 12), 42)
            sheet.column_dimensions[get_column_letter(column[0].column)].width = width
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename or "invoice").stem).strip("._") or "invoice"
    return stream, f"{safe}_review.xlsx"


@app.get("/api/uploads/<intake_id>/excel")
def upload_invoice_excel(intake_id):
    """Download a review workbook for one extracted intake invoice."""
    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT original_filename, processing_status, extraction_result,
                          extraction_method, uploaded_at
                   FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s""", (intake_id,)
            ).fetchone()
        if not row:
            return jsonify({"error": "Uploaded invoice was not found."}), 404
        result = row["extraction_result"] or {}
        if not isinstance(result, dict) or not result.get("fields"):
            return jsonify({"error": "Invoice extraction is not ready yet. Wait for TXT/CSV processing to finish."}), 409
        fields = result.get("fields", {})
        header = {
            "ORIGINAL_FILENAME": row["original_filename"],
            "PROCESSING_STATUS": row["processing_status"],
            "SUPPLIER_NAME": fields.get("supplier_name_candidate"),
            "SUPPLIER_TRN": fields.get("supplier_trn_candidate"),
            "INVOICE_NUMBER": fields.get("invoice_number_candidate"),
            "INVOICE_DATE": fields.get("invoice_date_candidate"),
            "TRANSACTION_DATE": fields.get("transaction_date_candidate"),
            "CURRENCY": fields.get("currency_candidate"),
            "NET_AMOUNT": fields.get("net_amount_candidate"),
            "VAT_RATE_PERCENT": fields.get("vat_rate_percent_candidate"),
            "VAT_AMOUNT": fields.get("vat_amount_candidate"),
            "TOTAL_AMOUNT": fields.get("total_amount_candidate"),
            "EXTRACTION_METHOD": row["extraction_method"] or result.get("method"),
            "FIELD_COVERAGE_PERCENT": result.get("field_coverage_percent"),
        }
        stream, name = _invoice_workbook(row["original_filename"], header, result.get("items", []))
        return send_file(stream, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True, download_name=name)
    except Exception as exc:
        app.logger.exception("Could not build intake invoice workbook %s", intake_id)
        return jsonify({"error": "Could not create invoice Excel review file", "detail": str(exc)}), 503


@app.get("/api/invoices/<invoice_id>/file")
def registered_invoice_file(invoice_id):
    """Open or download the preserved source document for a registered invoice."""
    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT original_filename, mime_type, local_storage_path
                   FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s
                     AND COALESCE(deleted_flag,'N') <> 'X'""", (invoice_id,)
            ).fetchone()
        if not row:
            return jsonify({"error": "Registered invoice was not found."}), 404
        path = Path(row["local_storage_path"]).resolve()
        root = settings.UPLOAD_DIR.resolve()
        if root not in path.parents or not path.is_file():
            return jsonify({"error": "Original invoice PDF is unavailable."}), 404
        return _send_invoice_document(
            path, row["original_filename"], row["mime_type"],
            download=request.args.get("download") == "1",
        )
    except Exception as exc:
        app.logger.exception("Could not open registered invoice file %s", invoice_id)
        return jsonify({"error": "Could not open original invoice", "detail": str(exc)}), 503


@app.get("/api/invoices/<invoice_id>/excel")
def registered_invoice_excel(invoice_id):
    """Download an Excel review workbook for a saved AP invoice."""
    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT invoice_id, supplier_name, supplier_trn, invoice_number, invoice_date,
                          transaction_date, currency, subtotal, vat_amount, total_amount,
                          original_filename, processing_status
                   FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s
                     AND COALESCE(deleted_flag,'N') <> 'X'""", (invoice_id,)
            ).fetchone()
            if not row:
                return jsonify({"error": "Registered invoice was not found."}), 404
            item_rows = conn.execute(
                """SELECT item_description AS description, quantity, unit_price,
                          vat_rate AS vat_rate_percent, vat_amount,
                          line_total AS line_total_incl_vat
                   FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s ORDER BY created_at, invoice_item_id""",
                (invoice_id,)
            ).fetchall()
        header = {
            "INVOICE_ID": str(row["invoice_id"]), "SUPPLIER_NAME": row["supplier_name"],
            "SUPPLIER_TRN": row["supplier_trn"], "INVOICE_NUMBER": row["invoice_number"],
            "INVOICE_DATE": row["invoice_date"], "TRANSACTION_DATE": row["transaction_date"],
            "CURRENCY": row["currency"], "NET_AMOUNT": row["subtotal"],
            "VAT_AMOUNT": row["vat_amount"], "TOTAL_AMOUNT": row["total_amount"],
            "ORIGINAL_FILENAME": row["original_filename"], "PROCESSING_STATUS": row["processing_status"],
        }
        stream, name = _invoice_workbook(row["original_filename"], header, [dict(x) for x in item_rows])
        return send_file(stream, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True, download_name=name)
    except Exception as exc:
        app.logger.exception("Could not build registered invoice workbook %s", invoice_id)
        return jsonify({"error": "Could not create invoice Excel review file", "detail": str(exc)}), 503


@app.get("/api/batches/<batch_id>/csv/<kind>")
def download_batch_csv(batch_id, kind):
    """Export all extracted header or item records in one timestamped batch."""
    if kind not in {"headers", "items", "totals"}:
        return jsonify({"error":"CSV type must be headers, items, or totals."}), 404
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT intake_id, original_filename, processing_status,
                      extraction_method, extraction_result
               FROM public.AP_UPLOAD_INTAKE_QUEUE
               WHERE batch_id=%s AND processing_status <> 'CLEARED'
               ORDER BY uploaded_at, intake_id""",
            (batch_id,),
        ).fetchall()
    if not rows:
        return jsonify({"error":"No records found for this upload batch."}), 404
    waiting_txt = [r for r in rows if r["processing_status"] in {"PENDING_AGENT", "PROCESSING", "TEXT_READY"}]
    waiting_csv = [r for r in rows if r["processing_status"] == "CSV_PROCESSING"]
    if waiting_txt:
        return jsonify({"error":"The batch must finish converting every original document to TXT before CSV export is available."}), 409
    if waiting_csv:
        return jsonify({"error":"The backend is still converting the batch TXT files into CSV records."}), 409

    output = io.StringIO(newline="")
    if kind == "totals":
        # Build one summary row per invoice number using extracted invoice-header totals.
        # Do not sum line items here: header totals are the invoice-level source values.
        grouped = {}
        def amount(value):
            if value is None or str(value).strip() == "":
                return None
            try:
                return Decimal(str(value).replace(",", "").strip())
            except (InvalidOperation, ValueError):
                return None

        for row in rows:
            result = row["extraction_result"] or {}
            fields = result.get("fields", {}) if isinstance(result, dict) else {}
            invoice_no = str(fields.get("invoice_number_candidate") or "").strip()
            if not invoice_no:
                # Keep unidentified invoices separate rather than combining unrelated documents.
                invoice_no = f"PENDING - {row['original_filename']}"
            entry = grouped.setdefault(invoice_no, {
                "invoice_number": invoice_no, "supplier_names": set(), "supplier_trns": set(),
                "invoice_dates": set(), "currencies": set(), "source_files": [],
                "net_amount": Decimal("0"), "vat_amount": Decimal("0"),
                "total_amount": Decimal("0"), "net_count": 0, "vat_count": 0, "total_count": 0,
            })
            for field, key in (("supplier_name_candidate", "supplier_names"),
                               ("supplier_trn_candidate", "supplier_trns"),
                               ("invoice_date_candidate", "invoice_dates"),
                               ("currency_candidate", "currencies")):
                value = str(fields.get(field) or "").strip()
                if value:
                    entry[key].add(value)
            entry["source_files"].append(row["original_filename"])
            for field, target, count_key in (("net_amount_candidate", "net_amount", "net_count"),
                                              ("vat_amount_candidate", "vat_amount", "vat_count"),
                                              ("total_amount_candidate", "total_amount", "total_count")):
                value = amount(fields.get(field))
                if value is not None:
                    entry[target] += value
                    entry[count_key] += 1

        columns = ["invoice_number", "supplier_name", "supplier_trn", "transaction_date", "invoice_date", "currency",
                   "net_amount", "vat_amount", "total_amount", "source_file_count", "source_files"]
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        for invoice_no in sorted(grouped):
            entry = grouped[invoice_no]
            def one_or_multiple(values):
                values = sorted(values)
                return values[0] if len(values) == 1 else ("MULTIPLE" if values else "")
            writer.writerow({
                "invoice_number": invoice_no,
                "supplier_name": one_or_multiple(entry["supplier_names"]),
                "supplier_trn": one_or_multiple(entry["supplier_trns"]),
                "invoice_date": one_or_multiple(entry["invoice_dates"]),
                "transaction_date": one_or_multiple(entry["invoice_dates"]),
                "currency": one_or_multiple(entry["currencies"]),
                "net_amount": f"{entry['net_amount']:.2f}" if entry["net_count"] else "",
                "vat_amount": f"{entry['vat_amount']:.2f}" if entry["vat_count"] else "",
                "total_amount": f"{entry['total_amount']:.2f}" if entry["total_count"] else "",
                "source_file_count": len(entry["source_files"]),
                "source_files": " | ".join(entry["source_files"]),
            })
        filename = f"{batch_id}_invoice_totals_by_invoice_number.csv"
    elif kind == "headers":
        columns = ["batch_id","intake_id","original_filename","processing_status",
                   "supplier_name","supplier_trn","invoice_number","invoice_date",
                   "transaction_date","currency","net_amount","vat_rate_percent","vat_amount","total_amount",
                   "extraction_method","field_coverage_percent"]
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            result = row["extraction_result"] or {}
            fields = result.get("fields", {}) if isinstance(result, dict) else {}
            writer.writerow({
                "batch_id":batch_id, "intake_id":str(row["intake_id"]),
                "original_filename":row["original_filename"], "processing_status":row["processing_status"],
                "supplier_name":fields.get("supplier_name_candidate",""),
                "supplier_trn":fields.get("supplier_trn_candidate",""),
                "invoice_number":fields.get("invoice_number_candidate",""),
                "invoice_date":fields.get("invoice_date_candidate",""),
                "transaction_date":fields.get("transaction_date_candidate") or fields.get("invoice_date_candidate",""),
                "currency":fields.get("currency_candidate",""),
                "net_amount":fields.get("net_amount_candidate",""),
                "vat_rate_percent":fields.get("vat_rate_percent_candidate",""),
                "vat_amount":fields.get("vat_amount_candidate",""),
                "total_amount":fields.get("total_amount_candidate",""),
                "extraction_method":row["extraction_method"] or "",
                "field_coverage_percent":result.get("field_coverage_percent","") if isinstance(result,dict) else "",
            })
        filename = f"{batch_id}_invoice_headers.csv"
    else:
        columns = ["batch_id","intake_id","original_filename","line_number","description",
                   "quantity","unit_price_incl_vat","unit_price_excl_vat","line_net_amount",
                   "vat_rate_percent","vat_amount","line_total_incl_vat","raw_line"]
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            result = row["extraction_result"] or {}
            items = result.get("items", []) if isinstance(result,dict) else []
            for index, item in enumerate(items, 1):
                writer.writerow({"batch_id":batch_id, "intake_id":str(row["intake_id"]),
                    "original_filename":row["original_filename"], "line_number":index, **item})
        filename = f"{batch_id}_invoice_items.csv"
    return Response("\\ufeff" + output.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition":f'attachment; filename="{filename}"'})


@app.get("/api/batches/<batch_id>/excel/<kind>")
def download_batch_accounting_excel(batch_id, kind):
    """Download persisted invoice totals or input VAT workbook for a batch."""
    if kind not in {"total_amt", "input_vat"}:
        return jsonify({"error": "Excel export must be total_amt or input_vat."}), 404
    try:
        with get_connection() as conn:
            workbook = (build_total_amt_workbook(conn, batch_id) if kind == "total_amt"
                        else build_input_vat_workbook(conn, batch_id))
        filename = "TOTAL_AMT.xlsx" if kind == "total_amt" else "INPUT_VAT.xlsx"
        return send_file(workbook, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                         as_attachment=True, download_name=filename)
    except LookupError as exc:
        return jsonify({"error": str(exc)}), 409
    except Exception as exc:
        app.logger.exception("Could not build AP accounting workbook %s for batch %s", kind, batch_id)
        return jsonify({"error": "Could not build accounting workbook", "detail": str(exc)}), 503


@app.get("/api/uploads/<intake_id>/artifact/<kind>")
def upload_artifact(intake_id, kind):
    """Download generated TXT or CSV artifacts for one intake record."""
    try:
        paths = artifact_paths(intake_id)
        key_map = {"text": "text", "header-csv": "header_csv", "items-csv": "items_csv"}
        if kind not in key_map:
            return jsonify({"error": "Unknown extraction artifact."}), 404
        path = paths[key_map[kind]].resolve()
        allowed_root = (settings.DATA_DIR / ("Extracted-Text" if kind == "text" else "Extracted-CSV")).resolve()
        if allowed_root not in path.parents or not path.is_file():
            return jsonify({"error": "Extraction artifact is not available yet."}), 404
        suffix = ".txt" if kind == "text" else ".csv"
        download_name = f"{intake_id}_{kind.replace('-', '_')}{suffix}"
        return send_file(path, mimetype="text/plain; charset=utf-8" if kind == "text" else "text/csv; charset=utf-8",
                         as_attachment=True, download_name=download_name, conditional=True)
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid upload reference."}), 400
    except Exception as exc:
        app.logger.exception("Could not download extraction artifact")
        return jsonify({"error": "Could not download extraction artifact", "detail": str(exc)}), 503


@app.get("/api/system/build")
def system_build():
    """Identify the exact backend module serving this dashboard."""
    return jsonify({
        "build": "SEQ183_TXT_EXCEL_CSV_SQL_RECONCILIATION",
        "backend_file": str(Path(__file__).resolve()),
        "project_root": str(Path(__file__).resolve().parents[1]),
        "approval_source_sha256": __import__("hashlib").sha256(Path(__file__).with_name("ap_review.py").read_bytes()).hexdigest(),
        "chart_source_sha256": __import__("hashlib").sha256(Path(__file__).with_name("ap_repositories.py").read_bytes()).hexdigest(),
        "frontend_sha256": __import__("hashlib").sha256((Path(__file__).resolve().parents[1] / "frontend" / "index.html").read_bytes()).hexdigest(),
    })


@app.get("/api/uploads")
def uploads():
    try:
        response = jsonify({"items":list_upload_intake(request.args.get("limit", 50, type=int))})
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response
    except Exception as exc:
        return jsonify({"error":"Could not read upload intake queue", "detail":str(exc)}), 503

@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error":f"File exceeds the {settings.MAX_UPLOAD_MB} MB upload limit."}), 413

@app.get("/api/catalog/products")
def catalog_products():
    try:
        items = search_product_catalog(query=request.args.get("q", "").strip(),
                                       barcode=request.args.get("barcode", "").strip(),
                                       limit=request.args.get("limit", 30, type=int))
        return jsonify({"items":items, "catalog":"ap_catalog.AP_PRODUCT_RESEARCH_CATALOG"})
    except Exception as exc:
        return jsonify({"error":"Could not search product research catalog", "detail":str(exc)}), 503

@app.post("/api/catalog/products")
def catalog_add_product():
    data = request.get_json(silent=True) or {}
    product_name = str(data.get("product_name", "")).strip()
    if not product_name:
        return jsonify({"error":"product_name is required."}), 400
    try:
        item = add_catalog_product(data | {"product_name":product_name})
        return jsonify({"message":"Product research result saved separately in the reusable catalog with PENDING approval.",
                        "item":item}), 201
    except Exception as exc:
        return jsonify({"error":"Could not save catalog product", "detail":str(exc)}), 503


if __name__ == "__main__":
    # Desktop mode: preserve the existing OCR worker startup and Flask launch.
    # Render/Gunicorn imports this module and starts the web server itself;
    # run the OCR worker as a separate Render Background Worker service.
    start_worker()
    app.run(
        host=os.getenv("HOST", settings.HOST),
        port=int(os.getenv("PORT", str(settings.PORT))),
        debug=False,
    )
