from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "backend" / "ap_document_processor.py"
REPO = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
APP = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
FRONT = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
REVIEW = (ROOT / "backend" / "ap_review.py").read_text(encoding="utf-8")

CARREFOUR_TXT = """Majid Al Futtaim Hypermarkets LLC
Tax Credit Noteﺍﺷﻌﺎﺭ ﺩﺍﺋﻦ
Tax Credit Note No.
Order Date
Tax Credit Note Date
Ref. Inv No.
Reason
: 6006280000062605251539
: 25-May-2026
: 25-May-2026
: 6006200104142605251535
: Customer Request
PLASTIC FOOD CONTA
-1.0
33.00
31.43
-31.43
5.00
-1.57
-33.00
"""

def _parser():
    spec = importlib.util.spec_from_file_location("ap_document_processor_seq145_test", PARSER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_actual_carrefour_txt_extracts_credit_note_and_original_invoice_reference():
    fields = _parser().extract_invoice_fields(CARREFOUR_TXT)
    assert fields["document_type_candidate"] == "TAX_CREDIT_NOTE"
    assert fields["additional_reference_number_candidate"] == "6006200104142605251535"
    assert fields["net_amount_candidate"] == -31.43
    assert fields["vat_amount_candidate"] == -1.57
    assert fields["total_amount_candidate"] == -33.0


def test_recovery_updates_only_approval_audit_reference_metadata():
    recovery = REPO[REPO.index("def recover_missing_credit_note_references"):]
    assert "recover_missing_credit_note_references" in recovery
    assert "COALESCE(event_details,'{}'::jsonb) || %s::jsonb" in recovery
    assert 'updates["document_type"] = "TAX_CREDIT_NOTE"' in recovery
    assert "credit_note_number != registered_number" in recovery
    assert "UPDATE public.AP_INVOICE_SUMMARY" not in recovery


def test_recovery_endpoint_is_called_before_recent_invoice_fetch():
    assert '@app.post("/api/invoices/recover-missing-credit-note-references")' in APP
    pos_recovery = FRONT.index("recover-missing-credit-note-references")
    pos_fetch = FRONT.index("api('/api/invoices?limit=50')", FRONT.index("async function loadRecentInvoices"))
    assert pos_recovery < pos_fetch


def test_review_form_and_approval_save_the_reference():
    assert "additional_reference_number_candidate" in FRONT
    assert "String(f.document_type_candidate||f.document_type||'').toUpperCase()==='TAX_CREDIT_NOTE'" in FRONT
    assert "['additional_reference_number','Addl. Ref. No. (Original Invoice)'" in FRONT
    assert "'additional_reference_number',%s" in REVIEW
