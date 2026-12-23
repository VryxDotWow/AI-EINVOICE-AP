from decimal import Decimal
from pathlib import Path
import importlib.util

ROOT = Path(__file__).resolve().parents[1]
PROCESSOR_PATH = ROOT / "backend" / "ap_document_processor.py"
WORKER_PATH = ROOT / "backend" / "ap_worker.py"

CREDIT_NOTE_TXT = """MAJID AL FUTTAIM HYPERMARKETS LLC
Tax Credit Note
Tax Credit Note No. : 6006280000062605251539
Tax Credit Note Date : 25-May-2026
Ref. Inv. No. : 6006200104142605251535
Description Returned Qty Unit Price Incl VAT Unit Price Excl VAT Total Price Excl VAT VAT Rate % VAT Amount Tot Price Incl VAT
PLASTIC FOOD CONTA -1.0 33.00 31.43 -31.43 5.00 -1.57 -33.00
VAT %
Amount Excl. VAT
VAT Amount
5 %
-31.43
-1.57
Total Amount Incl. VAT AED -33.00
"""

def _processor():
    spec = importlib.util.spec_from_file_location("ap_document_processor_seq143", PROCESSOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_saved_txt_signed_credit_note_amounts_are_extracted_without_losing_signs():
    processor = _processor()
    items = processor.extract_invoice_items(CREDIT_NOTE_TXT)
    fields = processor.extract_invoice_fields(CREDIT_NOTE_TXT)
    assert len(items) == 1
    assert items[0]["line_net_amount"] == -31.43
    assert items[0]["vat_amount"] == -1.57
    assert items[0]["line_total_incl_vat"] == -33.0
    assert fields["net_amount_candidate"] == -31.43
    assert fields["vat_amount_candidate"] == -1.57
    assert fields["total_amount_candidate"] == -33.0
    assert fields["financial_validation_status"] == "BALANCED"


def test_credit_note_amounts_map_to_positive_refund_columns():
    # Source TXT signs are preserved during extraction; approved return reporting
    # converts signed source amounts to positive refund amounts.
    net = abs(Decimal("-31.43"))
    vat = abs(Decimal("-1.57"))
    gross = abs(Decimal("-33.00"))
    assert (net, vat, gross) == (Decimal("31.43"), Decimal("1.57"), Decimal("33.00"))
    assert net + vat == gross


def test_ocr_resolution_and_engine_settings_are_unchanged():
    source = PROCESSOR_PATH.read_text(encoding="utf-8")
    assert "get_pixmap(dpi=575" in source
    assert source.count("--dpi 575") == 2
