-- VRYX AI E-INVOICING-AP
-- SEQ329-JE: Restore the missing Journal Entry reference-number sequence.
-- Root cause confirmed from audittrial.pdf:
--   psycopg.errors.UndefinedTable:
--   relation "public.ap_journal_entry_number_seq" does not exist
--
-- Target database: vryx_einvoice_ap
-- Scope: creates ONLY public.ap_journal_entry_number_seq and initializes it
--        above the highest existing numeric JE suffix.
-- Does NOT alter journal headers, journal lines, posted entries, GL views,
-- invoice data, COA, or any other sequence.
--
-- Run in pgAdmin Query Tool connected to vryx_einvoice_ap.
-- Take a verified database backup first.

BEGIN;

DO $$
DECLARE
    v_db TEXT := current_database();
    v_max_suffix BIGINT;
BEGIN
    IF v_db <> 'vryx_einvoice_ap' THEN
        RAISE EXCEPTION
            'Wrong database: %. Connect to vryx_einvoice_ap before running SEQ329-JE.',
            v_db;
    END IF;

    IF to_regclass('public.ap_journal_entry_references') IS NULL THEN
        RAISE EXCEPTION
            'Required table public.ap_journal_entry_references is missing. No sequence was created.';
    END IF;

    -- Create only the missing sequence used by ap_post_to_jv.py and
    -- ap_journal_reversal.py when assigning JE document references.
    CREATE SEQUENCE IF NOT EXISTS public.ap_journal_entry_number_seq
        AS BIGINT
        START WITH 1
        INCREMENT BY 1
        MINVALUE 1
        NO MAXVALUE
        CACHE 1
        NO CYCLE;

    -- Continue above the greatest existing trailing numeric JE suffix.
    -- This avoids reusing an existing JE reference after sequence recovery.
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

-- Verification: expected sequence row and current sequence value.
SELECT
    current_database() AS database_name,
    to_regclass('public.ap_journal_entry_number_seq') AS sequence_name;

SELECT last_value, is_called
FROM public.ap_journal_entry_number_seq;

-- Existing JE references remain unchanged.
SELECT COUNT(*) AS existing_je_reference_count
FROM public.ap_journal_entry_references;
