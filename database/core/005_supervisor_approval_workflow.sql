-- VRYX-EINVOICE-AP-V4: supervisor submission stage.
-- This migration changes only intake workflow status; it does not create AP register rows.
ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
    DROP CONSTRAINT IF EXISTS ap_upload_intake_queue_processing_status_check;

ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
    ADD CONSTRAINT ap_upload_intake_queue_processing_status_check
    CHECK (processing_status IN (
        'PENDING_AGENT','PROCESSING','TEXT_READY','CSV_PROCESSING',
        'PENDING_REVIEW','SUBMITTED_TO_IMMEDIATE_SUPERIOR',
        'COMPLETED','FAILED','REJECTED','CLEARED'
    ));

CREATE INDEX IF NOT EXISTS idx_ap_upload_superior_queue
    ON public.AP_UPLOAD_INTAKE_QUEUE(processing_status, updated_at DESC)
    WHERE processing_status = 'SUBMITTED_TO_IMMEDIATE_SUPERIOR';
