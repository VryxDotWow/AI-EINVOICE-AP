from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def test_credit_note_header_uses_signed_item_amounts_as_return_values():
    src=(ROOT/"backend/ap_review.py").read_text(encoding="utf-8")
    assert 'document_type == "TAX_CREDIT_NOTE"' in src
    assert 'abs(x["line_net_amount"])' in src
    assert 'abs(x["vat_amount"])' in src
    assert 'abs(x["line_total_incl_vat"])' in src
    assert 'CREDIT NOTE MISMATCH' in src

def test_summary_exposes_uploaded_and_approved_return_totals():
    src=(ROOT/"backend/ap_repositories.py").read_text(encoding="utf-8")
    for key in ['uploaded_invoice_amount','uploaded_return_amount','uploaded_net_amount','approved_invoice_amount','approved_return_amount','approved_net_amount']:
        assert key in src

def test_dashboard_has_two_horizontal_financial_summary_rows_and_activity_button():
    src=(ROOT/"frontend/index.html").read_text(encoding="utf-8")
    assert 'Uploaded Records' in src and 'Approved Records' in src
    assert 'kpiUploadedReturnAmount' in src and 'kpiApprovedReturnAmount' in src
    assert 'Total Amount vs. Total Return Amount' in src
    assert 'viewAgentActivity' in src and 'agentActivityDialog' in src
    assert 'AI Agent Activity</h2><ul' not in src
