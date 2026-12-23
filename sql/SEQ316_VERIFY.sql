-- Read-only verification after SEQ316 installation
SELECT 'SUPPLIER_SUBSIDIARY_LEDGER' AS object_name, COUNT(*) AS row_count
FROM public.AP_SUPPLIER_SUBSIDIARY_LEDGER
UNION ALL
SELECT 'EXPENSE_SUBSIDIARY_LEDGER', COUNT(*)
FROM public.AP_EXPENSE_SUBSIDIARY_LEDGER;

SELECT tgname, tgenabled
FROM pg_trigger
WHERE tgrelid='public.ap_journal_headers'::regclass
  AND NOT tgisinternal
ORDER BY tgname;

SELECT company_code, COUNT(*) AS supplier_ledger_rows,
       SUM(invoice_amount_aed) AS invoice_amount_aed
FROM public.AP_SUPPLIER_SUBSIDIARY_LEDGER
GROUP BY company_code ORDER BY company_code;

SELECT company_code, COUNT(*) AS expense_ledger_rows,
       SUM(debit) AS expense_debit_aed, SUM(credit) AS expense_credit_aed
FROM public.AP_EXPENSE_SUBSIDIARY_LEDGER
GROUP BY company_code ORDER BY company_code;
