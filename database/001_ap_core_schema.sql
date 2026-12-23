-- Vryx AI-E-INVOICING-AP V1: operational AP database.
-- PostgreSQL is the source of truth. Apply with scripts/ap_init_database.py.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS public.AP_SUPPLIERS (
    supplier_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supplier_name TEXT NOT NULL,
    supplier_trn VARCHAR(32) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.AP_EXPENSE_CATEGORY_MASTER (
    expense_category_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    category_name VARCHAR(120) NOT NULL UNIQUE,
    category_description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO public.AP_EXPENSE_CATEGORY_MASTER (category_name, category_description) VALUES
 ('Food & Pantry','Food, refreshments and pantry purchases'),
 ('Janitorial','Cleaning and janitorial supplies'),
 ('Transportation','Business transportation expenses'),
 ('Office Supplies','Office stationery and consumables'),
 ('Medical','Medical supplies and services; purpose may require review'),
 ('Utilities','Utility services'),
 ('Repairs & Maintenance','Repairs, servicing and maintenance'),
 ('Telecommunications','Telephone and connectivity services'),
 ('Professional Services','External professional services'),
 ('Travel','Business travel expenses'),
 ('Other Expenses','Unclassified or other expenses')
ON CONFLICT (category_name) DO NOTHING;

CREATE TABLE IF NOT EXISTS public.AP_INVOICE_SUMMARY (
    invoice_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supplier_id UUID REFERENCES public.AP_SUPPLIERS(supplier_id),
    supplier_name TEXT,
    supplier_trn VARCHAR(32),
    invoice_number VARCHAR(160),
    invoice_date DATE,
    transaction_date DATE,
    currency CHAR(3) NOT NULL DEFAULT 'AED',
    exchange_rate NUMERIC(18,8),
    subtotal NUMERIC(18,2),
    discount_amount NUMERIC(18,2),
    vat_amount NUMERIC(18,2),
    total_amount NUMERIC(18,2),
    amount_due NUMERIC(18,2),
    line_items_total NUMERIC(18,2),
    invoice_total_difference NUMERIC(18,2),
    gl_code VARCHAR(40),
    gl_description TEXT,
    original_filename TEXT NOT NULL,
    mime_type VARCHAR(120) NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes >= 0),
    file_sha256 CHAR(64) NOT NULL,
    local_storage_path TEXT NOT NULL,
    drive_file_id TEXT,
    drive_folder_id TEXT,
    processing_status VARCHAR(40) NOT NULL DEFAULT 'PENDING_EXTRACTION'
       CHECK (processing_status IN ('UPLOADED','PENDING_EXTRACTION','PROCESSING','PENDING_REVIEW','PROCESSED','REJECTED','EXCEPTION','ARCHIVED')),
    research_status VARCHAR(40) NOT NULL DEFAULT 'NOT_STARTED'
       CHECK (research_status IN ('NOT_STARTED','QUEUED','IN_PROGRESS','COMPLETED','COMPLETED_WITH_UNIDENTIFIED','FAILED')),
    is_duplicate BOOLEAN NOT NULL DEFAULT FALSE,
    is_original_record BOOLEAN NOT NULL DEFAULT TRUE,
    duplicate_of_invoice_id UUID REFERENCES public.AP_INVOICE_SUMMARY(invoice_id),
    duplicate_review_status VARCHAR(40) NOT NULL DEFAULT 'NOT_APPLICABLE'
       CHECK (duplicate_review_status IN ('NOT_APPLICABLE','PENDING_REVIEW','CONFIRMED_DUPLICATE','NOT_DUPLICATE')),
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    is_processed BOOLEAN NOT NULL DEFAULT FALSE,
    is_posted BOOLEAN NOT NULL DEFAULT FALSE,
    is_rejected BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    deleted_flag CHAR(1) NOT NULL DEFAULT 'N',
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (duplicate_of_invoice_id IS NULL OR is_duplicate = TRUE)
);

-- Soft-delete marker for registered AP invoices.
-- Existing rows default to N; X hides the record from normal dashboard/register views.
ALTER TABLE public.AP_INVOICE_SUMMARY
    ADD COLUMN IF NOT EXISTS deleted_flag CHAR(1) NOT NULL DEFAULT 'N';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_ap_invoice_deleted_flag'
          AND conrelid = 'public.ap_invoice_summary'::regclass
    ) THEN
        ALTER TABLE public.AP_INVOICE_SUMMARY
            ADD CONSTRAINT ck_ap_invoice_deleted_flag
            CHECK (deleted_flag IN ('N','X'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_ap_invoice_deleted_flag
    ON public.AP_INVOICE_SUMMARY(deleted_flag);

CREATE INDEX IF NOT EXISTS idx_ap_invoice_uploaded_at ON public.AP_INVOICE_SUMMARY(uploaded_at DESC);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_supplier_invoice ON public.AP_INVOICE_SUMMARY(supplier_trn, invoice_number, invoice_date);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_sha256 ON public.AP_INVOICE_SUMMARY(file_sha256);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_status ON public.AP_INVOICE_SUMMARY(processing_status);
CREATE INDEX IF NOT EXISTS idx_ap_invoice_research_status ON public.AP_INVOICE_SUMMARY(research_status);

CREATE TABLE IF NOT EXISTS public.AP_INVOICE_ITEMS (
    invoice_item_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE RESTRICT,
    supplier_id UUID REFERENCES public.AP_SUPPLIERS(supplier_id),
    supplier_name TEXT,
    supplier_trn VARCHAR(32),
    transaction_date DATE,
    item_description TEXT NOT NULL,
    normalized_description TEXT,
    barcode VARCHAR(80),
    supplier_sku VARCHAR(120),
    brand TEXT,
    quantity NUMERIC(18,4),
    unit_of_measure VARCHAR(40),
    unit_price NUMERIC(18,4),
    discount_amount NUMERIC(18,2),
    vat_rate NUMERIC(8,4),
    vat_amount NUMERIC(18,2),
    line_total NUMERIC(18,2),
    expense_category_id UUID REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id),
    suggested_category TEXT,
    category_confidence NUMERIC(5,2) CHECK (category_confidence BETWEEN 0 AND 100),
    product_identification_status VARCHAR(40) NOT NULL DEFAULT 'UNIDENTIFIED',
    classification_status VARCHAR(40) NOT NULL DEFAULT 'PENDING',
    business_purpose TEXT,
    business_purpose_status VARCHAR(30) NOT NULL DEFAULT 'PENDING_REVIEW',
    gl_code VARCHAR(40),
    gl_description TEXT,
    gl_approval_status VARCHAR(30) NOT NULL DEFAULT 'NOT_PROPOSED',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_items_invoice ON public.AP_INVOICE_ITEMS(invoice_id);
CREATE INDEX IF NOT EXISTS idx_ap_items_barcode ON public.AP_INVOICE_ITEMS(barcode);
CREATE INDEX IF NOT EXISTS idx_ap_items_category ON public.AP_INVOICE_ITEMS(expense_category_id);

CREATE TABLE IF NOT EXISTS public.AP_ITEM_MASTER (
    item_master_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    internal_item_code VARCHAR(120) UNIQUE,
    item_name TEXT NOT NULL,
    brand TEXT,
    barcode VARCHAR(80),
    supplier_sku VARCHAR(120),
    default_expense_category_id UUID REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id),
    approved_gl_code VARCHAR(40),
    approved_gl_description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_item_master_barcode ON public.AP_ITEM_MASTER(barcode);

CREATE TABLE IF NOT EXISTS public.AP_INVOICE_AUDIT_LOG (
    audit_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id UUID NOT NULL REFERENCES public.AP_INVOICE_SUMMARY(invoice_id) ON DELETE RESTRICT,
    event_type VARCHAR(80) NOT NULL,
    event_status VARCHAR(30) NOT NULL,
    actor_id UUID,
    event_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_audit_invoice_time ON public.AP_INVOICE_AUDIT_LOG(invoice_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.AP_PRODUCT_RESEARCH_LOG (
    research_log_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_item_id UUID NOT NULL REFERENCES public.AP_INVOICE_ITEMS(invoice_item_id) ON DELETE RESTRICT,
    search_query TEXT NOT NULL,
    provider VARCHAR(100),
    source_url TEXT,
    findings JSONB NOT NULL DEFAULT '{}'::jsonb,
    identification_confidence NUMERIC(5,2) CHECK (identification_confidence BETWEEN 0 AND 100),
    classification_confidence NUMERIC(5,2) CHECK (classification_confidence BETWEEN 0 AND 100),
    result_status VARCHAR(40) NOT NULL DEFAULT 'PENDING',
    failure_reason TEXT,
    searched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_product_research_item ON public.AP_PRODUCT_RESEARCH_LOG(invoice_item_id, searched_at DESC);

CREATE TABLE IF NOT EXISTS public.AP_UNIDENTIFIED_ITEMS_REVIEW (
    review_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_item_id UUID NOT NULL UNIQUE REFERENCES public.AP_INVOICE_ITEMS(invoice_item_id) ON DELETE RESTRICT,
    review_status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    reviewer_id UUID,
    selected_expense_category_id UUID REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id),
    corrected_description TEXT,
    business_purpose TEXT,
    reviewer_notes TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Accounting policy remains deliberately unconfigured until the user approves it.
CREATE TABLE IF NOT EXISTS public.AP_ACCOUNTING_POLICY_SETTINGS (
    policy_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    capex_threshold NUMERIC(18,2),
    useful_life_months INTEGER,
    currency CHAR(3),
    policy_status VARCHAR(24) NOT NULL DEFAULT 'STANDBY',
    effective_date DATE,
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (policy_status IN ('STANDBY','PENDING_APPROVAL','APPROVED'))
);


-- Raw file intake is deliberately separate from finalized AP invoice records.
CREATE TABLE IF NOT EXISTS public.AP_UPLOAD_INTAKE_QUEUE (
    intake_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    original_filename TEXT NOT NULL,
    mime_type VARCHAR(120) NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes >= 0),
    file_sha256 CHAR(64) NOT NULL UNIQUE,
    local_storage_path TEXT NOT NULL,
    processing_status VARCHAR(40) NOT NULL DEFAULT 'PENDING_AGENT'
       CHECK (processing_status IN ('PENDING_AGENT','PROCESSING','PENDING_REVIEW','COMPLETED','FAILED','REJECTED')),
    failure_reason TEXT,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_upload_intake_status_time
    ON public.AP_UPLOAD_INTAKE_QUEUE(processing_status, uploaded_at DESC);

-- Idempotent additions for the document extraction stage.
ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
    ADD COLUMN IF NOT EXISTS extracted_text TEXT,
    ADD COLUMN IF NOT EXISTS extraction_result JSONB,
    ADD COLUMN IF NOT EXISTS extraction_method VARCHAR(40),
    ADD COLUMN IF NOT EXISTS extraction_confidence NUMERIC(5,2),
    ADD COLUMN IF NOT EXISTS failure_reason TEXT;



-- Queue clearing is a reversible soft-hide: preserve the intake row and original file.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.ap_upload_intake_queue'::regclass
          AND conname = 'ap_upload_intake_queue_processing_status_check'
    ) THEN
        ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
            DROP CONSTRAINT ap_upload_intake_queue_processing_status_check;
    END IF;
END $$;

ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
    ADD CONSTRAINT ap_upload_intake_queue_processing_status_check
    CHECK (processing_status IN ('PENDING_AGENT','PROCESSING','TEXT_READY','CSV_PROCESSING',
        'PENDING_REVIEW','COMPLETED','FAILED','REJECTED','CLEARED'));

CREATE TABLE IF NOT EXISTS public.AP_UPLOAD_INTAKE_AUDIT_LOG (
    intake_audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    intake_id UUID NOT NULL REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id) ON DELETE RESTRICT,
    event_type VARCHAR(80) NOT NULL,
    event_details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ap_upload_intake_audit_time
    ON public.AP_UPLOAD_INTAKE_AUDIT_LOG(intake_id, created_at DESC);


-- Timestamp-based upload batches. Existing intake records remain valid and are not deleted.
ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
    ADD COLUMN IF NOT EXISTS batch_id VARCHAR(48),
    ADD COLUMN IF NOT EXISTS batch_uploaded_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_ap_upload_batch_time
    ON public.AP_UPLOAD_INTAKE_QUEUE(batch_uploaded_at DESC, batch_id);
