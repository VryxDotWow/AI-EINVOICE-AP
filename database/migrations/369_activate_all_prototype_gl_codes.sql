-- SEQ369: Activate and approve every existing GL account for prototype use.
-- Explicitly authorized by the user: this is a demonstration/prototype COA.
-- Scope is public.AP_GL_ACCOUNT_MASTER only. No invoice, journal, supplier,
-- VAT, OCR, category mapping, or posting records are changed.
-- Idempotent: safe to run again after review.

BEGIN;

DO $$
DECLARE
    v_activated_count INTEGER := 0;
BEGIN
    UPDATE public.AP_GL_ACCOUNT_MASTER
       SET is_active = TRUE,
           approval_status = 'APPROVED',
           approved_by = 'VRYX Administrator - prototype authorization',
           approved_at = COALESCE(approved_at, NOW()),
           updated_at = NOW()
     WHERE is_active IS DISTINCT FROM TRUE
        OR approval_status IS DISTINCT FROM 'APPROVED';

    GET DIAGNOSTICS v_activated_count = ROW_COUNT;

    RAISE NOTICE
        'SEQ369: Activated and approved all existing GL accounts. Rows changed: %.',
        v_activated_count;
END $$;

COMMIT;
