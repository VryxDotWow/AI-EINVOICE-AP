from decimal import Decimal

TOLERANCE = Decimal("0.01")

def reconcile(net, vat, total):
    return abs((Decimal(str(net)) + Decimal(str(vat))) - Decimal(str(total))) <= TOLERANCE

def test_balanced_invoice():
    assert reconcile("46.57", "2.33", "48.90")

def test_one_cent_rounding_tolerance():
    assert reconcile("46.57", "2.33", "48.91")

def test_material_mismatch_rejected():
    assert not reconcile("0", "57.00", "9.75")

def test_example_invoice_balanced():
    assert reconcile("16.90", "0.85", "17.75")
