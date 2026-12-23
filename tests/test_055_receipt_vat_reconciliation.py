from backend.ap_vat_reconciliation import reconcile_invoice_fields


def test_lulu_uses_explicit_five_percent_rate_and_gross_not_cash_tender():
    fields = {
        'net_amount_candidate': 20.00,
        'vat_amount_candidate': 57.00,
        'total_amount_candidate': 9.75,
        'vat_rate_percent_candidate': 5,
        'payment_method_text_candidate': 'CASH 10.00 CHANGE 0.25',
    }
    fixed = reconcile_invoice_fields(fields)
    assert fixed['net_amount_candidate'] == 9.29
    assert fixed['vat_amount_candidate'] == 0.46
    assert fixed['total_amount_candidate'] == 9.75


def test_no_rate_does_not_guess_vat():
    fields = {'net_amount_candidate': 20, 'vat_amount_candidate': 57, 'total_amount_candidate': 9.75}
    assert reconcile_invoice_fields(fields) == fields


def test_balanced_values_are_preserved():
    fields = {'net_amount_candidate': 9.29, 'vat_amount_candidate': 0.46,
              'total_amount_candidate': 9.75, 'vat_rate_percent_candidate': 5}
    assert reconcile_invoice_fields(fields) == fields
