-- VRYX AP: independent JV / JE numbering migration
-- Run once in the existing PostgreSQL database before replacing backend files.
-- Existing posted JV numbers are NOT changed. Existing posted journals receive
-- a separate JE reference in the new mapping table.

BEGIN;

CREATE SEQUENCE IF NOT EXISTS public.ap_journal_entry_number_seq
    AS BIGINT START WITH 1 INCREMENT BY 1 NO MINVALUE NO MAXVALUE CACHE 1;

CREATE TABLE IF NOT EXISTS public.AP_JOURNAL_ENTRY_REFERENCES (
    journal_id UUID PRIMARY KEY
        REFERENCES public.AP_JOURNAL_HEADERS(journal_id) ON DELETE RESTRICT,
    je_number VARCHAR(40) NOT NULL UNIQUE,
    company_code INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Assign JE numbers to existing posted journals in posting order.
WITH ranked AS (
    SELECT h.journal_id, h.posting_date, h.company_code,
           ROW_NUMBER() OVER (ORDER BY h.posting_date, h.created_at, h.journal_id) AS rn
    FROM public.AP_JOURNAL_HEADERS h
    WHERE h.journal_status = 'POSTED'
), missing AS (
    SELECT r.* FROM ranked r
    LEFT JOIN public.AP_JOURNAL_ENTRY_REFERENCES x ON x.journal_id = r.journal_id
    WHERE x.journal_id IS NULL
), base AS (
    SELECT COALESCE(MAX((regexp_match(je_number, '([0-9]{6})$'))[1]::BIGINT), 0) AS max_no
    FROM public.AP_JOURNAL_ENTRY_REFERENCES
)
INSERT INTO public.AP_JOURNAL_ENTRY_REFERENCES(journal_id, je_number, company_code)
SELECT m.journal_id,
       'JE-' || TO_CHAR(m.posting_date, 'YYYY') || '-' || LPAD((base.max_no + ROW_NUMBER() OVER (ORDER BY m.posting_date, m.rn))::TEXT, 6, '0'),
       COALESCE(m.company_code, 1)
FROM missing m CROSS JOIN base
ON CONFLICT (journal_id) DO NOTHING;

-- Keep the independent JE sequence in step with the highest assigned suffix.
SELECT setval(
    'public.ap_journal_entry_number_seq',
    GREATEST(COALESCE((SELECT MAX((regexp_match(je_number, '([0-9]{6})$'))[1]::BIGINT)
                       FROM public.AP_JOURNAL_ENTRY_REFERENCES), 0), 1),
    COALESCE((SELECT COUNT(*) > 0 FROM public.AP_JOURNAL_ENTRY_REFERENCES), FALSE)
);

COMMIT;
