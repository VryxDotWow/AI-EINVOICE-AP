-- VRYX AI E-INVOICING-AP
-- SEQ329-JE-FOUNDATION
-- Creates the two missing JE reference prerequisites reported by the app:
--   1) public.ap_journal_entry_references
--   2) public.ap_journal_entry_number_seq
--
-- Target database: vryx_einvoice_ap
-- Idempotent: safe to rerun; does not drop or rewrite existing data.
-- Does not change posted journal headers/lines, COA, GL views, invoices,
-- supplier ledgers, or any existing sequence.

BEGIN;

DO $$
BEGIN
    IF current_database() <> 'vryx_einvoice_ap' THEN
        RAISE EXCEPTION
          'Wrong database: %. Connect to vryx_einvoice_ap before running this script.',
          current_database();
    END IF;

    IF to_regclass('public.ap_journal_headers') IS NULL THEN
        RAISE EXCEPTION
          'Required table public.ap_journal_headers is missing. No changes applied.';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema='public'
           AND table_name='ap_journal_headers'
           AND column_name='journal_id'
           AND data_type='uuid'
    ) THEN
        RAISE EXCEPTION
          'public.ap_journal_headers.journal_id UUID was not found. No changes applied.';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema='public'
           AND table_name='ap_journal_headers'
           AND column_name='company_code'
           AND data_type='integer'
    ) THEN
        RAISE EXCEPTION
          'public.ap_journal_headers.company_code INTEGER was not found. No changes applied.';
    END IF;
END
$$;

-- One JE reference per journal. The reference row is metadata for the
-- existing journal; it does not create a second GL posting.
CREATE TABLE IF NOT EXISTS public.ap_journal_entry_references (
    journal_id UUID PRIMARY KEY
        REFERENCES public.ap_journal_headers(journal_id) ON DELETE RESTRICT,
    je_number VARCHAR(80) NOT NULL UNIQUE,
    company_code INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Refuse to continue if an object with this name already exists but has
-- an incompatible shape. No existing table is altered.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema='public' AND table_name='ap_journal_entry_references'
           AND column_name='journal_id' AND data_type='uuid'
    ) OR NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema='public' AND table_name='ap_journal_entry_references'
           AND column_name='je_number' AND data_type='character varying'
    ) OR NOT EXISTS (
        SELECT 1 FROM information_schema.columns
         WHERE table_schema='public' AND table_name='ap_journal_entry_references'
           AND column_name='company_code' AND data_type='integer'
    ) THEN
        RAISE EXCEPTION
          'public.ap_journal_entry_references exists but does not have the required journal_id UUID, je_number VARCHAR, company_code INTEGER columns. Review manually; no existing table was altered.';
    END IF;
END
$$;

CREATE SEQUENCE IF NOT EXISTS public.ap_journal_entry_number_seq
    AS BIGINT
    START WITH 1
    INCREMENT BY 1
    MINVALUE 1
    NO MAXVALUE
    CACHE 1
    NO CYCLE;

-- Initialize above all existing numeric JE suffixes so references are not reused.
DO $$
DECLARE
    v_max_suffix BIGINT;
BEGIN
    SELECT MAX((substring(je_number FROM '([0-9]+)$'))::BIGINT)
      INTO v_max_suffix
      FROM public.ap_journal_entry_references
     WHERE je_number ~ '[0-9]+$';

    IF v_max_suffix IS NULL OR v_max_suffix < 1 THEN
        PERFORM setval('public.ap_journal_entry_number_seq'::regclass, 1, false);
    ELSE
        PERFORM setval(
            'public.ap_journal_entry_number_seq'::regclass,
            v_max_suffix,
            true
        );
    END IF;
END
$$;

COMMIT;

-- Verification: both objects must resolve in public schema.
SELECT
    current_database() AS database_name,
    to_regclass('public.ap_journal_entry_references') AS je_reference_table,
    to_regclass('public.ap_journal_entry_number_seq') AS je_number_sequence;

-- Confirm the table shape.
SELECT column_name, data_type, is_nullable
  FROM information_schema.columns
 WHERE table_schema='public'
   AND table_name='ap_journal_entry_references'
 ORDER BY ordinal_position;

-- Existing JE references are preserved.
SELECT COUNT(*) AS existing_je_reference_count
  FROM public.ap_journal_entry_references;

SELECT last_value, is_called
  FROM public.ap_journal_entry_number_seq;
