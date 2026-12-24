AI-VRYX E-INVOICING-AP - RENDER SOURCE REPAIR

Copy the seven .py files in this package into the existing GitHub repository's
backend/ folder, preserving the exact filenames. Do not delete or rename any
existing files. Then commit to main so Render can rebuild.

Included modules:
- ap_repositories.py
- ap_upload.py
- ap_validation.py
- ap_worker.py
- ap_reversals.py
- ap_post_to_jv_action.py
- ap_post_to_jv.py

The six recovered modules (all except ap_upload.py) are restored from the
user's previously supplied project source. ap_upload.py is reconstructed to
provide the two interfaces imported by the current ap_app.py. Its duplicate
check is intentionally conservative: it rejects queue duplicates and permits
only an explicitly reversed, unposted registered invoice to be re-uploaded.

IMPORTANT: Validate this module against the live PostgreSQL schema before using
real invoices. This repair package has not been tested against the user's cloud
PostgreSQL database. The app also requires the Render DATABASE_URL and a
persistent data directory for invoice files. Do not use real business records
until database and storage are configured.
