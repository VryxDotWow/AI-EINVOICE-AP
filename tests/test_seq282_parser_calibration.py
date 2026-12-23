from backend.ap_parser_calibration import calibrate_and_validate, normalize_date


def test_date_normalization_does_not_guess_ambiguous_numeric_date():
    assert normalize_date("14-11-2026") == ("2026-11-14", None)
    assert normalize_date("11/14/2026")[0] is None


def test_amount_reconciliation_passes_lulu_receipt_values():
    fields = {
        "supplier_name_candidate": "Lulu Hypermarket L.L.C.",
        "supplier_trn_candidate": "100228723100003",
        "invoice_number_candidate": "241426",
        "invoice_date_candidate": "14-11-2026",
        "currency_candidate": "AED",
        "net_amount_candidate": 9.29,
        "vat_amount_candidate": 0.46,
        "total_amount_candidate": 9.75,
    }
    result = calibrate_and_validate("reference saved TXT", fields)
    assert result["normalized"]["invoice_date_iso"] == "2026-11-14"
    assert result["validation"]["arithmetic"]["status"] == "PASS"
    assert result["raw_text_preserved"] is True


def test_amount_mismatch_is_flagged_not_corrected():
    fields = {"invoice_date_candidate": "2026-11-14", "currency_candidate": "AED",
              "net_amount_candidate": 9.29, "vat_amount_candidate": 0.46,
              "total_amount_candidate": 10.75}
    result = calibrate_and_validate("raw text", fields)
    assert result["validation"]["arithmetic"]["status"] == "MISMATCH"
    assert fields["total_amount_candidate"] == 10.75
