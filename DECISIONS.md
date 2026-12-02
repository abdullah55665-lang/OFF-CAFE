# DECISIONS

Engineering choices made while building, one short paragraph each.

**Stack.** FastAPI + SQLAlchemy 2 + PostgreSQL 16, React 18 + TypeScript + Vite PWA, Docker Compose. This is the stack named in the master prompt. Money is `NUMERIC(12,2)` / `Decimal` everywhere. The API returns money as strings ("53.00") so no float ever touches an amount.

**One API process.** Live updates use Server-Sent Events from an in-process event bus. Events are released only after the database transaction commits. Three restaurants do not need more than one worker. Background jobs take a Postgres advisory lock, so a second process would not double-run them.

**Opaque sessions, not JWT.** Sessions are random tokens stored hashed in `auth_sessions`, so they can be revoked and tied to a device. Staff (PIN) sessions lock after 15 idle minutes, enforced on both server and client.

**Devices.** Every browser registers as a device and gets a secret token. Nothing sells until an approver approves it. A Master Owner password sign-in on a pending device approves that device; this also raises a high alert. Device names are labels, not identity.

**Approvals.** One `approvals` table drives every approval type. The server checks the right, store, amount limit, expiry, not-own-request, approver's personal device (not the requesting device), and a step-up PIN/password. Passkeys/Face ID are deferred.

**Nothing is deleted.** Database triggers block UPDATE/DELETE/TRUNCATE on `audit_events`, `payments` and `receipts`. They block DELETE on orders, order lines, cash movements, consumption, approvals and closings. They block amount changes on cash movements, consumption, Z reports and platform totals. Corrections are new rows: reversal and refund payments, refund receipts, closing versions.

**Audit chain.** One SHA-256 chain per store plus a global chain, with a head row locked per insert. An hourly job re-verifies the chains. The chain head is included in the daily Telegram report as an external witness.

**Remake instead of waste-removal.** A wrong or spilled item is remade as a new zero-price line and kitchen round. The original line stays charged. This closes the loophole where "waste" could quietly reduce a bill after kitchen print.

**Closing per business day per store.** It mirrors the paper sheet. Shifts exist for attendance and attribution. The closing reads sales from SALMA payments, or from synced Loyverse receipts when the store's `sales_source` is `loyverse`. Unconfirmed withdrawals and pending cash-outs are not subtracted from expected cash; they appear as shortage causes.

**Blind count.** The API hides cash, card and expected figures until the count is submitted. A recount is appended to `counts_history`.

**Loyverse business date.** A receipt belongs to the business day that was open at its time. After a closing it belongs to the next date. Before any day exists, the cutover rule applies.

**PDF.** Rendered with WeasyPrint from HTML, which shapes Arabic correctly. The Docker image installs Noto fonts.

**Printing.** The browser cannot drive ESC/POS printers. Print jobs are queued in the database. A small LAN bridge (`tools/print_bridge.py`) prints them and acknowledges only what the printer accepted. The kitchen display is the primary channel.

**No Alembic yet.** The schema is created with `create_all` and the guards are re-applied on start. This is safe for a first install but cannot alter existing tables, so Alembic must be introduced before the first change to a live schema.

**Demo data.** `seed-demo` refuses to run in production. Demo staff names carry the "DEMO" prefix. The OFF CAFE menu items and prices come from the owner's Loyverse screenshot.
