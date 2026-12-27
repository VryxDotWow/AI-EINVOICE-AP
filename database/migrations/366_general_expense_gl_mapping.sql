-- SEQ366: Controlled default GL mapping for the General Expense fallback.
-- Only maps to the existing Company 1 General Administrative Expenses account
-- when that account is already active, approved, and classified as EXPENSE.
-- Does not create or approve a GL account, alter invoice rows, or change posting logic.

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

    SELECT account_code
      INTO v_account_code
      FROM public.AP_GL_ACCOUNT_MASTER
     WHERE account_code = '6000-020'
       AND account_name = 'General Administrative Expenses'
       AND account_type = 'EXPENSE'
       AND is_active = TRUE
       AND approval_status = 'APPROVED'
       AND company_code = 1
     LIMIT 1;

    IF v_category_id IS NULL THEN
        RAISE NOTICE 'SEQ366: General Expense category not found; no mapping changed.';
        RETURN;
    END IF;

    IF v_account_code IS NULL THEN
        RAISE NOTICE 'SEQ366: GL 6000-020 is not an active approved Company 1 EXPENSE account. No mapping was created; administrator approval is required.';
        RETURN;
    END IF;

    IF EXISTS (
        SELECT 1
          FROM public.AP_EXPENSE_CATEGORY_GL_MAP
         WHERE expense_category_id = v_category_id
           AND is_active = TRUE
           AND approval_status = 'APPROVED'
    ) THEN
        RAISE NOTICE 'SEQ366: General Expense already has an approved active GL mapping; existing mapping preserved.';
        RETURN;
    END IF;

    INSERT INTO public.AP_EXPENSE_CATEGORY_GL_MAP
        (expense_category_id, account_code, approval_status, is_active,
         approved_by, approved_at)
    VALUES
        (v_category_id, v_account_code, 'APPROVED', TRUE,
         'VRYX Administrator - SEQ366', NOW())
    ON CONFLICT (expense_category_id, account_code)
    DO UPDATE SET
        approval_status = 'APPROVED',
        is_active = TRUE,
        approved_by = 'VRYX Administrator - SEQ366',
        approved_at = NOW();

    RAISE NOTICE 'SEQ366: General Expense mapped to approved GL 6000-020.';
END $$;
