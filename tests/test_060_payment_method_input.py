from pathlib import Path


def test_review_form_contains_card_ranges_and_separate_debit_credit_choice():
    html = Path("frontend/index.html").read_text(encoding="utf-8")
    assert "['CASH','Cash'],['DEBIT CARD','Debit Card'],['CREDIT CARD','Credit Card']" in html
    assert "bin>=400000&&bin<=499999" in html
    assert "bin>=510000&&bin<=559999" in html
    assert "bin>=222100&&bin<=272099" in html
    assert "type='password'" in html
    assert "payload.payment_method_text=detectedNetwork+' '+selectedMethod" in html
    assert "payload.payment_category=selectedMethod==='DEBIT CARD'?'Cash in Bank':'Credit Card'" in html


def test_approval_persists_user_selected_payment_method_not_full_card_number():
    source = Path("backend/ap_review.py").read_text(encoding="utf-8")
    assert 'fields.get("payment_method_text")' in source
    assert 'fields.get("payment_category")' in source
    assert "payment_method_text,payment_category" in source
    assert "card_number" not in source.lower()
