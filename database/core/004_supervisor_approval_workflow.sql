-- VRYX-EINVOICE-AP-V4: supervisor submission and immediate-superior final approval.
-- This changes only the intake queue workflow; it does not create AP invoice register rows.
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
    CHECK (processing_status IN (
        'PENDING_AGENT','PROCESSING','TEXT_READY','CSV_PROCESSING',
        'PENDING_REVIEW','SUBMITTED_TO_IMMEDIATE_SUPERIOR',
        'COMPLETED','FAILED','REJECTED','CLEARED'
    ));

CREATE INDEX IF NOT EXISTS idx_ap_upload_superior_queue
    ON public.AP_UPLOAD_INTAKE_QUEUE(processing_status, updated_at DESC)
    WHERE processing_status = 'SUBMITTED_TO_IMMEDIATE_SUPERIOR';
