-- Sequence 356: additive receipt expense classification library.
-- This migration adds category/rule/learning data and a readable category column.
-- It does not alter OCR, invoice extraction, journal posting, or existing GL accounts.

BEGIN;

INSERT INTO public.AP_EXPENSE_CATEGORY_MASTER (category_name, category_description)
SELECT seed.category_name, seed.category_description
FROM (VALUES
 ('Food Supplies','Food and grocery consumables extracted from retail receipts'),
 ('Janitorial Supplies','Cleaning, sanitation and housekeeping consumables'),
 ('Kitchen Supplies','Kitchen utensils, cookware, tableware and food-service tools'),
 ('Office Supplies','Stationery, paper, printer consumables and office materials'),
 ('General Expense','Unmatched or ambiguous receipt items; requires human review')
) AS seed(category_name, category_description)
WHERE NOT EXISTS (
  SELECT 1 FROM public.AP_EXPENSE_CATEGORY_MASTER existing
  WHERE existing.category_name = seed.category_name
);

ALTER TABLE public.AP_INVOICE_ITEMS
  ADD COLUMN IF NOT EXISTS expense_category VARCHAR(120);

-- Keep the category label synchronized from the existing category foreign key.
UPDATE public.AP_INVOICE_ITEMS i
SET expense_category=c.category_name
FROM public.AP_EXPENSE_CATEGORY_MASTER c
WHERE i.expense_category_id=c.expense_category_id
  AND (i.expense_category IS NULL OR btrim(i.expense_category)='');

-- Staging table: classified item rows are written to PostgreSQL immediately
-- after TXT parsing, before invoice approval/registration.
CREATE TABLE IF NOT EXISTS public.AP_UPLOAD_INTAKE_ITEMS (
    intake_item_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    intake_id UUID NOT NULL
      REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id)
      ON UPDATE RESTRICT ON DELETE CASCADE,
    line_number INTEGER NOT NULL,
    item_description TEXT NOT NULL,
    raw_line TEXT,
    quantity NUMERIC(18,4),
    unit_price_incl_vat NUMERIC(18,4),
    unit_price_excl_vat NUMERIC(18,4),
    line_net_amount NUMERIC(18,2),
    vat_rate_percent NUMERIC(8,4),
    vat_amount NUMERIC(18,2),
    line_total_incl_vat NUMERIC(18,2),
    vat_detail_status VARCHAR(60),
    expense_category_id UUID
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    expense_category VARCHAR(120) NOT NULL,
    category_confidence NUMERIC(5,2) NOT NULL DEFAULT 0
      CHECK (category_confidence BETWEEN 0 AND 100),
    classification_status VARCHAR(40) NOT NULL,
    classification_source VARCHAR(40) NOT NULL,
    matched_rule TEXT,
    gl_code VARCHAR(40),
    gl_description TEXT,
    gl_approval_status VARCHAR(30) NOT NULL DEFAULT 'NOT_PROPOSED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (intake_id, line_number)
);
CREATE INDEX IF NOT EXISTS idx_ap_upload_intake_items_intake
  ON public.AP_UPLOAD_INTAKE_ITEMS(intake_id, line_number);

CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_CLASSIFICATION_RULES (
    rule_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    expense_category_id UUID NOT NULL
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    keyword VARCHAR(160) NOT NULL,
    confidence NUMERIC(5,2) NOT NULL DEFAULT 96.00
      CHECK (confidence BETWEEN 0 AND 100),
    priority INTEGER NOT NULL DEFAULT 100,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (expense_category_id, keyword)
);
CREATE INDEX IF NOT EXISTS idx_ap_expense_classification_rules_active
  ON public.AP_EXPENSE_CLASSIFICATION_RULES(is_active, priority DESC);

CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_CLASSIFICATION_LEARNING (
    learning_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    normalized_description TEXT NOT NULL UNIQUE,
    original_description TEXT NOT NULL,
    expense_category_id UUID NOT NULL
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    approved_by VARCHAR(160) NOT NULL,
    approved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_CATEGORY_GL_MAP (
    category_gl_map_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    expense_category_id UUID NOT NULL
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    account_code VARCHAR(40) NOT NULL
      REFERENCES public.AP_GL_ACCOUNT_MASTER(account_code)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    approval_status VARCHAR(24) NOT NULL DEFAULT 'STANDBY'
      CHECK (approval_status IN ('STANDBY','PENDING_APPROVAL','APPROVED','REJECTED')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    approved_by VARCHAR(160),
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (expense_category_id, account_code)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ap_expense_category_one_approved_gl
  ON public.AP_EXPENSE_CATEGORY_GL_MAP(expense_category_id)
  WHERE is_active=TRUE AND approval_status='APPROVED';

CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_CLASSIFICATION_AUDIT (
    classification_audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    intake_id UUID
      REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id)
      ON UPDATE RESTRICT ON DELETE CASCADE,
    invoice_item_id UUID
      REFERENCES public.AP_INVOICE_ITEMS(invoice_item_id)
      ON UPDATE RESTRICT ON DELETE SET NULL,
    item_description TEXT NOT NULL,
    expense_category_id UUID
      REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id)
      ON UPDATE RESTRICT ON DELETE RESTRICT,
    category_label VARCHAR(120) NOT NULL,
    confidence NUMERIC(5,2) NOT NULL DEFAULT 0
      CHECK (confidence BETWEEN 0 AND 100),
    classification_status VARCHAR(40) NOT NULL,
    classification_source VARCHAR(40) NOT NULL,
    matched_rule TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Backward-compatible repair for databases where this audit table predates
-- the invoice-item link. CREATE TABLE IF NOT EXISTS does not add columns to
-- an existing table, so ensure the column exists before indexing it.
ALTER TABLE public.AP_EXPENSE_CLASSIFICATION_AUDIT
  ADD COLUMN IF NOT EXISTS invoice_item_id UUID
    REFERENCES public.AP_INVOICE_ITEMS(invoice_item_id)
    ON UPDATE RESTRICT ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_ap_expense_class_audit_item
  ON public.AP_EXPENSE_CLASSIFICATION_AUDIT(invoice_item_id, created_at DESC);

-- Deterministic starter vocabulary. Rules only classify expense category;
-- they do not decide business purpose, VAT recoverability, or capitalization.
WITH seed(category_name, keyword, priority) AS (
  VALUES
  ('Food Supplies','rice',110),('Food Supplies','milk',110),
  ('Food Supplies','bread',110),('Food Supplies','chicken',110),
  ('Food Supplies','beef',110),('Food Supplies','meat',110),
  ('Food Supplies','fish',110),('Food Supplies','seafood',110),
  ('Food Supplies','egg',110),('Food Supplies','eggs',110),
  ('Food Supplies','vegetable',110),('Food Supplies','fruit',110),
  ('Food Supplies','chips',105),('Food Supplies','snack',105),
  ('Food Supplies','soft drink',105),('Food Supplies','7up',105),
  ('Food Supplies','cola',105),('Food Supplies','juice',105),
  ('Food Supplies','water bottle',105),('Food Supplies','cooking oil',110),
  ('Food Supplies','sugar',110),('Food Supplies','flour',110),
  ('Janitorial Supplies','detergent',120),('Janitorial Supplies','dishwashing',120),
  ('Janitorial Supplies','dish wash',120),('Janitorial Supplies','bleach',120),
  ('Janitorial Supplies','disinfectant',120),('Janitorial Supplies','floor cleaner',120),
  ('Janitorial Supplies','toilet cleaner',120),('Janitorial Supplies','glass cleaner',120),
  ('Janitorial Supplies','mop',120),('Janitorial Supplies','broom',120),
  ('Janitorial Supplies','cleaner',110),('Janitorial Supplies','garbage bag',110),
  ('Kitchen Supplies','cooking pan',120),('Kitchen Supplies','frying pan',120),
  ('Kitchen Supplies','saucepan',120),('Kitchen Supplies','pot',110),
  ('Kitchen Supplies','kitchen utensil',120),('Kitchen Supplies','spatula',120),
  ('Kitchen Supplies','ladle',120),('Kitchen Supplies','cutlery',120),
  ('Kitchen Supplies','plate',110),('Kitchen Supplies','glassware',110),
  ('Kitchen Supplies','food container',120),('Kitchen Supplies','chopping board',120),
  ('Office Supplies','a4 paper',120),('Office Supplies','copy paper',120),
  ('Office Supplies','printer paper',120),('Office Supplies','notebook',110),
  ('Office Supplies','pen',110),('Office Supplies','pencil',110),
  ('Office Supplies','stapler',120),('Office Supplies','folder',110),
  ('Office Supplies','toner',120),('Office Supplies','ink cartridge',120),
  ('Office Supplies','envelope',110),('Office Supplies','marker',110)
)
INSERT INTO public.AP_EXPENSE_CLASSIFICATION_RULES
  (expense_category_id, keyword, confidence, priority)
SELECT c.expense_category_id, s.keyword, 96.00, s.priority
FROM seed s
JOIN public.AP_EXPENSE_CATEGORY_MASTER c
  ON c.category_name=s.category_name
WHERE NOT EXISTS (
  SELECT 1
  FROM public.AP_EXPENSE_CLASSIFICATION_RULES existing
  WHERE existing.expense_category_id = c.expense_category_id
    AND existing.keyword = s.keyword
);

COMMENT ON COLUMN public.AP_INVOICE_ITEMS.expense_category IS
  'Readable category assigned from the TXT-derived receipt item; expense_category_id remains the relational key.';
COMMENT ON TABLE public.AP_EXPENSE_CLASSIFICATION_RULES IS
  'Deterministic item-description vocabulary used after TXT extraction and before AP invoice item insertion.';
COMMENT ON TABLE public.AP_EXPENSE_CATEGORY_GL_MAP IS
  'Optional category-to-GL mapping. Only APPROVED mappings to active approved EXPENSE accounts may be used for posting.';

COMMIT;
