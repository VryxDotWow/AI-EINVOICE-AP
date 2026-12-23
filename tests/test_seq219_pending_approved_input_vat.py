from pathlib import Path


def test_financial_charts_return_pending_and_approved_input_vat_separately():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    assert 'values["approved_input_vat"] = float(values["invoice_vat"] or 0)' in source
    assert 'values["pending_input_vat"] = float(pending_totals["pending_invoice_vat"] or 0)' in source
    assert 'values["invoice_vat"] = values["approved_input_vat"] + values["pending_input_vat"]' in source


def test_dashboard_vat_chart_uses_pending_and_approved_input_vat():
    source = Path("frontend/index.html").read_text(encoding="utf-8")
    assert "Pending Input VAT vs Approved Input VAT" in source
    assert "{label:'Pending Input VAT',value:d.pending_input_vat}" in source
    assert "{label:'Approved Input VAT',value:d.approved_input_vat}" in source
