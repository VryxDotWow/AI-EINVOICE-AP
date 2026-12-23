-- SEQ336: additive VRYX AP invoice discount and payment terms foundation.
-- Run only after a verified PostgreSQL backup. No invoice rows are changed.
BEGIN;
CREATE TABLE IF NOT EXISTS public.AP_INVOICE_PAYMENT_TERMS (
 invoice_id uuid PRIMARY KEY REFERENCES public.AP_INVOICE_SUMMARY(invoice_id),
 payment_terms_text text,
 discount_rate numeric(9,4), discount_days integer, net_days integer,
 payment_term_start_date date, discount_expiry_date date, final_due_date date,
 discount_amount numeric(18,2), discount_vat_adjustment numeric(18,2),
 potential_net_settlement numeric(18,2), discount_status varchar(32) DEFAULT 'PENDING_REVIEW',
 payment_method varchar(64), terms_source varchar(24) DEFAULT 'MANUAL',
 terms_confirmed boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.AP_INVOICE_PAYMENT_TERMS
 ADD COLUMN IF NOT EXISTS invoice_discount_type varchar(16) NOT NULL DEFAULT 'NONE',
 ADD COLUMN IF NOT EXISTS invoice_discount_value numeric(18,4) NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS invoice_discount_amount numeric(18,2) NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS invoice_discount_before_vat boolean NOT NULL DEFAULT true,
 ADD COLUMN IF NOT EXISTS discounted_taxable_amount numeric(18,2),
 ADD COLUMN IF NOT EXISTS early_discount_type varchar(16) NOT NULL DEFAULT 'NONE',
 ADD COLUMN IF NOT EXISTS early_discount_value numeric(18,4) NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS early_discount_amount numeric(18,2) NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS early_discount_days integer,
 ADD COLUMN IF NOT EXISTS early_discount_expiry_date date,
 ADD COLUMN IF NOT EXISTS early_discount_status varchar(24) NOT NULL DEFAULT 'NOT_OFFERED',
 ADD COLUMN IF NOT EXISTS payment_terms_type varchar(16) NOT NULL DEFAULT 'UNCONFIRMED',
 ADD COLUMN IF NOT EXISTS payment_terms_days integer,
 ADD COLUMN IF NOT EXISTS terms_confirmed_at timestamptz,
 ADD COLUMN IF NOT EXISTS terms_review_note text,
 ADD COLUMN IF NOT EXISTS discount_confirmed boolean NOT NULL DEFAULT false,
 ADD COLUMN IF NOT EXISTS discount_source varchar(24) NOT NULL DEFAULT 'MANUAL',
 ADD COLUMN IF NOT EXISTS payment_status varchar(20) NOT NULL DEFAULT 'UNPAID',
 ADD COLUMN IF NOT EXISTS paid_amount numeric(18,2) NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS payment_date date,
 ADD COLUMN IF NOT EXISTS payment_reference varchar(160),
 ADD COLUMN IF NOT EXISTS payment_remarks text,
 ADD COLUMN IF NOT EXISTS payment_updated_at timestamptz;
CREATE TABLE IF NOT EXISTS public.AP_INVOICE_PAYMENT_ACTIVITY (
 payment_activity_id bigserial PRIMARY KEY,
 invoice_id uuid NOT NULL REFERENCES public.AP_INVOICE_SUMMARY(invoice_id),
 payment_status varchar(20) NOT NULL,
 paid_amount numeric(18,2) NOT NULL DEFAULT 0,
 payment_date date,
 payment_reference varchar(160),
 payment_remarks text,
 recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_ap_payment_activity_invoice ON public.AP_INVOICE_PAYMENT_ACTIVITY(invoice_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS ix_ap_payment_terms_due ON public.AP_INVOICE_PAYMENT_TERMS(final_due_date);
CREATE INDEX IF NOT EXISTS ix_ap_payment_terms_discount_expiry ON public.AP_INVOICE_PAYMENT_TERMS(early_discount_expiry_date);
COMMIT;
