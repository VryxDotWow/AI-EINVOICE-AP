-- SEQ355: grant the application database role only the permissions needed
-- to create editable AP JV/JE drafts. Replace vryx_app_role with the username
-- from the existing DATABASE_URL before executing as a database owner.
GRANT SELECT, INSERT, UPDATE ON public.ap_journal_headers TO vryx_app_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.ap_journal_lines TO vryx_app_role;
GRANT SELECT, INSERT ON public.ap_journal_audit TO vryx_app_role;
GRANT SELECT ON public.ap_gl_account_master TO vryx_app_role;
GRANT SELECT ON public.ap_invoice_summary TO vryx_app_role;
GRANT SELECT ON public.ap_invoice_items TO vryx_app_role;
GRANT SELECT ON public.ap_invoice_audit_log TO vryx_app_role;
GRANT SELECT ON public.ap_upload_intake_queue TO vryx_app_role;
GRANT INSERT ON public.ap_invoice_audit_log TO vryx_app_role;
GRANT USAGE, SELECT ON SEQUENCE public.ap_journal_number_seq TO vryx_app_role;
