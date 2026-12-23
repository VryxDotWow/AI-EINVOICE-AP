from decimal import Decimal
from backend.ap_payment_terms_engine import parse_payment_terms, calculate_invoice_discount, calculate_early_discount, calculate_discount

def test_invoice_discount_percentage():
    r=calculate_invoice_discount('6000','PERCENTAGE','5')
    assert r['discount_amount']=='300.00' and r['discounted_taxable_amount']=='5700.00'

def test_invoice_discount_fixed():
    r=calculate_invoice_discount('6000','FIXED','125')
    assert r['discount_amount']=='125.00'

def test_early_discount_basis_after_invoice_discount():
    r=calculate_early_discount('6000','300','PERCENTAGE','2')
    assert r['discount_amount']=='114.00'

def test_terms_net_30():
    p=parse_payment_terms('NET 30')
    assert p['recognized'] and p['net_days']==30
    c=calculate_discount('6000','300','NET 30','2026-07-01')
    assert c['final_due_date']=='2026-07-31'

def test_terms_two_ten_net_thirty():
    p=parse_payment_terms('2/10, NET 30')
    assert p['discount_rate']==Decimal('2') and p['discount_days']==10 and p['net_days']==30
