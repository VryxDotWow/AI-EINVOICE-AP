-- SEQ02: Allow a new intake row for a previously reversed invoice re-upload.
-- Removes only the unique index on AP_UPLOAD_INTAKE_QUEUE.file_sha256.
-- Existing intake rows and file hashes are preserved.
-- Run manually in pgAdmin against vryx_einvoice_ap.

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
        EXECUTE format('ALTER TABLE public.ap_upload_intake_queue DROP CONSTRAINT %I', constraint_name);
    ELSE
        DROP INDEX IF EXISTS public.ap_upload_intake_queue_file_sha256_key;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_ap_upload_intake_queue_file_sha256
    ON public.ap_upload_intake_queue USING btree (file_sha256);

COMMIT;
