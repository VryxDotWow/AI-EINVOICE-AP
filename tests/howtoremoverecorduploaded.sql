UPDATE public.ap_upload_intake_queue
SET
    batch_id = 'LEGACY-' || REPLACE(intake_id::text, '-', ''),
    batch_uploaded_at = uploaded_at
WHERE batch_id IS NULL
   OR batch_uploaded_at IS NULL;