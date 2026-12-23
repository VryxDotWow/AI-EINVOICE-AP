from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
PARSER = ROOT / "backend" / "ap_document_processor.py"
REPO = (ROOT / "backend" / "ap_repositories.py").read_text(encoding="utf-8")
APP = (ROOT / "backend" / "ap_app.py").read_text(encoding="utf-8")
FRONT = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")

CARREFOUR_TXT = """Tax Credit Note No.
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
    spec = importlib.util.spec_from_file_location("ap_document_processor_seq147_test", PARSER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_credit_note_number_is_extracted_from_its_own_label():
    fields = _parser().extract_invoice_fields(CARREFOUR_TXT)
    assert fields["document_type_candidate"] == "TAX_CREDIT_NOTE"
    assert fields["invoice_number_candidate"] == "6006280000062605251539"
    assert fields["additional_reference_number_candidate"] == "6006200104142605251535"
    assert fields["net_amount_candidate"] == -31.43
    assert fields["vat_amount_candidate"] == -1.57
    assert fields["total_amount_candidate"] == -33.0


def test_pending_recovery_updates_only_extraction_result_fields():
    recovery = REPO[REPO.index("def recover_missing_pending_credit_note_numbers"):]
    assert "UPDATE public.AP_UPLOAD_INTAKE_QUEUE" in recovery
    assert "SET extraction_result=jsonb_set" in recovery
    assert "'{fields}'" in recovery
    assert '"invoice_number_candidate": credit_note_number' in recovery
    assert "processing_status NOT IN ('CLEARED','DELETED','COMPLETED')" in recovery
    assert "UPDATE public.AP_INVOICE_SUMMARY" not in recovery


def test_endpoint_is_triggered_before_recent_invoice_queue_fetch():
    assert '@app.post("/api/uploads/recover-missing-credit-note-numbers")' in APP
    pos_recovery = FRONT.index("recover-missing-credit-note-numbers")
    pos_fetch = FRONT.index("api('/api/uploads?limit=100')", FRONT.index("async function loadRecentInvoices"))
    assert pos_recovery < pos_fetch


def test_existing_reference_and_return_recovery_remain_in_place():
    assert "recover-missing-credit-note-references" in FRONT
    assert "additional_reference_number_candidate" in FRONT
    assert "isReturn?'—':amountLabel(netValue)" in FRONT
    assert "isReturn?amountLabel(netValue):'—'" in FRONT
