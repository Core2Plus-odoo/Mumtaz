# Medics Labs Odoo 19 ERP: end-to-end gap list (19 Dec 2026)

Basis: branch `pharma-erp-v0.1` (head `5ffb810`, 21 Nov 2026), `docs/erp/project/BACKLOG.md`, `STATUS_AND_CHANGELOG.md`, and the earlier Operating Model & Pilot Blueprint chat (18 Nov). Nothing below was executed in this session; no Odoo test was run.

## 0. Blocker: code that is not in the repository

The 18 Nov chat reports these as built and tested. They are on **no** branch of `Core2Plus-odoo/Mumtaz`, and `main` has no pharma module at all (REPO_MAP.md still says "No pharma module exists").

| Module | Purpose |
| --- | --- |
| `pharma_quality_release` | Quarantine zones, QC release gate |
| `pharma_channel_hub` | Shopify, Odoo website, Daraz Dropship/Express, B2B intake; master SKU; settlement statements |
| `pharma_command_centre` | Exception-only "Needs attention" dashboard |
| 230-test pilot | Purchase to QC to manufacture to release to sale to settlement to tax to bank rec |

**Update, same day:** the three modules were rebuilt from the blueprint as new modules (`pharma_quality_release` 11 tests, `pharma_channel_hub` 9, `pharma_command_centre` 3). Full pharma suite on a real Odoo 19: `0 failed, 0 error(s) of 246 tests`, local only, not on the VPS. If the originals exist on the VPS, compare before merging; the 230-test pilot was not rebuilt.

Action (original): confirm whether these live only on the VPS (`/opt/mumtaz`, `mumtaz_pharma`) or in a sandbox. Recover them into a branch before building anything that depends on them. Building them again would duplicate work.

## 1. Process coverage (end to end)

| Stage | State | Gap |
| --- | --- | --- |
| Procure to pay | Evidenced locally | PHA-P2P-001: PO, partial receipt, bill, payment pass in `pharma_e2e_tests`; AP subledger vs control account not yet checked |
| Quality and batch release | Missing from repo | See section 0 |
| Manufacturing / BOM / batch costing | Not in any branch | No module, no spec. Needs a decision: native `mrp` or not |
| Inventory: lots, expiry, recall | Built (local tests) | `pharma_lot_control`: FEFO default, expired-lot hard block, recall trace. Not on the VPS |
| Order intake (multi-channel) | Missing from repo | See section 0 |
| Order to delivery to invoice | Evidenced locally | PHA-REQ-L2C-003: a posted COD collection entry is matched to the parcel's customer invoices (8 tests, 2026-12-19); the link is per invoice, not per invoice line; return refund built and tested locally 2026-12-19 (PHA-RET-001) |
| COD collection, remittance, settlement, reversal | Built, local tests only | Flow layer and reversal not run on the VPS (OPS-001..003) |
| Returns | Not started | PHA-RET-001: refund entry and tax-event reversal |
| Freight validation | Not started | PHA-FRT-001: needs rate-card structure |
| Tax (PK withholding, sales tax) | Built | No SKU linked to a rule on live data; classification template is blank (PENDING_EVIDENCE) |
| Bank import and matching | Not started | PHA-FIN-002 |
| Period lock, chart of accounts | Blocked on decisions | PHA-FIN-001 needs D-006, D-011 |
| Distribution partner stock | Built, tests only | Never run on a real stock location; M&P contract terms unconfirmed |
| Reporting and BI | Not started | BI-001: metric dictionary, drillable role dashboards |

## 2. Security and control gaps (P1)

PHA-SEC-001 company scope (needs D-003), PHA-SEC-002 Auditor role done (`pharma_auditor`, 4 tests); Operations write surface on exceptions and the written segregation-of-duties matrix still open, PHA-SEC-003 review of 33 `sudo()` call sites, PHA-SEC-004 audit trail for process mode, courier accounts and deductions, PHA-MON-001 Monetary fields with currency.

## 3. Evidence gaps (P0, unblock everything)

OPS-001 `stage.sh test-combined` (target above 189 passing), OPS-002 `rehearse-upgrade`, OPS-003 owner-approved upgrade, verify and smoke, OPS-004 browser check, UAT-001 owner pass of C1-C17. No pharma module is Accepted. PHA-CI-001 CI workflow is still not written.

## 4. Recommended order

1. Recover the three missing modules and the pilot into a branch (section 0).
2. OPS-001 to OPS-004 on staging, owner go required for the upgrade.
3. Gate-0 decisions D-001..D-012, in particular D-003 (company scope), D-005 (lots/expiry), D-006 and D-011 (chart, period lock).
4. PHA-L2C-001 reference slice. The parcel to invoice match is built and tested locally; it still needs the VPS run and UAT.
5. PHA-INV-001, PHA-P2P-001, then manufacturing spec.
6. PHA-REC-001 checks REC-1..8, then BI-001 dashboards.
7. PHA-SEC-001..004 and PHA-MON-001 before any production data.

## 5. Not decided (do not assume)

M&P distribution contract (buy-sell, consignment or agency), Daraz commission rates, storefront choice (Shopify or Odoo website, both kept), PK chart of accounts, manufacturing scope.

## Update 2026-12-19 (later)

Built and tested locally: company scope and currency fields, month-end close, Pakistan chart setup, manufacturing controls, bank-line matching. Still open: staging keeps the generic chart (it already has entries; the Pakistan chart is for the production database); inventory valuation policy (D-005); approval bands (D-007); bank feed vs file import (D-008); backup and restore drill (D-010); UAT C1-C17; freight validation against rate cards.
