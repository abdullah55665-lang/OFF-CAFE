# SALMA — Master Build Prompt (v3)

2 December 2026 · Owner: Abdullah · Replaces v2 and every earlier SALMA text.
Hand this whole file to the build agent as one prompt.

---

## 0. How to work with this document

**0.1 Single source of truth.** If anything conflicts with this file (older prompts, chat messages, code comments), this file wins. When the owner changes a rule, update this file and `DECISIONS.md` in the same commit.

**0.2 Requirement IDs.** Every hard requirement has an ID such as `CLS-05`. Use the IDs in commits, tests and status reports. Keep `docs/TRACEABILITY.md` as a table: requirement ID → module → test name → status (not started / built / tested / accepted by owner).

**0.3 Working files.** Keep these in the repository root and update them at the end of every work session, so a new session or a different agent can resume without the chat history:

- `STATUS.md`: current phase, what is done, what is next, blockers, last deployed version.
- `DECISIONS.md`: engineering decisions you made, one short paragraph each with the reason.
- `ASSUMPTIONS.md`: business questions waiting for the owner: the question, the default you are using, date asked, answer.
- `docs/TRACEABILITY.md`: as above.

**0.4 Decide versus ask.** Make routine engineering choices yourself and record them. Never decide money rules, permissions, approval thresholds, tax treatment, or what counts as theft. Write those in `ASSUMPTIONS.md`, ask the owner, and meanwhile use the safer default: the one that blocks or alerts more, not less.

**0.5 Honesty rules.**
- Report only tests you actually ran, with their output.
- No buttons that do nothing. No invented data. Demo data only in the development environment, labelled DEMO.
- Never report a print, payment, sync or alert as successful because a command was sent. Confirm it.
- If a requirement is impossible as written (for example, a browser cannot know when a drawer is opened with a key), say so and propose the closest honest alternative.

**0.6 The physical world.** You cannot touch printers, card terminals, drawers or phones. For anything physical, write a short test script in Arabic for the owner or a manager: the steps, what to photograph, what result to expect. The requirement stays "untested" until that evidence comes back.

**0.7 Talking to the owner.** Short Gulf-friendly Arabic, amounts in AED, one decision per question, your recommended answer first. At the end of every phase, send a status report: what works (with proof), what does not, what you need from him.

**0.8 Safety.** Do not, without explicit owner authorization for that specific action:
- make any irreversible production change;
- touch the apps already running on the VPS;
- change Loyverse settings;
- run a real financial transaction.

**0.9 Code.** GitHub repository `abdullah55665-lang/OFF-CAFE`. Work on feature branches. `main` is what runs in production.

---

## 1. Mission and context

You will investigate, architect, build, test, deploy and document **SALMA**: an owner-controlled restaurant POS, financial control and daily-closing platform for three restaurants under one ownership. It is reachable from any device through one secure link, with live monitoring and alerts on the owner's phone.

| Setting | Value |
|---|---|
| Restaurants | OFF CAFE, RUKN AL MAZAJ (ركن المزاج), LATE NIGHT |
| Deployment | Owner's existing VPS, one HTTPS domain, runs 24/7 without the developer's computer |
| Currency and tax | AED, UAE VAT 5%, menu prices VAT-inclusive (confirm) |
| Timezone | Asia/Dubai (UTC+4, no daylight saving) |
| Languages | Arabic (RTL) and English, switchable per user. Arabic is the default for staff |
| Devices | iPhone, Android phones, Sunmi handhelds, tablets, desktop, as an installable PWA |
| Current POS | Loyverse: POS app (green, used by staff), Dashboard app (blue, used by owner), Back Office (web) |
| Card terminals | Network International (N-Genius) Android terminals, 2 at OFF CAFE (confirm the other stores) |
| Delivery and app orders | Talabat (Sunmi terminal), BeanZ (Sunmi V3: in-store, drive-through, free drinks), Noon. All separate from Loyverse today |
| Other hardware | Kitchen receipt printers, cash drawers |

### 1.1 The problem

At the end of the day the owner's Loyverse Dashboard shows one sales figure (his example: about AED 7,000), while the staff close the day on paper with a lower figure (about AED 5,000). He believes this happens: an order is entered (often for a car at the drive-through), printed in the kitchen, paid in cash, and then the receipt or ticket is removed. The money disappears with no record of who did it, on which device, at what time, for which order or car.

Other gaps:
- Staff and management eat without paying, tracked only on paper.
- Card totals are compared by hand.
- Talabat, Noon and BeanZ live on separate terminals and are not on the closing sheet.
- Closing is a handwritten sheet.
- Expenses, overtime, salary advances and the owners' own cash withdrawals are scraps of paper.

### 1.2 Evidence the owner already supplied (OFF CAFE, 30 Nov – 2 Dec 2026)

Use these as test data, not as configuration.

- **Owner login on staff POS.** The POS side menu shows the signed-in employee as "Owner" on "POS 1", OFF CAFE. Staff are selling under the Owner account, which holds every access right.
- **Two receipt series.** The 2 Dec receipt list shows two interleaved series, #25-10773…#25-10779 and #22-29878…#22-29880. This probably means two POS devices (prefix = POS number). Verify.
- **Z reports printed at 01:18.** Network terminal 1: AED 1,617.00 (25 transactions). Terminal 2: AED 1,899.80 (16 transactions). Together AED 3,516.80. Closing therefore happens after 01:00.
- **BeanZ.** 1 Dec: AED 208.00 (4 orders). 30 Nov: AED 331.50 (6 orders, 1 free drink). Order types are in-store and drive-through with a car reference (e.g. A-3638).
- **Talabat.** One day: 12 orders, AED 564.42. Another day: 15 orders, AED 835.57. Orders arrive until 23:50.
- **Paper closing sheet for 1/12** (section 10.1):
  - cash-outs total 1,484;
  - named consumption total 212;
  - machine 3,516;
  - drawer yesterday 4, drawer now 54;
  - net sales 5,078;
  - signed.
- **Supporting slips:**
  - vegetables tax invoice with supplier TRN; its handwritten figures look like a running supplier balance;
  - water tax invoice, 11 × 4.50 = 49.50 (written on the sheet as 49);
  - ADNOC fuel receipt, 50;
  - handwritten notes for overtime (30, 45, 50), a salary advance (سلف) of 100, a weekly wage of 300, "Abohamid 450 Boss Ali", and 70.

**Worked check for 1 Dec.** This assumes 5,078 is Loyverse cash + card net sales and excludes platform sales:

```
Expected cash = 4 + (5,078 − 3,516) − 1,484 = 82
Counted cash  = 54
Shortage      ≈ 28
```

SALMA must make this calculation automatically every day.

### 1.3 Primary principle

Every order, kitchen print, payment, cancellation, refund, consumption, expense and cash movement has a permanent, attributable record. Nothing disappears silently. A transaction can be cancelled or corrected, but the original stays in the audit history forever.

Software exposes and blocks manipulation inside the system. Do not claim it eliminates physical theft, such as cash taken for an order that was never entered. Section 11.3 covers how to detect that case.

---

## 2. Owner decisions

### 2.1 Terms used in this document

- **Master Owner:** the owner's main account. It holds every right. Nobody can restrict, disable or delete it. It is the only account that grants or revokes rights and changes approval thresholds.
- **Approver:** any user to whom the Master Owner has granted a specific approval right (D-9). "Approval" anywhere in this document means approval by the Master Owner or by an approver who holds that exact right for that store and amount.
- **Partner:** a person the Master Owner marks as an owner or partner, so that the cash they take from a drawer is recorded as a withdrawal (section 9.3). Being a partner gives no approval right by itself.

### 2.2 Fixed decisions: do not re-decide

- **D-1 Cancellation after kitchen print needs approval.** Once an order has been sent to the kitchen, cancelling it or removing or reducing an item needs approval from a user holding the right "Approve cancellation after kitchen print". The same applies to cancelling a paid receipt and to refunds, each with its own right. At first only the Master Owner holds these rights, until he grants them to someone (D-9).
- **D-2 Before kitchen print** the cashier may remove items freely. Every removal is still logged.
- **D-3 Owner and partner withdrawals are not expenses** (section 9.3).
- **D-4 Net daily sales is calculated by SALMA, never typed.** An optional "declared" figure only shows the difference (section 10.3).
- **D-5 One individual login per person.** No shared accounts and no shared PINs. No staff device is ever signed in as the Master Owner.
- **D-6 Every worker has their own user.** Every action shows who did it, on which device, and when.
- **D-7 Blocked closing.** A closing cannot be approved as reconciled when the counted cash is less than what the day's records require (section 10.5).

**D-8 Business day** (confirmed by the owner on 2 Dec 2026).
- All three restaurants close every night between 00:00 and 03:00 Asia/Dubai.
- A store's business day opens with its first shift and ends when its daily closing is submitted. Sales between midnight and the closing belong to the evening's business date.
- If the closing has not been submitted by 03:00 (configurable per store), the owner gets a high alert: "closing late".
- At a hard cutover of 05:00 (configurable per store), a day still open becomes an "unclosed day" exception, and later sales go to the next business date.
- Every record stores its UTC timestamp and its business date.
- Do not use a fixed 01:00 cut. The Z reports for 1 Dec were printed at 01:18, so a fixed cut would split one shift and one card batch across two days.

**D-9 Rights are granted by the Master Owner** (confirmed by the owner on 2 Dec 2026).
- Every approval is a separate right that the Master Owner grants to a named user from his own account. The rights include:
  - approve cancellation after kitchen print;
  - approve refund; approve cancelling a paid receipt;
  - clear a cash shortage;
  - approve consumption above allowance;
  - approve a discount above the limit; approve a price change;
  - approve a payment-method change;
  - approve a cash-out above the limit;
  - confirm partner withdrawals on another partner's behalf (off by default);
  - register devices; manage beneficiaries; manage employees.
- Each grant can be limited to one or more stores, to a maximum amount, and to an expiry date (for example, "Store manager of OFF CAFE may approve refunds up to AED 50 until 31 Dec").
- Every grant and revoke needs the Master Owner's step-up authentication. It is logged, and it shows in his daily report.
- Nobody approves their own request.
- An approval is never made on the device that raised the request. Approvers approve from their own registered personal device (DEV-03).
- Only the Master Owner can create approvers, change thresholds, or change the rights of another user who has approval rights.

### 2.3 Inputs required before each phase

Stop and ask if any of these is missing. Never invent them.

- **Loyverse:** a read-only API access token (or a supervised Back Office session); the plan and add-ons in use (Employee management, Integrations); the list of stores, POS devices, employees and access-right groups.
- **VPS:** SSH access, operating system, the domain or subdomain to use, and what already runs there (ports, reverse proxy, databases).
- **Per store:**
  - the device at each cashier point (model);
  - kitchen printers (make, model, connection type LAN/Bluetooth/USB, IP address);
  - how the cash drawer is connected;
  - number of Network terminals and their terminal IDs (TIDs);
  - Talabat, Noon and BeanZ accounts.
- **People:**
  - employee list per store with roles;
  - who are partners (9.3), and which approval rights the Master Owner will grant at the start, to whom (D-9);
  - the people allowed to eat without paying, with any allowance.
- **Samples:** one statement or export per platform (Talabat, Noon, BeanZ), plus one Network merchant-portal export or settlement statement.
- **Closing sheets:** photos of the paper closing sheet for each restaurant.
- **Hours:** opening hours and real closing time per store.

---

## 3. Phased execution with gates

Each phase ends with:
- a working, tested, deployed increment;
- a status report;
- the owner's written approval before the next phase starts.

Do not start a later phase early, and do not deliver a wide, shallow system.

**Change from v2.** The daily closing is the module the owner needs most, so it no longer waits for SALMA's own POS:
- It is built in Phase 2 on top of Loyverse data, so all three restaurants can replace the paper sheet within weeks.
- SALMA's POS then replaces Loyverse one store at a time.
- When a store moves to SALMA's POS, the closing switches its sales source and the screen stays the same for staff.
- To make that possible, design a **sales ledger with source adapters** (Loyverse adapter first, SALMA POS adapter later).

| Phase | Scope | Gate: the owner can do this himself |
|---|---|---|
| **0. Audit and tripwire** | Loyverse audit; the 7,000 vs 5,000 investigation (5.3); VPS inspection; hardware inventory; read-only Loyverse sync; instant alerts on refunds, cancelled receipts and number gaps; daily report; optional kitchen-print capture (5.5) | Receives a phone alert within 1 minute of a test refund. Receives a written answer, with numbers, to "where does the difference come from?" |
| **1. Foundation** | Stores, people, roles, devices, sessions, attendance, append-only audit log with hash chain, Telegram channel, owner dashboard shell, Arabic/English | Logs in from his iPhone, sees three stores, searches the audit log, receives a test alert on Telegram |
| **2. Closing on Loyverse data** | Sales ledger fed by Loyverse; shifts; cash movements; owner and partner withdrawals; expenses with photo and OCR; consumption register; Z report entry; platform day totals; blind cash count; hard block; closing PDF; optional packaging count | Each of the three stores closes digitally for 7 days. A cashier cannot close a wrong count without a recorded shortage. The PDF equals the database |
| **3. SALMA POS and kitchen** (pilot: OFF CAFE) | Catalogue import, order entry, drive-through car field, kitchen printing and KDS, payments, approval workflow, offline queue, device registration | Places, prints, pays and tries to cancel an order; the cancellation waits for his approval on his phone |
| **4. Cards and delivery** | Terminal integration or exports, platform order intake, statement import, settlement tracking | Z reports and platform statements match, or raise exceptions with evidence |
| **5. Intelligence** | Reconciliation engine across all sources, AI audit assistant, Arabic daily briefing, questions in Arabic over the data, full notification matrix | Every alert opens the evidence behind it. Asks a question in Arabic and gets a correct answer with its sources |
| **6. Inventory** | Ingredients, recipes, stock movements, theoretical vs actual | Variance report for one store |
| **7. Migration** | Parallel run and cutover, one store at a time | 7 consecutive reconciled business days before each cutover |

---

## 4. Current tools: verified facts and open questions

Verify each point against the live account and record the result in `docs/audit/`.

### 4.1 Loyverse

These points were checked against the Loyverse help center in December 2026.

- **Receipts cannot be deleted.** There are two ways to reverse one:
  - **Refund:** done on the POS, by a user with the refund right.
  - **Cancel:** done in the Back Office (Reports > Receipts > open the receipt > ••• > Cancel receipt), by a user with the "Cancel receipts" right. By default only Owner and Administrator hold it. Cancelling removes the receipt from sales reports and returns the items to stock. A receipt with an active refund cannot be cancelled until its refund receipt is cancelled first.
- **Open tickets.** Saved orders can be deleted on the POS with the trash icon. The access right "Void saved items in open tickets" controls deleting saved items and tickets. No report of deleted open tickets is known. A ticket printed to the kitchen and then deleted never becomes a receipt. Test whether it leaves any trace at all.
- **Shifts** must be enabled under Settings > Features. The shift report calculates expected cash from opening cash, cash sales, cash refunds, pay in and pay out, and shows the counted amount and the difference.
- **API access.** Tokens are created under Back Office > Access tokens (up to 20). A token has full access to the account and uses Bearer authentication.
- **API data.** The API covers receipts, shifts, employees, stores, POS devices, payment types, items, categories, modifiers, discounts, taxes and inventory. Each receipt carries its type, a refund link, `cancelled_at`, employee, store, POS device, payments and line items.
- **Webhooks.** Integrators list these types: `receipts.update`, `shifts.create`, `items.update`, `inventory_levels.update`, `customers.update`. Confirm them at developer.loyverse.com.
- **Open tickets and the API.** Open tickets are not known to be exposed by the API. Confirm.
- **Add-ons.** Some plans need paid add-ons:
  - Integrations, for API access tokens;
  - Employee management, for several employees with their own PINs and access rights.
  Check the account, and tell the owner the cost before relying on either.
- **Which "7,000"?** The Dashboard and the Back Office show several figures: gross sales, refunds, discounts and net sales. Find out exactly which one the owner reads as "7,000".

### 4.2 Network International card terminals

- The terminals are standalone today. The cashier types the amount by hand, so a card payment and a POS sale are linked only by people.
- Network advertises three merchant integration routes:
  - a wired connection from the POS to the terminal;
  - cloud APIs;
  - app-to-app on its Android terminals.

  No public specification was found.
- In Phase 0, prepare the questions for the owner to send to his Network relationship manager:
  - Which integration route is available for these terminals, and at what cost?
  - Does the merchant portal export transaction-level reports (CSV) per terminal ID per day?
- Until an integration exists, reconciliation uses the Z report (photo, OCR, then confirmation) plus the portal export if one is available.

### 4.3 Talabat, Noon, BeanZ

- Talabat POS integration needs either partner API credentials from Talabat onboarding, or a middleware provider (for example Deliverect, Grubtech or UrbanPiper).
- For Noon and BeanZ, find out what each offers: an API, a portal export, or only a statement.
- Do not scrape private endpoints or bypass platform security.
- Until an integration exists, intake is manual (DLV-03).

### 4.4 UAE tax

- Confirm the current Federal Tax Authority (FTA) rules for tax invoices and simplified tax invoices (TRN, sequential number, VAT amount). Keep a full tax invoice available for business customers.
- **E-invoicing.** The national system's first phase excludes B2C transactions until further notice. B2B sales, such as catering invoices to companies, may be in scope, and the mandatory dates for smaller businesses are reported for 2027. Verify the current Ministry of Finance decisions. Design the invoice model so an e-invoicing connector can be added later, but do not build one now.
- Ask the owner's accountant how free staff and management meals are treated for VAT (deemed supply), and record the answer in `ASSUMPTIONS.md`.

---

## 5. Phase 0: Loyverse audit and tripwire

Phase 0 gives the owner visibility inside the existing system within days, before SALMA replaces anything. It is read-only: change nothing in Loyverse, and recommend changes to the owner instead.

### 5.1 Audit tasks

- **AUD-01** List every employee, role group and access right per store. Flag every device or person using the Owner or an Administrator login.
- **AUD-02** Map the POS devices: name, ID, store, and the receipt-number prefix each one uses (#22, #25, …).
- **AUD-03** Pull all receipts for the last 90 days, or as much history as the plan allows. Report refunds and cancelled receipts by store, device, employee, hour and amount, with a total per day.
- **AUD-04** Check receipt-number continuity per device. List every gap and every duplicate.
- **AUD-05** Using test items and a test employee only, test and document each of these actions:
  - sale; refund; Back Office cancel;
  - open ticket save; kitchen print; ticket item void; ticket delete; reprint;
  - offline sale, then sync;
  - pay in; pay out; shift open and close.

  For each action, state where it is visible: the Back Office, the Dashboard app, the API, a webhook, a kitchen print, or nowhere.
- **AUD-06** Inspect the VPS: OS, CPU, RAM, disk, running apps, ports, reverse proxy, SSL, firewall, databases, backups. Change nothing.

### 5.2 Hardware inventory

For each store, record the printers, drawers, card terminals and platform devices, with photos and network details.

### 5.3 The 7,000 vs 5,000 investigation

For at least 14 recent business days per store, put these side by side:
- Dashboard gross sales, refunds, discounts and net sales (calendar day);
- Loyverse sales for the business window that ends at the real closing time;
- every shift report, per device;
- the paper sheet;
- the Z totals;
- the platform totals.

Test each hypothesis with numbers, and say which ones explain the gap and by how much.

- **H1 Refund abuse.** A sale is rung and paid, then refunded on the POS, and the cash is kept. Dashboard gross sales stay high, while net sales and expected cash drop. This matches the owner's description: the money "stays in the blue app, but the receipt is gone".
- **H2 Cancelled receipts.** Someone holding the Owner or Administrator login cancels receipts in the Back Office.
- **H3 Deleted open tickets.** Tickets are printed to the kitchen and then deleted. Loyverse never sees the sale, so this cannot make the Dashboard higher than the paper, but it loses the sale entirely.
- **H4 Partial shift.** The paper "net sales" comes from one shift or one device only, while the Dashboard counts all devices.
- **H5 Time window.** The Dashboard calendar day (00:00–23:59) is compared with a shift that runs past midnight.
- **H6 Definitions.** The owner reads gross sales while staff write net sales, or delivery and BeanZ receipts are counted on one side only.
- **H7 False pay-outs.** Cash is removed through Loyverse pay-outs with no evidence.
- **H8 Card and cash swapped.** A card payment is recorded as cash, or the reverse. Compare Loyverse card payments with the Z totals per day.

**Deliverables:**
- a one-page Arabic summary for the owner, with the amount attributed to each hypothesis;
- an English technical appendix.

### 5.4 Tripwire service, deployed in Phase 0

- **TRP-01 Sync.** Read-only sync of receipts, shifts, employees, stores, devices and payment types. Use webhooks plus a polling fallback every few minutes. Keep the Loyverse IDs on every record.
- **TRP-02 Instant alerts** by Telegram and push, each showing store, device, employee, time, amount and items, on:
  - every refund;
  - every cancelled receipt;
  - every receipt-number gap;
  - any discount above a threshold;
  - any pay-out above a threshold;
  - every sale made under the Owner login.
- **TRP-03 Daily report,** sent shortly after each store's closing:
  - sales per store and per device;
  - refunds, cancellations and pay-outs;
  - card payments vs Z totals, once the Z totals are entered;
  - the day's audit hash-chain head (11.1).
- **TRP-04 Blind-monitoring alert.** If the sync falls more than N minutes behind, send a "monitoring is blind" alert instead of staying silent.

### 5.5 Optional: kitchen-print capture

This closes the H3 blind spot before SALMA's POS exists.

- **When it applies:** only if the kitchen printers are network (LAN or Wi-Fi, ESC/POS) printers.
- **How it works:** a small print-capture box on the restaurant LAN (for example a Raspberry Pi) that Loyverse prints to.
  - It forwards every job, unchanged, to the real printer.
  - It keeps a copy of each job: time, POS name, ticket name, employee, items.
  - SALMA matches every kitchen ticket to a receipt by time window and items.
  - It alerts on any kitchen ticket that has no receipt after N minutes.
- **Before going live:** prove the forwarding is reliable. If the box fails, printing must fall back directly to the printer.
- Needs owner approval.

### 5.6 Immediate hardening to recommend (the owner does these in Loyverse)

- Remove the Owner login from all staff devices. Give each employee their own PIN (check whether the Employee management add-on is needed).
- Remove refund, "Cancel receipts" and "Void saved items in open tickets" from cashier roles.
- Enable shifts with a mandatory cash count.
- Change the Owner and Back Office passwords. Remove Dashboard and Back Office access from anyone the owner has not chosen himself.
- Kitchen rule: prepare only from a printed ticket, and keep tickets on the spike until closing.

---

## 6. Core platform

### 6.1 Three stores, one ownership

- **STO-01 Store separation.** Each restaurant has its own:
  - identity, devices, employees;
  - catalogue, prices, kitchen stations, printers, drawers;
  - card terminals and platform accounts;
  - shifts, expenses, inventory, sales, consumption, refunds and closings.

  Every record carries a mandatory `store_id`. The server enforces that a user sees only the stores they are assigned to.
- **STO-02 Owner views:** each store alone, all three consolidated, side-by-side comparison, the combined daily financial position, and employee activity across stores.
- **STO-03 Multi-store employees.** An employee can be assigned to more than one store. Every action records the store it happened in.

### 6.2 Accounts, sessions, attendance

- **ACC-01 Shift start.** The employee:
  1. signs in with personal credentials;
  2. selects the store and terminal;
  3. clocks in;
  4. opens the shift and enters opening cash (blind count if this is a handover);
  5. starts selling.

  Use a fast personal PIN on registered devices. Require a full password plus MFA for the first login, for the Master Owner, approvers and manager roles.
- **ACC-02 Auto-lock** after a short idle time. Switching user requires the new person's PIN. Every action is attributed to whoever's session is active.
- **ACC-03 Attendance.** Record clock-in and clock-out per person per store. Overtime paid in cash (9.2) is checked against clocked hours; a payment without matching hours raises an alert.
- **ACC-04 Lockout and alert** after repeated wrong PINs.

### 6.3 Devices

- **DEV-01 Registration.** A device must be registered and approved by the Master Owner, or a user holding the device-registration right, before it can sell. Registration creates a device credential stored on the device. A device's name is not proof of identity.
- **DEV-02 Lost credential.** If the device credential is lost (browser data cleared, app reinstalled), the device must be re-registered and the owner is alerted. Attribute actions using the authenticated session, the device credential and server-side events together.
- **DEV-03 Approvals** are accepted only from the approver's own registered personal device, never from the device that raised the request, with step-up authentication (passkey or Face ID, or PIN plus MFA) for each approval.

### 6.4 Event record

- **EVT-01 Event fields.** Every event records:
  - event ID and type; entity ID;
  - employee ID, name and role;
  - store, terminal, device ID, session ID;
  - server timestamp (UTC), Dubai time, business date;
  - previous state, new state, amount impact;
  - reason, approval reference, correlation ID;
  - IP address and user agent.
- **EVT-02 Recorded actions:**
  - order created; item added or removed; quantity or price changed; discount; sent to kitchen; reprint;
  - payment; payment method changed;
  - cancellation requested, approved or denied; refund requested or approved;
  - drawer opened; shift opened or closed; cash movement; consumption; expense;
  - Z report; platform total; closing submitted or approved;
  - permission change; login, logout, failed login; device registered.
- **EVT-03 Order timeline.** The owner can open any order and read its full timeline. Example: created by Employee 004 on POS-02 at 17:32:01, car plate 12345, kitchen print 17:32:05, AED 53 cash, cancellation requested 17:38:44 by Employee 004, owner decision: denied, original preserved.

---

## 7. POS and orders (Phase 3)

### 7.1 Catalogue and pricing

- **POS-01** Categories, images, search, variants, modifiers and add-ons, quantity, special instructions, discounts, VAT, customer details.
- **POS-02 Price lists per store and per channel** (in-store, drive-through, Talabat, Noon, BeanZ), because platform prices often differ from menu prices. Price changes are logged and approved by a user holding the price-change right.
- **POS-03** Import the catalogue and prices from Loyverse for each store, in Arabic and English, keeping the Loyverse IDs.

### 7.2 Order types and drive-through

- **POS-04 Dining options:** dine-in, takeaway, drive-through, delivery, platform.
- **POS-05 Car field for drive-through.** Capture the car plate (emirate, code, number) or a short car description. It is required for drive-through (confirm). It is printed on the kitchen ticket and shown in order history and the audit log.
- **POS-06 Order IDs.** Every order gets a server-generated unique ID and a short order number at creation, before any kitchen print. Offline orders get a device-scoped number (OFF-01).
- **POS-07 Receipt numbers.** Every paid receipt gets a sequential number per store, with no reuse and no gaps. A gap raises a critical alert.
- **POS-08 Receipts.**
  - Receipts meet the UAE tax invoice or simplified tax invoice rules (4.4).
  - Every paid order gets a printed or displayed receipt.
  - Policy to propose to the owner: a sign at the drive-through window and the counter saying "No receipt? Your order is free" (or a small reward). Customers then make sure every sale is rung up.
- **POS-09 Cash rounding.** If cash amounts are rounded (for example to the nearest 0.25, or another rule the owner chooses), the rounding is recorded as its own line so totals still reconcile.

### 7.3 Order lifecycle and cancellation policy

**States:**
- Main path: Draft → Sent to kitchen (one or more kitchen rounds) → Paid → Completed.
- Other outcomes: Pending approval, Cancelled, Refunded (full or partial), Settled as consumption.
- Every terminal outcome is linked to the original order. Nothing is overwritten.

**Rules:**
- Allow both sequences: pay first then kitchen (common at the drive-through and counter), and kitchen first then pay.
- Adding items after a kitchen print creates a new kitchen round on the same order.
- A remake or waste (wrong item, spilled drink) is recorded as waste on the order, with a reason. It is not a cancellation, and it counts in the waste reports.

| Action | Before kitchen print | After kitchen print | After payment |
|---|---|---|---|
| Remove item or reduce quantity | Cashier, logged | Approval | Refund flow, approval |
| Cancel whole order | Cashier, logged | Approval | Refund flow, approval |
| Change price or apply discount | Within the configured limit, logged; above it, approval | Approval | Not allowed; use a refund |
| Reprint (kitchen or receipt) | Logged | Logged, counted, alert if repeated | Logged |
| Record remake or waste | — | Logged with reason; alert above a limit | Logged with reason |
| Change payment method | — | — | Approval required, logged, only before closing |

- **POS-10 Approval request.** Sent to the Master Owner and to every user holding the matching right for that store and amount. It contains:
  - store, order, items and amount;
  - employee and device;
  - time since kitchen print;
  - a mandatory reason (pick list plus free text) and an optional photo.

  The owner approves or denies in one tap, with step-up authentication (DEV-03).
- **POS-11 Pending orders.** Until decided, the order stays "Pending approval" and counts toward expected sales. The shift can be handed over provisionally, but it is not marked reconciled.
- **POS-12 Approval inbox.**
  - Filter by store.
  - Bulk-approve or bulk-deny with a single step-up.
  - See each employee's request history.
  - Requests older than a configurable time are re-sent once and listed in the daily briefing.
- **POS-13 No delete anywhere.** Corrections are linked reversal or adjustment events.
- **POS-14 Open order control.**
  - An order sent to the kitchen and still unpaid after a configurable time (default 30 minutes for drive-through and takeaway) raises an alert.
  - A shift cannot be marked reconciled while kitchen orders have no financial outcome. Each must be paid, settled as consumption, or cancelled with approval.

### 7.4 Kitchen display and printing

- **KIT-01 Kitchen tracking.** Provide a KDS and kitchen ticket printing, per station. For each kitchen round, track: submitted, print job created, command sent, printer acknowledgment (where supported), accepted, started, ready, completed, cancellation notice, reprint.
- **KIT-02 Printing approach.** A browser PWA cannot reliably drive ESC/POS network printers, Sunmi built-in printers or cash drawers. In Phase 0, identify the printers, then choose and document one approach:
  - a small local print bridge on the restaurant LAN;
  - a thin Android wrapper app on the Sunmi devices, using the Sunmi printer SDK;
  - printers with native web printing.

  Prove the chosen approach on real hardware before building the POS screens.
- **KIT-03 Honest print status.** Never report a print as successful because a command was sent. Show printer status accurately. Alert when a printer is offline, or out of paper where that can be detected.
- **KIT-04 Changes after submission.** An order cancelled or changed after submission prints a clear cancellation or change ticket and shows on the KDS. It stays in kitchen history.
- **KIT-05 Kitchen ticket content.** Every kitchen ticket shows the SALMA order number, round number, car plate (for drive-through), employee and time, so a ticket on the spike can be matched to the system.

### 7.5 Cash drawer

- **DRW-01** SALMA opens the drawer only through the printer's drawer kick. That happens on a cash payment, a cash movement, or an explicit "no-sale open" with a reason. Every kick is logged and counted.
- **DRW-02** SALMA cannot see a drawer opened with its key unless the drawer reports its status through the printer. Check whether the hardware supports this and state the result honestly.

### 7.6 Offline behaviour

The server lives on the VPS, so define what happens when a restaurant loses internet.

- **OFF-01 Allowed offline.** The POS can create orders, print to the local kitchen printer and take cash. It stores signed events locally, with idempotency keys and a per-device sequence number.
- **OFF-02 Blocked offline.** It cannot cancel after a kitchen print, refund, give a discount above the limit, record consumption above an allowance, or close a shift.
- **OFF-03 Reconnect.** Events sync in order. The server rejects duplicates and flags gaps in a device's sequence. The owner is alerted to any device that stayed offline longer than a configured time.
- **OFF-04 Deliberate disconnection.**
  - Alert when one device goes offline while other devices in the same store stay online.
  - Alert when a device's sequence restarts (local data wiped).
- **OFF-05 Offline kitchen tickets** carry the device and offline sequence number, so they can be matched later.

---

## 8. Sales channels, payments, cards, delivery

Order source and payment method are two separate dimensions on every order. Never infer one from the other.

### 8.1 Order source

- **Configurable list:** In-store, Drive-through, Talabat, Noon, BeanZ (sub-types: in-store, drive-through, free drink), Direct delivery, Telephone, Other.
- **Per source, the owner sees:** order count, gross sales, refunds, discounts, commissions, net settlement, outstanding settlement, average order value and cancelled orders.

### 8.2 Payment method

Payment methods are cash, card on a named terminal, platform online payment, bank transfer, split, and other configurable types. One order can carry several payment allocations (for example AED 100 = AED 40 cash + AED 60 card), and each allocation is reconciled on its own.

- **PAY-01** A card payment must name the terminal it was taken on.
- **PAY-02 Platform-paid sales** are a receivable from the platform, never cash in the drawer. Cash collected by a platform's rider is also a platform receivable, unless the restaurant's own staff collect it.
- **PAY-03** Block duplicate payments with idempotency keys.
- **PAY-04** Changing the payment method after payment needs approval and is logged. This catches card ↔ cash swaps.

### 8.3 Card terminals and Z reports

- **CRD-01 Terminal registry:** ID, terminal ID (TID), store, name, provider, status.
- **CRD-02 End of day per terminal.** The cashier:
  1. selects the terminal;
  2. photographs the Z report;
  3. checks the figures OCR extracts (batch number, transaction count, total). Fields with low OCR confidence must be typed by hand.

  The photo is stored.
- **CRD-03 Z vs recorded card payments.** Compare the Z total and transaction count with the card payments recorded against that terminal for the same batch period. A batch closes when the Z report is printed, so do not compare blindly by business date. Any difference becomes a reconciliation exception.
- **CRD-04 If Network provides an integration (4.2):**
  - send the amount from SALMA to the terminal, so it cannot be typed differently; and/or
  - import the merchant-portal transaction export daily and match transaction by transaction.
- **CRD-05** Never store card numbers. Card totals are never added to cash.

### 8.4 Delivery and app platforms

Platforms: Talabat, Noon, BeanZ, and future ones.

- **DLV-01 Per-order capture** where available:
  - platform, external order ID, SALMA order ID, time, gross value;
  - restaurant-funded discount, platform-funded discount;
  - commission and VAT on commission;
  - refund and adjustments;
  - expected settlement, actual settlement, settlement date and reference.
- **DLV-02 Expected settlement.** Baseline formula, configurable per platform from its actual contract and statement:

  ```
  Expected settlement = Gross orders − Restaurant-funded discounts − Commission
                        − VAT on commission − Refunds ± Verified adjustments
  ```
- **DLV-03 Manual intake (baseline).**
  - The cashier enters each platform order into SALMA as it arrives (source, external order ID, amount), so the kitchen ticket and the audit trail exist.
  - At closing, the cashier enters or photographs each platform terminal's day total and order count.
- **DLV-04 Statement import.** Import platform statements and portal exports (CSV, Excel, PDF), keyed by external order ID.
- **DLV-05 Integrations.** In Phase 4, evaluate official APIs and middleware (4.3), with their costs. Recommend one; do not buy it.
- **DLV-06 Alerts:**
  - platform order missing in SALMA;
  - duplicate external order ID;
  - day total mismatch between terminal and SALMA;
  - missing or late settlement;
  - unexpected commission;
  - settlement mismatch;
  - refund mismatch.

---

## 9. Consumption, expenses and cash movements

The paper sheet mixes several things in one "daily invoices" (فواتير اليوم) column:
- supplier purchases and operating expenses;
- wages and overtime, salary advances;
- reimbursements;
- change adjustments;
- the owners' own withdrawals.

SALMA keeps one fast entry screen for the cashier, but stores each entry under its own type, because each type has a different accounting meaning.

### 9.1 Staff and management consumption

- **CON-01 Beneficiary list.** The Master Owner, or a user holding the right, can add, edit and deactivate beneficiaries.
  - Names the owner gave: Hamid, Khalfan, Abdullah, Boss Ali (written بوسعلي), and the employees.
  - Names on the 1 Dec sheet: Boss Ali, Boss Abdullah, a third "Boss", Saif, Mohammad, Maikel, Ishaq.

  Confirm the spellings.
- **CON-02 How consumption is entered.**
  - From Phase 3: a consumption order is rung through the POS like any order, so it prints in the kitchen and deducts stock. It is settled to a beneficiary instead of a payment.
  - In Phase 2, while Loyverse is still the POS: it is entered in SALMA's consumption register, with items or an amount.
- **CON-03 Each record:** beneficiary, store, order number, date and time, items, quantities, menu price, total value, type, created by, approved by, status, notes.

| Type | Financial treatment |
|---|---|
| Employee meal (within allowance) | Benefit at menu value; no cash; not a sale |
| Management or owner consumption | Recorded at menu value; no cash; not a sale |
| Authorized complimentary | Recorded at menu value, with a reason |
| Personal account, pay later | Receivable against the person until paid or deducted from salary |
| Paid now | Normal sale with its real payment method |

- **CON-04 Approval rules.**
  - Each beneficiary has an allowance (daily or monthly) that is auto-approved. Above it, approval is needed.
  - Nobody approves their own consumption.
  - Consumption for anyone not on the list is blocked.
- **CON-05 Reports:** total, by person, by store, by day and month, outstanding personal balances, complimentary total, unapproved items, and consumption as a percentage of sales.

### 9.2 Cash-out types

| Type | Example from the sheet | Rule |
|---|---|---|
| Supplier purchase | Vegetables 150, water 49.50, Capital Market 190 | Supplier, invoice number, VAT split, receipt photo. The amount exactly as on the invoice |
| Supplier balance payment | Paying an older invoice | Linked to that supplier's open invoices |
| Operating expense | Petrol 50 | Category, receipt photo |
| Reimbursement | An employee paid with their own card (e.g. fuel) and takes cash back | Names the person; photo of the original receipt |
| Wage or overtime paid in cash | Overtime 30, 45, 50; weekly wage 300 | Linked to the employee and checked against attendance. Cannot be recorded by the recipient alone |
| Salary advance (سلف) | Siraj 100 | Creates a balance owed by the employee, shown until it is deducted |
| Change or float adjustment | "Yesterday change" 70 | Reason required |
| Owner or partner withdrawal | Boss Ali 450 | See 9.3 |
| Cash pay-in | Float top-up | Source and reason required |
| Cash refund | Refund to a customer | Only through the approved refund flow |

- **CSH-01** Every cash movement needs: amount, direction, type, reason, employee, timestamp, approver where required, and evidence (photo) where it exists.
- **CSH-02** The owner sets a per-type amount limit; above it, his approval is needed.
- **CSH-03** Cash-outs entered after the blind cash count are flagged.

### 9.3 Owner and partner withdrawals

- **OWN-01** The Master Owner and each partner he designates may take any amount from any drawer at any time. This is equity drawn, not an expense, and it does not reduce reported profit.
- **OWN-02 Confirmation.**
  - A withdrawal is valid only when that person confirms it from their own account: either they record it themselves, or the cashier enters it and they confirm it on their phone.
  - Until confirmed, it shows as "Unconfirmed owner withdrawal" and counts as a shortage risk.

  This stops staff from writing "the boss took it" to cover missing cash.
- **OWN-03** The dashboard shows withdrawals per person, per store, per day and per month.

### 9.4 Expenses and suppliers

- **EXP-01 Expense fields:** ID, supplier, invoice number, invoice date, category, description, amount before VAT, VAT, gross, payment method, paid by, approved by, receipt attachment, notes.
- **EXP-02 OCR.** The cashier photographs the paper receipt or handwritten note. OCR proposes the fields in Arabic and English, and a person confirms any uncertain value. Never invent a supplier, TRN or amount.
- **EXP-03** Capture the supplier TRN from tax invoices for VAT records.
- **EXP-04** Only cash expenses reduce the drawer. Expenses paid by card or bank are recorded but never subtracted from physical cash.
- **EXP-05** Flag duplicate invoice numbers from the same supplier.
- **EXP-06 Supplier accounts:** invoices on credit, partial payments, and an outstanding balance per supplier. The vegetable invoice suggests a running balance already exists.

### 9.5 Shifts and drawers

- **SHF-01** One open shift per drawer, per store policy. Block unauthorized overlapping shifts.
- **SHF-02 Handover.** Support controlled handover between employees, with a count by both.
- **SHF-03** A drawer is never marked reconciled while an unexplained difference remains.

---

## 10. Daily closing and handover

The digital closing reproduces the paper sheet the staff already know, with the totals calculated by SALMA instead of written by hand. **This is the most important module.**
- Phase 2 builds it on Loyverse data.
- After migration, SALMA's own POS feeds it, and the screen stays the same for staff.

### 10.1 The paper sheet, field by field

| Paper field | Meaning | In SALMA |
|---|---|---|
| التاريخ | Date | Business date (D-8) |
| فواتير اليوم: النوع / السعر | Money paid out of the drawer: type and amount | Cash-out register (9.2), auto-filled from the day's entries, with total |
| مبيعات اليوم: الاسم / السعر | Food taken by named people, and its value | Named consumption register (9.1), auto-filled, with total |
| ملاحظات | Notes | Notes per row and per closing |
| ماكينة | Card machine total | One line per terminal from its Z report, plus combined total |
| داخل الدرج امس | Cash in drawer yesterday | Previous closing's counted cash, read-only |
| داخل الدرج الان | Cash in drawer now | Counted cash, by denomination |
| صافي مبيع اليوم | Net sales of the day | Calculated by SALMA; optional declared figure beside it |
| التوقيع | Signature | Cashier submission, then owner acknowledgment, each recorded |

Add what the paper lacks:
- a delivery-platform block (Talabat, Noon, BeanZ day totals);
- the receipt register;
- the card vs Z check;
- the variance;
- the optional packaging count (10.9).

### 10.2 Definitions (show these on screen and in the PDF)

All amounts are VAT-inclusive unless labelled otherwise.

- **Gross sales:** menu value of all paid orders in the business day, all channels.
- **Net sales:** gross sales minus discounts minus refunds. Cancelled orders, consumption and waste are excluded and shown on their own lines.
- **Cash, card, platform and bank-transfer sales:** net sales split by payment allocation. They must add up to net sales.
- **VAT:** shown as a separate line, extracted from net sales.
- **Consumption:** menu value of food settled to beneficiaries. Not part of net sales.

```
Expected cash = Opening cash + Cash sales + Cash pay-ins − Cash refunds
                − All cash-outs (including confirmed owner and partner withdrawals)

Variance = Counted cash − Expected cash
```

Cross-check shown to the owner, using only physical evidence:

```
Evidence-based sales = Card Z totals + Platform totals + Bank transfers
                       + (Counted cash − Opening cash) + Cash-outs − Pay-ins + Cash refunds
```

If evidence-based sales are lower than SALMA's net sales, money is missing. If they are higher, sales were taken without being rung up.

### 10.3 Net sales: calculated, with an optional declared figure

- SALMA calculates net sales from receipts. The cashier can never replace the receipt list or the calculated totals with a typed number.
- One optional field, "Declared net sales", lets the cashier or owner type the figure they believe is right. SALMA stores it, shows the difference from the calculated figure, and raises an alert if they differ.
- The declared figure never changes any calculation.

### 10.4 Closing steps

1. **Header:** store, business date, shift number, start and end, cashier, terminal, opening cash, closing timestamp.
2. **Open-items check.** SALMA lists unpaid kitchen orders, pending approvals, unconfirmed owner withdrawals and unsynced offline devices. Each must be resolved or carried forward as an exception.
3. **Blind cash count.** The cashier enters notes and coins by denomination (AED 1000, 500, 200, 100, 50, 20, 10, 5; coins 1.00, 0.50, 0.25), and SALMA totals them. Expected cash stays hidden until the count is submitted. The count cannot be edited after expected cash is revealed; a recount is a new, recorded count.
4. **Card machines:** Z report photo and confirmed total per terminal.
5. **Delivery platforms:** day total and order count per platform terminal.
6. **Packaging count**, if enabled (10.9).
7. **Review screen** in the paper layout: receipt register, sales breakdown, named consumption, cash-outs, machines, platforms, cash reconciliation.
8. **Submit.**

### 10.5 Hard block rules

- **CLS-01** The cashier cannot change expected cash, net sales or any auto-filled register.
- **CLS-02 Shortage block.** If counted cash is below expected cash beyond the tolerance (default AED 5, owner-configurable), SALMA refuses to mark the shift reconciled and shows, in the user's language:

  > «لا يمكن اعتماد الإقفال: حسب الفواتير المسجّلة اليوم يجب أن يكون في الدرج X درهم، والمبلغ المعدود Y درهم، والعجز Z درهم.»
  >
  > "Cannot approve: today's recorded receipts require AED X in the drawer; you counted AED Y; shortage AED Z."
- **CLS-03 What the cashier can then do:**
  - recount (a new, recorded count);
  - add a missing documented cash-out with evidence (it goes to the owner for approval);
  - submit with a recorded shortage and a written explanation.
- **CLS-04 Shortage status.**
  - A shift submitted with a shortage gets the status "Closed with shortage, pending owner".
  - The shortage is attributed to the shift's cashier and stays in history permanently.
  - It triggers a critical alert.
- **CLS-05 Likely causes.** SALMA lists likely causes: orders pending approval, unconfirmed owner withdrawals, card payments rung as cash, cash-outs entered after the count.
- **CLS-06 Provisional handover.** Allowed, so the restaurant can keep working, but an unreconciled shift is never labelled reconciled.
- **CLS-07 Surpluses** are recorded the same way. A repeated surplus is also a warning sign.

### 10.6 Receipt register

Columns: row number, receipt number, order number, time, source, type, employee, device, car reference, amount, payment method, payment status, kitchen status, cancellation or refund status, notes. Generated by the system and filterable by the owner.

### 10.7 Approval and versions

- The flow is: cashier submits → automatic reconciliation → owner review → final close.
- The supervisor may review and comment, but only the Master Owner, or a user holding the "clear a cash shortage" right, clears a shortage.
- Each step is recorded.
- A submitted closing cannot be edited; a correction creates a new version with full history.

### 10.8 Closing PDF

- Printable, Arabic and English, in the familiar order:
  1. header (restaurant and date);
  2. table of cash-outs (فواتير اليوم);
  3. table of named consumption (مبيعات اليوم) with notes;
  4. net sales;
  5. card machines, with each Z total;
  6. platforms;
  7. cash block (yesterday, movements, expected, counted, variance);
  8. cashier submission and owner acknowledgment.
- A second page carries the receipt register.
- PDF totals must equal database totals exactly.

### 10.9 Packaging count (optional; owner decides)

- At closing, the cashier counts cups by size, lids and delivery bags.
- SALMA compares packaging used with drinks and items sold, plus consumption and waste.
- A persistent gap points to sales that were not rung up. For a drive-through café this is the cheapest strong control available.

---

## 11. Audit, reconciliation, AI, alerts, dashboard, permissions, reports, inventory

### 11.1 Immutable audit log

- **LOG-01 Append-only events** for: orders, receipts, payments, item changes, cancellations, refunds, discounts, kitchen prints, consumption, expenses, cash movements, shift open and close, Z report submission, delivery reconciliation, permission changes, logins and failed logins. Each event carries the fields in EVT-01, plus an integrity hash.
- **LOG-02 Hash chain.** Hash-chain the events per store and verify the chain on a schedule. A break raises a critical alert.
- **LOG-03 Database permissions.** The application's database role has INSERT and SELECT only on audit tables: no UPDATE, no DELETE.
- **LOG-04 Off-site copy.** Replicate the audit log off the VPS (for example to encrypted object storage) at least daily.
- **LOG-05 External witness.** Each day's chain-head hash is included in the owner's daily Telegram report. This makes his message history an independent copy that the server cannot rewrite.
- **LOG-06** Log privileged actions and direct database operations.
- **LOG-07 Search.** The owner can search any event by order, receipt, employee, device, date, amount or type.

### 11.2 Reconciliation engine

- **Sources compared:** receipts, orders, payments, refunds, cash movements, Z reports, platform statements, consumption, expenses, shift closings, kitchen events, and Loyverse data during the parallel run.
- **What it detects:**
  - paid receipts with no valid order;
  - kitchen orders with no financial outcome;
  - financial records with no kitchen event where one is required;
  - duplicates and missing receipt numbers;
  - unexplained cancellations and refunds;
  - cash shortages, card mismatches, settlement differences;
  - unapproved consumption and cash-outs without evidence.
- **Exceptions.** Every mismatch creates an exception with its evidence, classified as technical, operational, financial or suspicious. Do not treat every mismatch as theft.

### 11.3 Detecting sales that were never entered

Software cannot record an order nobody typed. Reduce and detect it this way:

- **Kitchen rule.** The kitchen prepares only from a SALMA ticket or KDS entry showing an order number. State this as an operating rule in the employee guide.
- **Customer receipt policy** (POS-08).
- **Packaging count** (10.9).
- **Ingredient usage** compared with recorded sales (11.9). Persistent stock loss on specific items points to unrecorded sales.
- **Pattern comparison.** Compare each employee's and shift's sales per hour, average ticket, cash-to-card ratio and drive-through share against the store's own history.
- **Before SALMA POS:** kitchen-print capture (5.5).
- **CCTV (optional, only if the owner asks):** event timestamps aligned with existing CCTV footage.

### 11.4 AI audit assistant

- **AI-01 Division of work.** Deterministic rules do all financial calculations and all blocking. AI is used for:
  - pattern analysis and anomaly detection;
  - plain-language explanations in Arabic and English;
  - receipt and Z-report OCR.
- **AI-02 Patterns to watch:**
  - repeated cancellation requests; cancellation after kitchen print or after payment;
  - unusual discounts; repeated refunds;
  - unusual or excessive consumption;
  - cash variances by employee;
  - missing card settlements; platform differences;
  - unusual sales patterns; repeated no-sale drawer openings;
  - inventory or packaging loss;
  - orders from unregistered or unusual devices; long offline periods; reprints;
  - payment-method changes.
- **AI-03 Daily briefing.** In Arabic, sent the morning after closing:
  - each store's key numbers;
  - the top anomalies, each with a link to its evidence;
  - pending approvals.
- **AI-04 Questions in Arabic.** The owner can ask, for example, «كم كانت مبيعات ركن المزاج أمس كاش؟» ("What were Rukn Al Mazaj's cash sales yesterday?").
  - The answer is computed by read-only queries and cites the records it used.
  - The assistant has no write access.
- **AI-05 Alert content.** Each alert carries: store, employee, device, order, time, amount, history, evidence, the reason it fired, and a suggested check.
- **AI-06 Limits.** The AI never:
  - accuses an employee;
  - changes a financial record;
  - approves a refund or cancellation;
  - overrides access control.
- **AI-07 Provider and data.** Model and provider are configurable through environment settings. Send the model only the data the analysis needs, never card data. Set a monthly cost cap, with an alert when it is approached.

### 11.5 Notifications

| Level | Events |
|---|---|
| Critical | Cancellation or refund request after kitchen print or payment; attempted unauthorized financial change; cash shortage above threshold; audit chain failure; suspicious privileged activity; receipt number gap; sale under an Owner login on a staff device; monitoring blind |
| High | Unpaid kitchen order past the time limit; unusual refunds; excessive consumption; unexpected platform settlement; card mismatch; unconfirmed owner withdrawal; device offline while others are online |
| Medium | Unusual discounts; inventory or packaging variance; unusual sales pattern; declared vs calculated net sales difference |
| Operational | Printer offline; device offline; pending sync; backup failure; service down |

- **NOT-01 Channels.**
  - In-app and web push. On iPhone, web push works only after the PWA is added to the Home Screen; include this in the owner guide.
  - Telegram bot for critical and high alerts. It works on a locked phone and does not depend on the browser.
- **NOT-02 Alert fatigue control.**
  - Critical: sent immediately.
  - High: sent immediately, grouped per 5 minutes.
  - Medium and operational: go to the digest.
  - Quiet hours per owner, which never apply to critical alerts.
  - Identical repeated alerts are grouped.
  - Every alert can be acknowledged, with a note.

### 11.6 Owner dashboard (mobile first)

- **Live tiles:**
  - total, gross and net sales across the three stores;
  - cash, card and platform sales; refunds; discounts;
  - consumption; expenses; owner and partner withdrawals;
  - expected vs counted cash; unreconciled shifts; pending approvals;
  - active employees; open and cancelled orders;
  - kitchen and printer status; settlement status; critical alerts.
- **Filters:** store, date, shift, employee, device, payment method, source, receipt number, transaction type.
- **Drill-down:** every number opens the records behind it.
- **Real time:** updates arrive over WebSockets or SSE.

### 11.7 Roles and permissions

- **Roles:** Master Owner, General Manager, Store Manager, Supervisor, Cashier, Kitchen, Accountant, Auditor (read-only). A role is only a starting template. The real access of each user is the set of rights the Master Owner has given them, enforced server-side on every request.
- **PRM-01 Permissions screen (Master Owner only).** A grid of users × rights × stores, with per-grant amount limit and expiry. Grant or revoke in one tap, with step-up authentication. Each user's page shows their current rights and the full grant history.
- **PRM-02 Approval rights are never in a role by default.** Every approval right listed in D-9 must be granted to a named person, so the owner always knows exactly who can approve what.
- **PRM-03 Approval checks.** At approval time the server checks four things: the approver holds the right, for that store, within the amount limit, and the grant has not expired. It also checks that the approver did not raise the request.
- **PRM-04 Changes are visible.** Every grant, revoke and expiry is an audit event and appears in the Master Owner's daily report.
- No role and no grant can delete history, edit the ledger, change expected cash or delete audit events.
- Nobody approves their own restricted action.

### 11.8 Reports

- Daily closing per store, plus consolidated.
- Sales by store, channel, payment method, hour, employee and item.
- Refunds, cancellations, waste and reprints.
- Consumption.
- Expenses by category and supplier; supplier balances.
- Employee balances (advances, personal accounts).
- Owner and partner withdrawals per person.
- **Monthly P&L per store:** net sales − cost of goods (estimated until inventory exists) − expenses − wages. Owner withdrawals are excluded.
- **VAT summary for the accountant:** output VAT from sales, and input VAT from supplier tax invoices with TRN.
- Every report exports to CSV, Excel and PDF.

### 11.9 Inventory and cost control (Phase 6)

- Products, ingredients, recipes, supplier purchases, stock movements, waste, damage, transfers between stores, physical counts.
- Deduct theoretical ingredient use when orders complete, including consumption and complimentary orders.
- Compare theoretical with counted stock, and flag unusual variance.

---

## 12. Engineering, deployment, testing, migration, acceptance

### 12.1 Architecture

- **Stack:**
  - Backend: Python 3.12+ with FastAPI.
  - Database: PostgreSQL with Alembic migrations; Redis where needed.
  - Frontend: React and TypeScript as a responsive PWA.
  - Real time: WebSockets or SSE.
  - Deployment: Docker Compose behind Nginx or Caddy.
- **Shape:** a modular monolith, unless there is a documented reason to split.
- **Server-side money.** All financial logic runs on the server. Money uses exact decimal types (`NUMERIC(12,2)` or integer fils), never floating point.
- **Time.** Store timestamps in UTC. Display them, and compute business dates, in Asia/Dubai per D-8.
- **Sales ledger with source adapters** (Loyverse first, SALMA POS later), so the closing does not care where sales come from.
- **Device integration.** Offline sync uses idempotency keys (7.6). Printing goes through the approach proven in KIT-02.
- **Language.** Arabic RTL and English on every screen, receipt and PDF.

### 12.2 Core data model (minimum)

**Entities:**
- **Organisation and access:** stores, users, user_store_roles, devices, sessions, attendance.
- **Shifts and catalogue:** shifts, drawers, items, variants, modifiers, price_lists.
- **Orders and kitchen:** orders, order_lines, kitchen_rounds, print_jobs.
- **Payments and receipts:** payments (allocations), receipts, receipt_sequences, refunds, approvals.
- **Consumption and cash:** beneficiaries, consumption, cash_movements.
- **Expenses and balances:** expenses, suppliers, supplier_invoices, employee_balances.
- **Cards and platforms:** terminals, z_reports, platform_accounts, platform_orders, platform_statements, settlements.
- **Closing:** closings, closing_versions, packaging_counts.
- **System:** alerts, audit_events, external_refs (Loyverse IDs), files (photos).

**Invariants, enforced in the database where possible:**
- The payment allocations of an order sum to its total after discounts.
- Posted financial rows are never updated. Corrections are reversal rows that reference the original.
- Every financial row has `store_id`, `business_date`, `created_by` and `device_id`.
- Receipt numbers are unique and gapless per store, allocated inside the payment transaction.

### 12.3 Security

- **Practice:** follow OWASP. That means:
  - strong password hashing;
  - individual accounts;
  - MFA for the Master Owner, approvers and privileged roles;
  - step-up authentication for approvals;
  - secure sessions and CSRF protection;
  - input validation;
  - rate limiting and lockout on PIN attempts;
  - server-side authorization on every request;
  - secrets kept outside source code;
  - least-privilege database roles;
  - dependency scanning;
  - a vulnerability test before go-live.
- Never expose the database to the internet.
- Never store card data.
- The owner holds the master credentials (VPS, domain, Telegram bot, Loyverse token). Document where each one lives.

### 12.4 VPS deployment

- **Inspect first** (Phase 0) and change nothing that already exists.
- **Isolation:** use an isolated project directory, containers, network and database.
- **Environments:** separate staging and production.
- **Operations:**
  - HTTPS;
  - automatic restart and health checks;
  - encrypted daily database backups stored off the server, with backup verification and a tested restore;
  - uptime monitoring with Telegram alerts;
  - log rotation and disk alerts;
  - a deployment guide.
- The platform must run without the development computer.

### 12.5 Mandatory tests

Write automated unit, integration, security and end-to-end tests. Report only tests you executed, with evidence.

**Orders and approvals**
1. An employee creates an order and submits it to the kitchen.
2. The employee tries to delete or cancel the submitted order: blocked, owner notified.
3. The owner denies: the original is preserved. The owner approves: a linked reversal is created.
4. An employee tries to cancel a paid receipt: blocked.
5. The owner approves a legitimate refund.

**Consumption and open orders**
6. Authorized consumption within the allowance passes; unauthorized consumption is blocked.
7. A kitchen order left unpaid past the limit raises an alert and blocks a reconciled closing.

**Cash and closing**
8. The cashier enters a cash-out; an owner withdrawal stays unconfirmed until the owner confirms it.
9. Daily closing with matching cash; with a shortage, the hard-block message is shown and the shortage is recorded.
10. The cashier tries to edit expected cash or net sales: impossible.

**Cards and platforms**
11. A Z report differs from the POS card total: exception raised.
12. A Talabat total differs from the entered orders, and a duplicate external order ID is caught.

**Printing and offline**
13. A printer fails, and the print is not reported as successful.
14. The POS loses connection, sells offline, reconnects and syncs with no duplicates.

**Access control and audit**
15. An employee tries to access another store, and tries to modify audit records: both blocked.
16. Tampering with the audit hash chain is detected.
17. The owner receives a critical alert on a locked iPhone.
18. Three stores operate at the same time.

**Business day and PDF**
19. Business day (D-8): sales at 23:30, 00:30 and 02:30, all before that night's closing, belong to the same business date. A sale after the closing belongs to the next date. No closing by 03:00 raises the "closing late" alert. At 05:00 an unclosed day becomes an exception.
20. The closing PDF equals the database totals, in Arabic and English.

**Operations**
21. An expense receipt is uploaded and its OCR fields are confirmed.
22. Shift handover between two employees.
23. A backup is restored into a test environment.
24. Access works from mobile, Sunmi and desktop.

**Phase 0 tripwire**
25. A refund in Loyverse produces an owner alert within 1 minute.
26. A gap in Loyverse receipt numbers produces an alert.

**Sample sheet and business day**
27. Re-entering the 1 Dec sample sheet gives expected cash 82, counted 54, shortage 28. Approval is blocked with the Arabic message.
28. The Z report printed at 01:18 matches the card payments of the same business day.

**Order and payment edge cases**
29. A pay-first drive-through order works. Adding an item after the kitchen print creates kitchen round 2.
30. Changing the payment method after payment requires approval.

**Device and approval security**
31. A device goes offline while the others stay online: alert. A device's local data is wiped: re-registration is required.
32. An approval requires step-up authentication. An approval from an unregistered device is refused.

**Anomaly checks**
33. An overtime cash-out without matching attendance raises an alert.
34. An unconfirmed owner withdrawal counts as a shortage risk until it is confirmed.
35. An AI answer to an Arabic question equals the direct query result, and the AI cannot change any record.
36. A packaging-count mismatch raises an alert.

**Permissions (D-9)**
37. The Master Owner grants the right "approve refund" to a store manager for OFF CAFE, up to AED 50.
   - The manager approves a 40 refund at OFF CAFE: allowed.
   - The same manager tries a 60 refund, a refund at LATE NIGHT, their own request, and a request after the grant has expired: each one is refused.
   - Every attempt is logged.
38. A user who is not the Master Owner tries to grant or change a right: refused, and the Master Owner is alerted.

### 12.6 Migration and parallel run

- Keep Loyverse running. Import history through the official API, keeping source IDs.
- Pilot SALMA's POS at OFF CAFE first.
- Never ring the same live sale in both systems.
- During the pilot, SALMA is the live POS at the pilot store and Loyverse stays live at the other two.
- Compare SALMA's totals against Z reports, platform totals and counted cash.
- Cut over the next restaurant only after 7 consecutive reconciled business days and the owner's approval.
- Keep a documented rollback to Loyverse for each store.

### 12.7 Deliverables

- **Audit and specifications:**
  - existing-system audit and the 7,000/5,000 report;
  - architecture; database schema; API specification;
  - permission model;
  - reconciliation, daily closing and fraud-detection specifications.
- **Security, migration and testing:** security assessment; migration plan; test plan and results.
- **Guides:**
  - VPS deployment guide;
  - owner guide (Arabic);
  - employee guide (Arabic and English, with screenshots).
- **Working files:** `STATUS.md`, `DECISIONS.md`, `ASSUMPTIONS.md`, `docs/TRACEABILITY.md`.
- **Per phase:** a status report.

### 12.8 Final acceptance

- Three restaurants are configured. Every employee has a personal login, and there are no shared or Owner logins on staff devices.
- Every order shows its creator, device, time, car reference where relevant, kitchen history, payment and any cancellation attempt.
- No order can be cancelled after a kitchen print without approval from a user holding that right, and every attempt alerts the owner.
- **Cash:** expected cash is calculated, the count is blind, and a short count cannot be closed as reconciled.
- Each card terminal and each delivery platform reconciles independently.
- **Consumption and cash-outs:** consumption is recorded per beneficiary. Expenses, overtime, advances, reimbursements and owner withdrawals are separate and evidenced.
- The digital closing and its PDF replace the paper sheet, in Arabic and English, at all three stores.
- Discrepancies are visible with their evidence, and AI alerts link to that evidence.
- The owner monitors everything live from an iPhone through one secure link, and receives critical alerts on Telegram.
- SALMA runs continuously on the VPS. Backup and restore are tested, and the migration reconciliation is documented.

---

## 13. Assumptions to confirm with the owner

The agent proceeds on these defaults and asks the owner to confirm each one during Phase 0.

- [ ] Menu prices include 5% VAT.
- [x] **Approval rights** are part of the permissions system and are granted by the Master Owner from his main account (D-9). Confirmed 2 Dec 2026.
- [x] **Closing time.** All stores close daily between 00:00 and 03:00. Late-closing alert at 03:00, hard cutover at 05:00 (D-8). Confirmed 2 Dec 2026.
- [ ] **Partners.** Who the Master Owner marks as partners for withdrawals (Boss Ali / Abohamid? Boss Abdullah? the third "Boss" on the sheet?). The owner sets this in the app.
- [ ] The "names" column on the paper sheet (total 212 on 1 Dec) is food taken without payment, not cash sales.
- [ ] "Net daily sales" on the paper sheet is copied from a Loyverse report, not calculated by the cashier. Which report, which device, which time window?
- [ ] Talabat, Noon and BeanZ sales are not rung into Loyverse today and are not part of the paper sheet's net sales.
- [ ] A car plate is required on every drive-through order.
- [ ] The cash shortage tolerance is AED 5, and the unpaid kitchen order alert fires after 30 minutes.
- [ ] Cashiers may give no discount without approval.
- [ ] Staff meal allowance per employee per day: the owner sets it (default none: every item needs approval).
- [ ] Second channel for critical alerts: Telegram.
- [ ] Pilot store for SALMA's POS: OFF CAFE.
- [ ] RUKN AL MAZAJ and LATE NIGHT use the same closing sheet layout as OFF CAFE.
- [ ] Packaging count at closing: enabled or not, and which items (cups by size, lids, bags).
- [ ] Customer receipt policy sign ("No receipt? Your order is free"): yes or no.
- [ ] Cash rounding rule, if any.
- [ ] VAT treatment of free staff and management meals: per the accountant.
