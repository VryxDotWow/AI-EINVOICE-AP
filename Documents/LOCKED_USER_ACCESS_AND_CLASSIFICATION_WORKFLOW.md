# VRYX V4 — User Access and First-Stage Classification

## Workflow
1. User selects documents locally. They remain in the browser's staging queue; no file is sent to the backend yet.
2. Every selected document must receive a first-stage classification before proceeding. A missing classification is highlighted red and blocks the Proceed action.
3. Double-click a selected document to enter one of: AP, PAID_CASH, PAID_CREDIT_CARD, PAID_DEBIT_CARD, PAID_BANK_TRANSFER, PAID_CHEQUE, NEEDS_VERIFICATION.
4. The user signs in before the selected documents are transferred to the server. The selected classification is stored with the intake record and an audit event.
5. Changing an already-recorded classification requires Level 2 or Level 3. The API records old/new classification, username, assigned level, reason and timestamp.

## Levels
- Level 1: uploader/user.
- Level 2: AP user/supervisor; inherits Level 1 access.
- Level 3: manager/accountant; inherits Level 1 and 2 access.
- Administrator accounts are Level 3. The initial System Owner is created only when the user table is empty. The System Owner can create the second administrator and other users through the admin API.

## First-run setup
1. Back up the project and PostgreSQL database.
2. Add a unique random `FLASK_SECRET_KEY` to `.env` (32+ random characters). Do not use the example placeholder.
3. Apply `database/core/004_user_classification_workflow.sql` using the existing migration procedure. This migration is additive and does not reset existing data.
4. Restart the backend. The first authenticated setup request creates the System Owner account; choose a unique username and password of at least 12 characters.
5. The System Owner can create the second Level 3 administrator and Level 1/2/3 users using `POST /api/admin/users` with an authenticated session.

## API
- `GET /api/auth/setup-status`
- `POST /api/auth/bootstrap-owner` (only while no users exist)
- `POST /api/auth/login`
- `POST /api/auth/logout`
- `GET /api/auth/me`
- `GET /api/admin/users` (Level 3 administrator)
- `POST /api/admin/users` (Level 3 administrator)
- `POST /api/uploads/<intake_id>/classification` (authenticated; changing an existing classification requires Level 2+)

## Important implementation boundary
The local browser staging queue is not a server-side temporary upload queue. The file is transferred only after classification and authentication. This patch records first-stage classification and audit metadata, but it does not implement the complete admin-settings user interface, password reset/deactivation UI, independent second-admin bootstrap, or full Level 2/3 AP approval and ledger-posting workflow. These remain follow-on implementation tasks. Do not treat a paid receipt as proof of cash/bank posting; payment evidence and accounting posting remain separate.
