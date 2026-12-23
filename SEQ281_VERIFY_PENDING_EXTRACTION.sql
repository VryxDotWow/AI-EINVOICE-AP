-- Sequence 281: read-only verification of saved TXT candidates and accounting tables.
-- Run in the existing AP database. This script performs SELECTs only.
SELECT
    q.intake_id,
    q.original_filename,
    q.processing_status,
    q.extraction_method,
    q.extraction_result #>> '{fields,supplier_name_candidate}' AS parsed_supplier,
    q.extraction_result #>> '{fields,invoice_number_candidate}' AS parsed_invoice_number,
    q.extraction_result #>> '{fields,net_amount_candidate}' AS parsed_net,
    q.extraction_result #>> '{fields,vat_amount_candidate}' AS parsed_vat,
    q.extraction_result #>> '{fields,total_amount_candidate}' AS parsed_total,
    t.supplier_name AS accounting_supplier,
    t.net_amount AS accounting_net,
    t.vat_amount AS accounting_vat,
    t.total_amount AS accounting_total,
    t.extraction_status AS accounting_extraction_status
FROM public.AP_UPLOAD_INTAKE_QUEUE q
LEFT JOIN public.AP_INVOICE_TOTAL_AMT t ON t.intake_id = q.intake_id
WHERE q.original_filename ILIKE '%1006%'
   OR q.original_filename ILIKE '%1007%'
ORDER BY q.updated_at DESC;

SELECT
    intake_id, original_filename, supplier_name, invoice_number,
    taxable_amount, vat_rate_percent, vat_amount, total_amount,
    extraction_status
FROM public.AP_INPUT_VAT
WHERE original_filename ILIKE '%1006%'
   OR original_filename ILIKE '%1007%'
ORDER BY intake_id, vat_rate_percent;
