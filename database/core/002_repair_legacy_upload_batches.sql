-- Repair legacy AP intake rows with missing upload-batch metadata.
-- Safe to rerun: only rows with a missing batch_id or batch_uploaded_at are changed.
UPDATE public.ap_upload_intake_queue
SET
    batch_id = 'LEGACY-' || REPLACE(intake_id::text, '-', ''),
    batch_uploaded_at = uploaded_at
WHERE batch_id IS NULL
   OR batch_uploaded_at IS NULL;

-- Verification query (read-only):
-- SELECT intake_id, batch_id, batch_uploaded_at, uploaded_at,
--        original_filename, processing_status, extraction_method, extraction_result
-- FROM public.ap_upload_intake_queue
-- ORDER BY uploaded_at DESC;
