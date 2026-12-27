-- SEQ367: User-authorized activation and approval of General Expense GL mapping.
-- Explicitly approves existing GL 6000-020 and maps General Expense to it.
-- Additive and idempotent. Does not alter OCR, VAT, invoice data, or journal posting logic.

BEGIN;

DO $$
DECLARE
    v_category_id UUID;
    v_account_code VARCHAR(40);
BEGIN
    SELECT expense_category_id
      INTO v_category_id
      FROM public.AP_EXPENSE_CATEGORY_MASTER
     WHERE lower(trim(category_name)) = 'general expense'
       AND is_active = TRUE
     ORDER BY expense_category_id
     LIMIT 1;

    IF v_category_id IS NULL THEN
        RAISE EXCEPTION 'SEQ367: Active General Expense category was not found.';
    END IF;

    -- Activate and approve the existing COA account as expressly authorized.
    UPDATE public.AP_GL_ACCOUNT_MASTER
       SET is_active = TRUE,
           approval_status = 'APPROVED',
           approved_by = 'VRYX Administrator - user authorized',
           approved_at = COALESCE(approved_at, NOW()),
           updated_at = NOW()
     WHERE account_code = '6000-020'
       AND account_name = 'General Administrative Expenses'
       AND account_type = 'EXPENSE';

    SELECT account_code
      INTO v_account_code
      FROM public.AP_GL_ACCOUNT_MASTER
     WHERE account_code = '6000-020'
       AND account_name = 'General Administrative Expenses'
       AND account_type = 'EXPENSE'
       AND is_active = TRUE
       AND approval_status = 'APPROVED'
     LIMIT 1;

    IF v_account_code IS NULL THEN
        RAISE EXCEPTION 'SEQ367: Existing GL account 6000-020 was not found or could not be approved.';
    END IF;

    -- Ensure the explicitly authorized account is the sole active approved
    -- mapping for General Expense, respecting the partial unique index.
    UPDATE public.AP_EXPENSE_CATEGORY_GL_MAP
       SET approval_status = 'STANDBY',
           is_active = FALSE
     WHERE expense_category_id = v_category_id
       AND is_active = TRUE
       AND approval_status = 'APPROVED'
       AND account_code <> v_account_code;

    UPDATE public.AP_EXPENSE_CATEGORY_GL_MAP
       SET approval_status = 'APPROVED',
           is_active = TRUE,
           approved_by = 'VRYX Administrator - user authorized',
           approved_at = NOW()
     WHERE expense_category_id = v_category_id
       AND account_code = v_account_code;

    IF NOT FOUND THEN
        INSERT INTO public.AP_EXPENSE_CATEGORY_GL_MAP
            (expense_category_id, account_code, approval_status, is_active,
             approved_by, approved_at)
        VALUES
            (v_category_id, v_account_code, 'APPROVED', TRUE,
             'VRYX Administrator - user authorized', NOW());
    END IF;

    RAISE NOTICE 'SEQ367: General Expense approved and mapped to GL 6000-020.';
END $$;

COMMIT;
