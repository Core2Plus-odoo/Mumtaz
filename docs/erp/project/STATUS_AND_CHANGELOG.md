# Implementation status, requirements traceability and change log

As of 2026-11-20. Scale (blueprint §23): **Not started / In progress / Evidence provided / Accepted / Exception approved**. *Accepted* needs a signed UAT; **no pharma module is Accepted** (UAT-001 not run).

## 1. Status by module (pharma tenant)

| Module | Version | Status | Executed evidence | What is NOT evidenced |
| --- | --- | --- | --- | --- |
| `pharma_core` | 19.0.1.0.1 | Evidence provided | in the 189/189 run | company scope; auditor role |
| `pharma_pk_tax_core` | 19.0.1.1.3 | Evidence provided | 176/176 and 189/189 runs | live data on the tax-link gate (no rule linked) |
| `pharma_reconciliation_hub` | 19.0.1.0.3 | Evidence provided | 189/189 | bank import; Operations write surface |
| `pharma_partner_stock` | 19.0.1.0.0 | Evidence provided (tests) | 176/176 | never run on a real stock location |
| `pharma_courier_cod` | 19.0.1.1.3 | Evidence provided (local) | ledger on the VPS to 1.0.0; flow layer: 92 tests green locally 2026-11-21 | flow layer not yet on the VPS |
| `pharma_courier_cod_accounting` | 19.0.1.5.0 | Evidence provided (local) | 1.4.0 invoice match (collection entry applied to the parcel's invoices, unmatch, reversal blocked while matched): 8 tests green 2026-12-19; entries live on the VPS; 64 tests green locally 2026-11-21 incl. reversal, strict order, Entries to Post, kind tag + migration | 1.2.0 and 1.3.0 not yet on the VPS |
| `pharma_quality_release` | 19.0.1.2.0 | Evidence provided (local) | 14 tests green, real Odoo 19, 2026-12-19; receipt opens a quarantine batch | not on the VPS; no UAT; second company not tested |
| `pharma_channel_hub` | 19.0.1.0.3 | Evidence provided (local) | 9 tests green, 2026-12-19 | not on the VPS; no live channel connected; commission rates intentionally not coded |
| `pharma_command_centre` | 19.0.1.0.2 | Evidence provided (local) | 3 tests green, 2026-12-19; full pharma suite `0 failed, 0 error(s) of 286` (2026-12-19, local Odoo 19; 276 on the VPS at `25c1ceb`); department groups decide which apps a person sees (upgrade from `fcf2bf2` rehearsed locally, 7 tests green after it) | not on the VPS; browser view not checked |
| `pharma_lot_control` | 19.0.1.0.1 | Evidence provided (local) | 5 tests green, 2026-12-19: FEFO default, expired lot hard block, recall trace | not on the VPS; FEFO set on the main stock location only |
| `pharma_auditor` | 19.0.1.0.1 | Evidence provided (local) | 4 tests green, 2026-12-19: read-only on all 20 business models, exclusive of acting roles | not on the VPS; menus of apps outside this list not extended |
| `pharma_e2e_tests` | 19.0.1.0.0 | Evidence provided (local, tests only) | 1 chain test green, 2026-12-19: purchase, partial receipt, quarantine, bill, payment, tax gate, channel order, QC gate, delivery, invoice, recall | never install on staging or production |
| `pharma_accounting_hardening` | 19.0.1.1.0 | Evidence provided | live, controls verified | none |
| `pharma_demo_data`, `pharma_courier_cod_demo`, `pharma_website_demo` | 1.1.1 / 1.3.0 / 1.1.0 | Evidence provided (local) | 1.3.0 seeding and its migration ran in the local upgrade rehearsal | not yet on the VPS |
| App-per-area menus, `stage.sh rehearse-upgrade`, `upgrade [module]` | n/a | Evidence provided (local, menus) | menus: real upgrade from `6b09f6d` passed locally 2026-11-21 | the `stage.sh` commands themselves **NOT RUN** on the VPS |
| Environment `mumtaz_pharma` | n/a | Staging, demo mode | last verify 2026-11-18 | state after pending slices unknown |

## 2. Requirements traceability (summary)

Process → requirement → entity/field → UI → permission → test, kept in [REQUIREMENTS_REGISTER.csv](REQUIREMENTS_REGISTER.csv) (26 items, all `Draft`) and, for the built COD process, in [PROCESS_LINKAGE_MATRIX.md](../architecture/PROCESS_LINKAGE_MATRIX.md) with the tests named in each module's `tests/`. Retro-fitting requirement IDs onto the 231 existing test methods is backlog DOC-002; today the link is by test name and the presenter-script IDs (T1–T10, R1–R7, P1–P3, S1–S3, C1–C17).

## 3. Pending tasks (ordered)

1. OPS-001 `test-combined` → 2. OPS-002 `rehearse-upgrade` → 3. OPS-003 owner-approved upgrade, verify, smoke → 4. OPS-004 / UAT-001 owner browser pass → 5. Gate-0 decisions D-001..D-012 → then the P1 backlog.

## 4. Change log (branch `pharma-erp-v0.1`, newest first, selected)

| Date | Commit | Change | Verified? |
| --- | --- | --- | --- |
| 2026-11-21 | `8204b42` | Base flow tests assert base rules directly | 0 failed of 222, local |
| 2026-11-20 | `8db4cff` | COD process flow: stage, next step, owner, queues, strict order, Entries to Post | local 222/222 after the test fix; **VPS NOT RUN** |
| 2026-11-20 | `f687c3b` | One app per area; `rehearse-upgrade` | static only, **NOT RUN** |
| 2026-11-18 | `a3f31ba`, `7d30d2b` | Reversal of posted entries; `upgrade [module]` | static only, **NOT RUN** |
| 2026-11-18 | `d95ab00` | Collection entry (1c) | **189/189**, live |
| 2026-11-18 | `b8a61d4` | Settlement entry (1b) | **148/148**, live |
| 2026-11-18 | `84beb56`, `3ecb8c8`, `bf79bd4` | Partner stock; tax-link; hide support button | **176/176**, live |
| 2026-11-18 | `4ab0787`, `21263ee`, `2f7c180` | Courier COD ledger + statement upload; seeder `_order` shadow fix; neutralize flag fix | 130 tests: first run 129 + 1 test defect (fixed), then green; live |
| 2026-11-18 | `85250eb`, `f498fda` | Accounting kit review, hardening module | 62/62, live |
| 2026-11-18 | `3f3a546`, `7a48c39` | Wellness storefront, demo seeder | 54/54, live |
| 2026-11-18 | `c9a8605` … `8757c5c` | Pharma ERP v0.1 and the staging kit | 34/34, live |
| 2026-11-20 | *(this change set)* | `docs/erp/` audit, architecture, standards, roadmap, backlog | documentation only |

Defects found and fixed along the way (kept for lessons): seeder helper `_order` shadowed a reserved model attribute (module failed to load); neutralize flag compared against `True` while Odoo stores `true` (cron stayed active); a hardening test asserted on a comment; demo logins collided with test fixtures; `stage.sh` heredoc and quoting defects. The accounting hardening was found uninstalled once, cause not established, now surfaced by `verify`.

- 2026-12-19: per-department record access; return refund (draft credit note, tax-event reversal on posting) and Returns Quarantine. Local only: `0 failed, 0 error(s) of 286`; upgrade from the deployed version rehearsed locally. Not on the VPS.
- 2026-12-19 (later): one company and Monetary amounts (PHA-SEC-001, PHA-MON-001); Pakistan chart setup and month-end close (PHA-FIN-001); manufacturing controls; bank-line matching for remittances (PHA-FIN-002); second end-to-end chain; flake8 and bandit clean on `addons/`. Local: `0 failed, 0 error(s) of 311` with 18 pharma modules; upgrade from the deployed version rehearsed locally (23 tests green after it). Decisions taken by the owner: D-003 one entity PKR; D-006 Odoo Pakistan chart; D-011 monthly lock; D-002 manufacturing in scope.
- 2026-12-19 (evening): order lines on channel settlements, order settlement board, channel performance, channel settlement accounting with bank matching, third end-to-end chain. Local: `0 failed, 0 error(s) of 327` with 20 pharma modules; upgrade from the deployed version rehearsed locally (24 tests green after it).
- 2026-12-19 (night): revenue authority and Active Taxpayers List status on tax rules; `pharma_pk_withholding` (withholding register, partner tax identity, automatic entries from courier slips and marketplace statements, comparison with approved rules); `docs/pharma/PAKISTAN_TAX_COMPLIANCE.md`. Local: `0 failed, 0 error(s) of 337` with 21 pharma modules; upgrade from the deployed version rehearsed locally (25 tests green after it). FBR digital invoicing not built.
- 2026-12-19 (late): Command Centre opens on a launchpad: the business chain as steps, live tiles per step counted with the user's own rights, and the needs-a-decision list. Local: `pharma_command_centre` 0 failed, 0 error(s) of 6 tests; screen opened in a headless browser without console errors.
- 2026-12-19 (navigation and demo story): launchpad steps list their working screens; a home button on every screen returns to the launchpad; sale orders and parcels show an order journey bar (order, invoice, delivery, cash, settled) whose steps open the records behind them. Order settlement board: an own-website or distributor order is now "paid directly", not "waiting for a channel payout". New `pharma_story_demo` (fictional): three channels, orders at every settlement stage, three marketplace statements, legal entities for the withholding register, four material lots (one per quality outcome), a purchase order, a manufacturing order, the month-end close. Local: `0 failed, 0 error(s) of 344` with 22 pharma modules on a fresh database; screens opened in a headless browser without console errors. No local upgrade rehearsal from the deployed version this round.
- 2026-12-19 (settlement reversal): a channel settlement's journal entry can be reversed by Finance with a reason (draft deleted, posted entry reversed by a new entry, never while applied to invoices); a COD parcel returned after the cash was collected can now have a collection entry, so its refund can complete; the demo story ships the orders it says were delivered. `docs/pharma/GAP_LIST.md` section 1 rewritten to the current state.
- 2026-12-20 (department workspaces): new `pharma_workspace`. Command Centre opens on "My Work": each department (Quality, Sales, Logistics, Finance, Tax) sees only its own queues, the selected item's key figures and the actions its role allows, run in place through the existing business methods with the user's own rights; the full record opens in a dialog. Admin and Management also get the chain overview. Fiori-style backend theme. Fixes: Finance could not read a parcel's refund or invoice-match status without Accounting rights (computed as superuser, display only); month-end demo seeder skipped every second month. Local: full suite 352 tests with one failure (auditor expected the app name), fixed and the affected modules rerun at 0 failed, 0 error(s) of 20.
