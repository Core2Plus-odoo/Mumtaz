# Medics Labs ERP: business operating flow and app structure

One chain, one owner per step, one app per department. Native Odoo is used wherever it covers the step (standard-first); `pharma_*` modules add only what Odoo Community lacks. Status uses the evidence scale of `STATUS_AND_CHANGELOG.md`: nothing here is Accepted until the owner signs a UAT.

## 1. The chain

| # | Step | Department (app) | Owner role | Module | Control point |
| --- | --- | --- | --- | --- | --- |
| 1 | Procure materials and packaging | Purchase | Operations | native `purchase` | PO approval; three-way match (PHA-P2P-001) |
| 2 | Receive into quarantine | Inventory | Operations | native `stock` + `pharma_quality_release` | A QC-required lot from a supplier or production opens a quarantine batch automatically; the receiver cannot release it |
| 3 | Test and release | Quality | QC Analyst, QA Approver | `pharma_quality_release` | Maker-checker: tester cannot release; failed or pending test blocks release |
| 4 | Manufacture | Manufacturing | Operations | native `mrp` | Scope not decided; no custom module |
| 5 | Keep stock by lot | Inventory | Operations | native `stock`, `product_expiry`, `pharma_lot_control` | FEFO by default; unreleased or expired lot cannot be delivered; recall trace by lot |
| 6 | Take orders from every channel | Sales Channels | Operations | `pharma_channel_hub` | Idempotent intake; unmapped SKU blocks the order and raises an issue |
| 7 | Tax at order and invoice | Finance | Tax Approver | `pharma_pk_tax_core` | Approved rules only; unclassified SKU blocks posting |
| 8 | Deliver and collect cash | Courier COD | Operations, Finance | `pharma_courier_cod`, `pharma_courier_cod_accounting` | Strict order; accountant posts; reversal not edit |
| 9 | Marketplace settlement | Sales Channels | Finance | `pharma_channel_hub` | Expected net vs received net; variance needs an explanation |
| 10 | Reconcile | Reconciliation | Finance | `pharma_reconciliation_hub` | Exceptions have an owner; second controller closes |
| 11 | Distribution partner stock | Reconciliation | Finance | `pharma_partner_stock` | Derived from stock moves; scenario gate |
| 12 | Close and report | Finance | Finance Controller | native `account` + Command Centre | Period lock (PHA-FIN-001, open) |
| 0 | Manage by exception | Command Centre | Management | `pharma_command_centre` | Shows only what needs a decision, each line drills to its records |

## 2. Roles

Existing: Operations User, Finance Controller, Tax Approver, Administrator (`pharma_core`). Added by `pharma_quality_release`: QC Analyst, QA Release Approver. Segregation: Tax Approver is separate from Finance; QA Approver is separate from QC Analyst; a record's maker cannot be its checker.

Added: Pharma: Auditor (`pharma_auditor`), read-only on every pharma record and exclusive of every acting role.

## 3. App order in the switcher

Command Centre (1), Sales Channels (10), Quality (12), Courier COD (15), then existing reconciliation and admin apps. Purchase, Inventory, Manufacturing and Accounting stay native.

## 4. Rules that are not decided (never assumed in code)

Distribution partner contract (buy-sell, consignment, agency); marketplace commission rates (entered per settlement, never hardcoded); tax rates (only approved, effective-dated rules); chart of accounts and period-lock policy; manufacturing scope.

## 5. Evidence

`pharma_e2e_tests` runs the whole chain as one test on a throwaway database: purchase order, partial receipt into quarantine, vendor bill and payment, channel order, tax gate, quality gate, delivery, invoice, recall trace and Command Centre. Result 2026-12-19, local Odoo 19: full pharma suite `0 failed, 0 error(s) of 259`. Not run on the VPS.
