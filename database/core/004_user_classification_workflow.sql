-- VRYX AP V4 additive migration: staged classification, RBAC and immutable audit.
-- Safe to re-run: tables, columns and indexes are created only when missing.
-- Does not reset, delete, or rewrite existing invoice records.

CREATE TABLE IF NOT EXISTS public.AP_APP_USERS (
 user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 username VARCHAR(80) NOT NULL UNIQUE,
 display_name VARCHAR(160) NOT NULL,
 password_hash TEXT NOT NULL,
 user_level SMALLINT NOT NULL CHECK (user_level BETWEEN 1 AND 3),
 is_admin BOOLEAN NOT NULL DEFAULT FALSE,
 is_system_owner BOOLEAN NOT NULL DEFAULT FALSE,
 is_active BOOLEAN NOT NULL DEFAULT TRUE,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
 CHECK (NOT is_system_owner OR (is_admin AND user_level=3))
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_ap_single_system_owner
 ON public.AP_APP_USERS(is_system_owner) WHERE is_system_owner;

CREATE TABLE IF NOT EXISTS public.AP_CLASSIFICATION_AUDIT (
 audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 intake_id UUID NOT NULL REFERENCES public.AP_UPLOAD_INTAKE_QUEUE(intake_id) ON DELETE RESTRICT,
 old_classification VARCHAR(40),
 new_classification VARCHAR(40) NOT NULL,
 changed_by BIGINT REFERENCES public.AP_APP_USERS(user_id) ON DELETE RESTRICT,
 changed_by_username VARCHAR(80) NOT NULL,
 changed_by_level SMALLINT NOT NULL CHECK (changed_by_level BETWEEN 1 AND 3),
 action_type VARCHAR(40) NOT NULL,
 reason TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.AP_UPLOAD_INTAKE_QUEUE
 ADD COLUMN IF NOT EXISTS ai_classification VARCHAR(40),
 ADD COLUMN IF NOT EXISTS user_classification VARCHAR(40),
 ADD COLUMN IF NOT EXISTS classification_status VARCHAR(24) NOT NULL DEFAULT 'UNCLASSIFIED',
 ADD COLUMN IF NOT EXISTS classification_changed_by BIGINT REFERENCES public.AP_APP_USERS(user_id) ON DELETE RESTRICT,
 ADD COLUMN IF NOT EXISTS classification_changed_at TIMESTAMPTZ,
 ADD COLUMN IF NOT EXISTS classification_confirmed_by BIGINT REFERENCES public.AP_APP_USERS(user_id) ON DELETE RESTRICT,
 ADD COLUMN IF NOT EXISTS classification_confirmed_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_ap_intake_classification
 ON public.AP_UPLOAD_INTAKE_QUEUE(classification_status, uploaded_at DESC);
