-- SEQ352: grant only the runtime login(s) already authorized to read AP invoices
-- access to the JV/JE draft tables and JV numbering sequence.
-- Run in pgAdmin while connected to the AI-VRYX E-Invoicing database as its owner/admin.

DO $$
DECLARE
    r RECORD;
    granted_count INTEGER := 0;
BEGIN
    FOR r IN
        SELECT rolname
        FROM pg_roles
        WHERE rolcanlogin = TRUE
          AND NOT rolsuper
          AND has_table_privilege(rolname, 'public.ap_invoice_summary', 'SELECT')
    LOOP
        EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE public.ap_journal_headers TO %I', r.rolname);
        EXECUTE format('GRANT SELECT, INSERT, UPDATE ON TABLE public.ap_journal_lines TO %I', r.rolname);
        EXECUTE format('GRANT SELECT, INSERT ON TABLE public.ap_journal_audit TO %I', r.rolname);
        EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE public.ap_journal_number_seq TO %I', r.rolname);
        granted_count := granted_count + 1;
    END LOOP;

    IF granted_count = 0 THEN
        RAISE EXCEPTION 'SEQ352 could not identify the application login role. Confirm the pgAdmin connection is the correct E-Invoicing database and that the runtime role has SELECT on public.ap_invoice_summary.';
    END IF;

    RAISE NOTICE 'SEQ352 permissions applied to % application login role(s).', granted_count;
END $$;

-- Verification: the runtime role(s) with invoice SELECT access should now also
-- have INSERT access to journal headers/lines and USAGE on the JV sequence.
SELECT r.rolname,
       has_table_privilege(r.rolname, 'public.ap_journal_headers', 'INSERT') AS can_insert_jv_header,
       has_table_privilege(r.rolname, 'public.ap_journal_lines', 'INSERT') AS can_insert_je_lines,
       has_table_privilege(r.rolname, 'public.ap_journal_audit', 'INSERT') AS can_insert_jv_audit,
       has_sequence_privilege(r.rolname, 'public.ap_journal_number_seq', 'USAGE') AS can_use_jv_sequence
FROM pg_roles r
WHERE r.rolcanlogin = TRUE
  AND NOT r.rolsuper
  AND has_table_privilege(r.rolname, 'public.ap_invoice_summary', 'SELECT')
ORDER BY r.rolname;
