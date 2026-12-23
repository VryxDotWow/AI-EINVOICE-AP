-- Separate reusable product research catalog.
-- Operational invoice tables remain in public; reusable external product knowledge lives in ap_catalog.
CREATE SCHEMA IF NOT EXISTS ap_catalog;

CREATE TABLE IF NOT EXISTS ap_catalog.AP_PRODUCT_RESEARCH_CATALOG (
    catalog_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    barcode VARCHAR(80),
    product_name TEXT NOT NULL,
    normalized_product_name TEXT,
    brand TEXT,
    item_sku VARCHAR(120),
    supplier_sku VARCHAR(120),
    supplier_name TEXT,
    manufacturer TEXT,
    product_size VARCHAR(100),
    unit_of_measure VARCHAR(40),
    product_description TEXT,
    alternate_product_names TEXT[] NOT NULL DEFAULT '{}',
    expense_category_id UUID REFERENCES public.AP_EXPENSE_CATEGORY_MASTER(expense_category_id),
    suggested_category TEXT,
    identification_source VARCHAR(120),
    source_url TEXT,
    evidence JSONB NOT NULL DEFAULT '{}'::jsonb,
    identification_confidence NUMERIC(5,2) CHECK (identification_confidence BETWEEN 0 AND 100),
    classification_confidence NUMERIC(5,2) CHECK (classification_confidence BETWEEN 0 AND 100),
    approval_status VARCHAR(24) NOT NULL DEFAULT 'PENDING'
       CHECK (approval_status IN ('PENDING','APPROVED','REJECTED')),
    last_verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ap_catalog_barcode ON ap_catalog.AP_PRODUCT_RESEARCH_CATALOG(barcode);
CREATE INDEX IF NOT EXISTS idx_ap_catalog_product_name ON ap_catalog.AP_PRODUCT_RESEARCH_CATALOG USING GIN (to_tsvector('simple', coalesce(product_name,'')));
CREATE INDEX IF NOT EXISTS idx_ap_catalog_brand ON ap_catalog.AP_PRODUCT_RESEARCH_CATALOG(lower(brand));
CREATE INDEX IF NOT EXISTS idx_ap_catalog_supplier_sku ON ap_catalog.AP_PRODUCT_RESEARCH_CATALOG(supplier_sku);
CREATE INDEX IF NOT EXISTS idx_ap_catalog_approval ON ap_catalog.AP_PRODUCT_RESEARCH_CATALOG(approval_status);

-- Optional link from invoice line to a reusable catalog record.
ALTER TABLE public.AP_INVOICE_ITEMS
    ADD COLUMN IF NOT EXISTS catalog_product_id UUID;
DO $$ BEGIN
    ALTER TABLE public.AP_INVOICE_ITEMS
      ADD CONSTRAINT fk_ap_invoice_item_catalog
      FOREIGN KEY (catalog_product_id)
      REFERENCES ap_catalog.AP_PRODUCT_RESEARCH_CATALOG(catalog_id)
      ON DELETE SET NULL;
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
CREATE INDEX IF NOT EXISTS idx_ap_invoice_items_catalog ON public.AP_INVOICE_ITEMS(catalog_product_id);
