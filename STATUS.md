# STATUS

Last update: 2 December 2026

## Where we are

The owner asked for the whole platform to be built and tested in one go. So the phases of `SALMA_MASTER_PROMPT_v3.md` were built together, not gated one by one.

The application runs, and 47 automated backend tests plus a 12-step browser walkthrough pass. It has **not** been deployed to the owner's VPS yet, because no SSH access, domain, Loyverse token or Telegram bot token has been provided.

## Built and tested

| Area | What works | Evidence |
|---|---|---|
| Accounts, devices, sessions | Personal user per employee. PIN sign-in on approved store devices; password (+ TOTP) for owner and managers. Device registration and approval. Idle lock. Lockout after wrong PINs. | `tests/test_security.py` |
| Rights (D-9) | The Master Owner grants each approval right to a named person, per store, with amount limit and expiry, with step-up. Nobody approves their own request. Approvals only from the approver's personal device. | `test_37`, `test_38`, `test_32`, `test_own_request…` |
| Orders and POS | Sources: in-store, drive-through (car plate required), Talabat, Noon, BeanZ. Kitchen rounds. Pay-first or kitchen-first. Split payments, cards tied to a terminal. Gapless receipts per store. Idempotent payments. Remakes recorded as waste. Reprints counted. | `tests/test_orders.py` (18 tests) |
| Cancellation and refunds | Before kitchen: free, logged. After kitchen or after payment: approval only. Deny keeps the original; approve creates linked reversals and a refund receipt. | `test_02_03`, `test_04_05`, `test_partial_refund…` |
| Consumption | Approved beneficiary list, daily allowance, approval above it. Unknown person blocked. A denied meal goes back to unpaid. | `test_06`, `test_manual_consumption…` |
| Cash and expenses | Supplier purchases with invoice, VAT and photo; supplier balances; wages, overtime, advances, reimbursements. Cash-out limit. Partner withdrawals stay unconfirmed (counted as shortage) until the partner confirms. Overtime checked against attendance. | `test_08`, `test_33`, `test_34`, `test_21` |
| Daily closing | Paper-sheet layout. Blind count by denomination, recount history. Z report per terminal. Platform totals. Hard block with the Arabic shortage message. Shortage, surplus and exceptions statuses. Correction versions. Bilingual PDF. Telegram summary with audit hash. | `test_09`, `test_27` (the 1 Dec sheet: expected 82, counted 54, short 28) |
| Business day (D-8) | Closes with the closing. "Closing late" alert at 03:00; unclosed exception at 05:00. Sales after closing go to the next date. | `test_19` |
| Audit log | Append-only, hash-chained per store. Database triggers block UPDATE/DELETE/TRUNCATE. Tampering detection job. | `test_15`, `test_16` |
| Alerts | Four levels, grouping, live push to dashboards, Telegram for critical/high. Jobs: unpaid kitchen orders, device offline while others online, approval reminders, printer backlog. | several tests |
| Loyverse tripwire | Read-only sync (polling + webhook). Alerts on refunds, cancelled receipts, receipt-number gaps, Owner-login sales, discounts, pay-outs, short shifts, and "monitoring blind". Closing can use Loyverse as its sales source. | `tests/test_loyverse.py` (mocked Loyverse API) |
| Frontend | Arabic RTL (English switch). Owner dashboard with warnings first. POS, live orders and receipts with full timeline, kitchen display, cash, closing wizard, approvals, alerts, reports, audit, settings (rights grid). Installable on iPhone. | `frontend/e2e/walkthrough.cjs`: 12 steps pass; screenshots reviewed |
| Backups | Encrypted daily `pg_dump` + uploads, verified after each run. Restore script. | Backup restored into a new database; counts matched and the audit chain verified |
| Print bridge | ESC/POS over TCP; acknowledges only what the printer accepted. | Tested against a fake TCP printer |

## Not done yet, or not tested against the real thing

1. **VPS deployment.** Needs SSH access and a domain. Follow `docs/DEPLOY_AR.md`.
2. **Docker image.** The frontend stage was built and verified here. The Python stage could not be built in this sandbox because its network policy blocks `deb.debian.org`. It must be built on the VPS (`docker compose up -d --build`).
3. **Loyverse.** Tested only against a mocked API, with no real token. Webhook event names come from integrator docs and must be confirmed. Check whether the plan needs the Integrations / Employee management add-ons.
4. **Telegram.** Messages are queued and formatted. Real sending is untested because there is no bot token.
5. **Kitchen printers.** Tested with a simulated printer only. Arabic text on thermal printers needs a printer with an Arabic code page; English lines and the car plate always print.
6. **Offline selling (OFF-01..05).** Not built. The POS needs internet; device-offline alerts exist.
7. **AI.** OCR of Z reports and receipts, Arabic questions over the data, and the AI daily briefing are not built (need an AI API key). The daily Telegram report is rule-based.
8. **Card terminal integration (Network International) and platform APIs (Talabat/Noon/BeanZ).** Not built; intake is manual. Questions for Network are in the master prompt (4.2).
9. **Inventory (Phase 6) and packaging count.** Not built. The closing stores a `packaging` field, but there is no screen for it.
10. **Web push notifications.** Not built. Telegram covers locked-phone alerts.
11. **Passkey / Face ID step-up.** Not built; approvals re-enter the PIN or password.
12. **Database migrations.** First install uses `create_all`. Alembic must be added before the first schema change on a live database.

## Next steps

1. Owner provides VPS access and domain → deploy → bootstrap the Master Owner.
2. Owner provides a Loyverse token → pull 90 days → map stores → run the 7,000 vs 5,000 investigation (master prompt 5.3).
3. Create the Telegram bot and add the chat id.
4. Register real devices, employees, terminals, the beneficiary list and the menu.
5. Pilot the digital closing at OFF CAFE with Loyverse as the sales source.
