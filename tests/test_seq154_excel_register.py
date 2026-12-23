from openpyxl import Workbook, load_workbook
from backend import ap_excel_register as reg


def test_pending_approval_and_delete_update_same_register_row(tmp_path, monkeypatch):
    path = tmp_path / 'AI_AP_Invoice_Register.xlsx'
    wb = Workbook()
    wb.active.title = 'Sheet1'
    wb.save(path)
    monkeypatch.setattr(reg, 'WORKBOOK_PATH', path)

    reg.upsert_pending('intake-1', 'invoice.pdf', '2026-12-03T10:00:00', {
        'supplier_name_candidate': 'Sample Supplier',
        'invoice_number_candidate': 'INV-001',
        'invoice_date_candidate': '2026-12-03',
        'net_amount_candidate': '100.00',
        'vat_amount_candidate': '5.00',
        'total_amount_candidate': '105.00',
        'payment_method_text_candidate': None,
        'payment_category_candidate': 'UNKNOWN',
        'payment_status_candidate': 'NOT_VERIFIED',
        'payment_review_required': True,
    })
    reg.mark_approved('intake-1', 'invoice-1', '2026-12-03T10:05:00', posted=False)
    reg.refresh_views()

    wb = load_workbook(path, data_only=True)
    ws = wb['Registered Invoices']
    assert ws.max_row == 2
    assert ws.cell(2, 1).value == 'intake-1'
    assert ws.cell(2, 2).value == 'invoice-1'
    headers = [cell.value for cell in ws[1]]
    assert ws.cell(2, headers.index('Status') + 1).value == 'APPROVED — NOT POSTED'
    assert headers[-5:] == ['Payment Method', 'Payment Category', 'Payment Status', 'Payment Review Required', 'Transaction Date']
    assert ws.cell(2, headers.index('Payment Method') + 1).value in ('', None)
    assert ws.cell(2, headers.index('Payment Category') + 1).value == 'UNKNOWN'
    assert ws.cell(2, headers.index('Payment Status') + 1).value == 'NOT_VERIFIED'
    assert ws.cell(2, headers.index('Payment Review Required') + 1).value is True
    assert 'Summary Per Invoice' in wb.sheetnames
    assert 'Input VAT' in wb.sheetnames

    removed = reg.remove_invoice(intake_id='intake-1', invoice_id='invoice-1')
    reg.refresh_views()
    wb = load_workbook(path, data_only=True)
    assert removed >= 1
    assert wb['Registered Invoices'].max_row == 1
