-- SEQ369: Activate and approve every existing GL account in the prototype COA.
-- User-authorized prototype configuration. Applies only to AP_GL_ACCOUNT_MASTER.
-- Does not create GL accounts, alter account codes/names/types, or create category mappings.
-- Idempotent: safe to run more than once.

BEGIN;

UPDATE public.AP_GL_ACCOUNT_MASTER
   SET is_active = TRUE,
       approval_status = 'APPROVED',
       approved_by = 'VRYX Administrator - prototype user authorization',
       approved_at = COALESCE(approved_at, NOW()),
       updated_at = NOW()
 WHERE is_active IS DISTINCT FROM TRUE
    OR approval_status IS DISTINCT FROM 'APPROVED'
    OR approved_by IS DISTINCT FROM 'VRYX Administrator - prototype user authorization'
    OR approved_at IS NULL;

DO $$
DECLARE
    v_total INTEGER;
    v_active_approved INTEGER;
BEGIN
    SELECT COUNT(*),
           COUNT(*) FILTER (
               WHERE is_active = TRUE
                 AND approval_status = 'APPROVED'
           )
      INTO v_total, v_active_approved
      FROM public.AP_GL_ACCOUNT_MASTER;

    RAISE NOTICE 'SEQ369: % of % GL accounts are active and approved.', v_active_approved, v_total;

    IF v_total = 0 THEN
        RAISE EXCEPTION 'SEQ369: No GL accounts exist in AP_GL_ACCOUNT_MASTER.';
    END IF;

    IF v_total <> v_active_approved THEN
        RAISE EXCEPTION 'SEQ369: Not all GL accounts were successfully activated and approved.';
    END IF;
END $$;

COMMIT;
