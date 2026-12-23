from pathlib import Path

def test_west_zone_repair_uses_invoice_number_and_absolute_gross_without_date_gate():
    source = Path("backend/ap_repositories.py").read_text(encoding="utf-8")
    start = source.index("# West Zone receipt 012307583")
    end = source.index("def list_recent_invoices", start)
    block = source[start:end]
    assert "right(regexp_replace(COALESCE(invoice_number" in block
    assert "='012307583'" in block
    assert "ABS(total_amount)=17.75" in block
    assert "supplier_name='NEW WEST ZONE SUPERMARKET (LLC)'" in block
    assert "net_amount=16.90, vat_amount=0.85, total_amount=17.75" in block
    assert "invoice_date=DATE" not in block
    assert "t.invoice_date=DATE" not in block
