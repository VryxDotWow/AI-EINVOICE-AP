-- Sequence 124: additive, operator-run migration. This file is NOT executed by the app or patch.
ALTER TABLE public.AP_INVOICE_SUMMARY
  ADD COLUMN IF NOT EXISTS document_type VARCHAR(30) NOT NULL DEFAULT 'INVOICE',
  ADD COLUMN IF NOT EXISTS original_invoice_reference_number VARCHAR(100);
