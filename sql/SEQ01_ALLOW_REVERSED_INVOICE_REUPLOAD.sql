-- SEQ01: Permit multiple historical intake rows for a repeated document hash.
-- This migration preserves existing rows and removes only the UNIQUE restriction
-- that currently prevents a reversed invoice PDF from receiving a new intake ID.
-- Run against database: vryx_einvoice_ap

BEGIN;

DO $$
DECLARE
    constraint_name text;
BEGIN
    SELECT c.conname
      INTO constraint_name
      FROM pg_constraint c
      JOIN pg_class t ON t.oid = c.conrelid
      JOIN pg_namespace n ON n.oid = t.relnamespace
     WHERE n.nspname = 'public'
       AND t.relname = 'ap_upload_intake_queue'
       AND c.contype = 'u'
       AND c.conindid = to_regclass('public.ap_upload_intake_queue_file_sha256_key');

    IF constraint_name IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE public.ap_upload_intake_queue DROP CONSTRAINT %I',
            constraint_name
        );
    ELSE
        DROP INDEX IF EXISTS public.ap_upload_intake_queue_file_sha256_key;
    END IF;
END $$;

-- Keep efficient hash lookups, but allow multiple intake rows for the same hash.
CREATE INDEX IF NOT EXISTS idx_ap_upload_intake_queue_file_sha256
    ON public.ap_upload_intake_queue USING btree (file_sha256);

COMMIT;
