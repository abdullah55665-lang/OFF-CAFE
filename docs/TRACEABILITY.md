# TRACEABILITY

Requirement IDs from `SALMA_MASTER_PROMPT_v3.md` → where they live → how they are tested.

**Status values**
- **tested**: built, with an automated test.
- **built**: built and exercised in the browser walkthrough, with no dedicated automated test.
- **partial**: part of the requirement is built.
- **not started**

**Module paths**
- `bd` = `backend/app/services/business_day.py`
- Every other module path is relative to `backend/app/`, or to `frontend/src/` for pages.

## Owner decisions

| ID | Module | Test | Status |
|---|---|---|---|
| D-1 | `services/orders.py`, `services/approvals.py` | test_02_03, test_04_05 | tested |
| D-2 | `services/orders.py` `remove_line` | test_remove_item_before_kitchen… | tested |
| D-3 / OWN-01..03 | `services/cash.py`, `services/closing.py` | test_27, test_34 | tested |
| D-4 / CLS-01 | `services/closing.py` (declared figure never used in a calculation) | test_09 | tested |
| D-5 / D-6 / ACC-01..04 | `api/auth.py`, `deps.py` | test_lockout…, test_idle…, test_master_cannot_use_pin… | tested |
| D-7 / CLS-02..07 | `services/closing.py` `submit` | test_27, test_07, test_surplus… | tested |
| D-8 | `bd`, `services/jobs.py` | test_19 | tested |
| D-9 / PRM-01..04 | `services/permissions.py`, `api/admin.py` grants, Settings → Rights | test_37, test_38, test_own_request… | tested |

## Accounts, events and audit

| ID | Module | Test | Status |
|---|---|---|---|
| DEV-01..03 | `api/auth.py`, `api/admin.py` devices, `services/approvals.py` | test_32, test_master_cannot_use_pin… | tested |
| EVT-01..03 | `services/audit.py`, `api/pos.py` timeline | test_02_03 (timeline) | tested |
| LOG-01..04, 06, 07 | `services/audit.py`, `schema_guard.py`, `api/monitor.py` | test_15, test_16 | tested |
| LOG-05 | `services/reports.py` `send_daily_report` | walkthrough | built |
| STO-01..03 | `services/permissions.py`, `services/reports.py` | test_18, test_15 | tested |

## POS, kitchen and drawer

| ID | Module | Test | Status |
|---|---|---|---|
| POS-01..03 | `api/admin.py` menu, channel prices | test_12 (Talabat price) | tested |
| POS-04..07 | `services/orders.py` | test_drive_through…, test_receipts_are_gapless… | tested |
| POS-08 | receipts with VAT | test_04_05 | partial: "no receipt = free" sign is a policy |
| POS-09 | cash rounding | — | not started |
| POS-10..14 | `services/approvals.py`, `services/jobs.py` | test_02_03, test_07, test_approval_reminder_job | tested |
| KIT-01..05 | `services/orders.py`, `api/pos.py`, `tools/print_bridge.py` | test_01, test_13 | tested |
| DRW-01..02 | drawer kick via printer | — | not started |
| OFF-04 | `services/jobs.py` `check_devices` | test_31 | tested |
| OFF-01..03, 05 | offline queue | — | not started |

## Payments, cards and platforms

| ID | Module | Test | Status |
|---|---|---|---|
| PAY-01..04 | `services/orders.py` `pay`, `services/approvals.py` | test_payment_amount…, test_30 | tested |
| CRD-01..03, 05 | `services/closing.py`, `api/admin.py` terminals | test_11 | tested |
| CRD-04 | terminal integration | — | not started |
| DLV-01..03, 06 | manual intake, platform totals, alerts | test_12, test_12_platform_totals… | partial: no commission or settlement tracking |
| DLV-04..05 | statement import, platform APIs | — | not started |

## Consumption, expenses and shifts

| ID | Module | Test | Status |
|---|---|---|---|
| CON-01..05 | `services/orders.py` `settle_consumption`, `api/money.py` | test_06, test_manual_consumption… | tested |
| CSH-01..03, EXP-01, EXP-03..06 | `services/cash.py` | test_08, test_21, test_33 | tested |
| EXP-02 (OCR) | — | — | not started |
| SHF-01..03 | `services/cash.py` shifts | test_22 | tested |

## Closing, reconciliation and AI

| ID | Module | Test | Status |
|---|---|---|---|
| 10.1–10.8 | `services/closing.py`, `services/pdf.py`, `pages/Closing.tsx` | test_09, test_27 | tested |
| 10.9 packaging | — | — | not started |
| 11.2 reconciliation | `services/closing.py` `_post_submit_checks` | test_11, test_12 | tested |
| AI-01..07 | — | — | not started (needs AI key) |

## Notifications, reports and inventory

| ID | Module | Test | Status |
|---|---|---|---|
| NOT-01 | `services/notifier.py`, `services/alerts.py` | test_17 | partial: Telegram queue tested, no web push |
| NOT-02 | grouping | test_17 | partial: no quiet hours |
| 11.6 dashboard | `services/reports.py`, `pages/Dashboard.tsx` | test_18, walkthrough | tested |
| 11.8 reports | `services/reports.py`, `pages/Reports.tsx` | test_21 (supplier balance) | built |
| 11.9 inventory | — | — | not started |

## Phase 0 tripwire (Loyverse)

| ID | Module | Test | Status |
|---|---|---|---|
| TRP-01..04 | `services/loyverse.py`, `services/jobs.py` | test_25_26, test_webhook…, test_blind… | tested (mocked API) |
| AUD-01..06, 5.3 | Loyverse report + manual investigation | — | needs the real Loyverse token |
