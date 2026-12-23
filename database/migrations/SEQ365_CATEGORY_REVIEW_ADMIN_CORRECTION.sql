-- SEQ365: Admin-authorized AP expense-category correction and audit trail.
-- Additive only. Does not alter OCR, invoice totals, GL accounts, JV/JE, or posting.
BEGIN;

CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_CATEGORY_CORRECTION_AUDIT (
    correction_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    intake_id UUID NOT NULL
      REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id)
      ON UPDATE RESTRICT ON DELETE CASCADE,
    line_number INTEGER NOT NULL,
    item_description TEXT NOT NULL,
    old_expense_category_id UUID
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    old_category_label VARCHAR(120),
    new_expense_category_id UUID NOT NULL
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    new_category_label VARCHAR(120) NOT NULL,
    reason TEXT NOT NULL DEFAULT 'Administrator category correction',
    authorized_by VARCHAR(160) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ap_exp_cat_correction_intake
  ON public.AP_EXPENSE_CATEGORY_CORRECTION_AUDIT(intake_id, line_number, created_at DESC);

COMMENT ON TABLE public.AP_EXPENSE_CATEGORY_CORRECTION_AUDIT IS
  'Audit trail for administrator-authorized corrections to AP invoice intake expense categories.';

COMMIT;
