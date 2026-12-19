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

The pharma apps follow the business chain, top to bottom:

| Order | App | Department | Sections inside the app |
| --- | --- | --- | --- |
| 1 | Command Centre | Management | one list of what needs attention |
| 11 | Quality | Quality Assurance | Batch Records, Recall Trace |
| 13 | Sales Channels | Sales | Channel Orders, Intake Issues, Settlements, Configuration |
| 15 | Courier COD | Logistics and collections | Operations (Pipeline, Work Queue, Shipments); Collections (COD Ageing, Remittances, Statement Uploads, Entries to Post); Configuration |
| 20 | Reconciliation | Finance | Exception Queue, Reconciliation Runs |
| 22 | Distribution Partner | Finance | Stock Roll-forward, Commercial Model |
| 30 | Tax Centre | Tax | Blocked, Tax Events, SKU Classification Register, Tax Rules |
| 90 | Pharma Admin | Administration | Source Events |

Purchase, Inventory, Sales and Invoicing are Odoo's own apps and keep Odoo's own position in the list.
Every pharma app has its own icon.

### Who sees which app

A person sees the apps of their department only. Departments are groups in `pharma_core`
("Pharma Department: ..."); they control app visibility and grant no extra right on records.

| Department or role | Apps |
| --- | --- |
| Any pharma user | Command Centre (only the lines of their own department) |
| Quality (QC Analyst, QA Release Approver) | Quality |
| Sales | Sales Channels |
| Logistics | Courier COD |
| Finance Controller | Sales Channels, Courier COD, Reconciliation, Distribution Partner, Tax Centre |
| Tax (Tax Approver) | Tax Centre |
| Management, Auditor | every app except Pharma Admin |
| Administrator | every app |

Record access follows the same split: a department reads its own records only, Finance also reads what its
apps show, and Management reads everything but changes nothing. Two exceptions, on purpose: any pharma user can
raise and read reconciliation exceptions, and the tax gate and the delivery quality gate still work for sales
and warehouse staff, who get the business message without being able to open the underlying records.

### Returns

A COD parcel that comes back after the cash was collected:

1. Warehouse receives the return with Odoo's own Return. Goods of a QC-required product land in **Returns
   Quarantine**, outside sellable stock. Only a QA Release Approver can move them back into stock.
2. Finance raises the return refund on the parcel: a **draft** credit note against the order's invoice.
3. An accountant posts the credit note. On posting, the order's tax events are reversed by new events.
4. The accountant pays the refund with Register Payment. The parcel shows **Refunded** only when the credit note
   is settled and the collected cash no longer sits on the customer's account.

## 4. Rules that are not decided (never assumed in code)

Distribution partner contract (buy-sell, consignment, agency); marketplace commission rates (entered per settlement, never hardcoded); tax rates (only approved, effective-dated rules); chart of accounts and period-lock policy; manufacturing scope.

## 5. Evidence

`pharma_e2e_tests` runs the whole chain as one test on a throwaway database: purchase order, partial receipt into quarantine, vendor bill and payment, channel order, tax gate, quality gate, delivery, invoice, recall trace and Command Centre. Result 2026-12-19, local Odoo 19: full pharma suite `0 failed, 0 error(s) of 337`. Not run on the VPS.

## 6. Added on 2026-12-19 (second round)

| Area | What the system now does | Who acts |
| --- | --- | --- |
| Company | One legal entity, one currency. Every pharma record carries its company; amounts are currency fields; a user of another company sees nothing | system |
| Manufacturing | Odoo's own Manufacturing. An order cannot be completed with a material lot that Quality has not released or that has expired. The finished lot starts in quarantine. The recall trace follows a lot through production in both directions | Production, Quality |
| Bank | A posted courier remittance is matched to the one incoming bank statement line that quotes its slip reference. The bank amount comes from that line and cannot be typed over. No line, or several, means no match | Finance |
| Month-end | One record per month. Months close in order, never with draft entries inside. Closing sets Odoo's own lock date. Reopening needs a reason and a second Finance Controller | Finance |
| Chart of accounts | `pharma_pk_chart` applies Odoo's Pakistan chart to a company that has no journal entries yet. Staging keeps its generic chart because it already has entries. The accountant reviews accounts and default taxes before go-live | Administrator, accountant |

`pharma_e2e_tests` now runs two chains. The second: material receipt into quarantine, release, manufacture, finished
lot quarantine and release, cash-on-delivery sale, delivery, invoice, courier collection applied to the invoice,
return into Returns Quarantine, refund by credit note and payment, recall trace through production, QA puts the
returned goods back, month close and reopen.

## 7. Order to cash across channels (added 2026-12-19)

Every confirmed order is paid through one of three routes, and the **Order Settlement** board (Reconciliation app)
shows each order on one line with the single thing still missing.

| Route | Money path | Where the control sits |
| --- | --- | --- |
| Cash on delivery | customer -> courier -> remittance -> bank | parcel, remittance with bank line, collection entry applied to the invoice |
| Marketplace payout | customer -> marketplace -> statement -> bank | statement with one line per order, bank line, settlement entry applied to the invoices |
| Direct payment | customer -> bank | Odoo's own payment on the invoice |

Board stages: not invoiced; with the courier, not delivered; delivered, cash still with the courier; waiting for the
channel payout; waiting for customer payment; money received, not applied to the invoice; returned; settled.

A marketplace statement lists its orders. It is matched to channel orders by reference, to the bank by its statement
reference, confirmed by Finance, booked as a draft entry (payout, commission, fees, tax withheld, explained
difference; one customer credit per order), posted by an accountant and applied to the orders' invoices.
Commission, fees and tax withheld are booked as printed on the statement, never calculated.

**Channel Performance** compares channels per order month: orders, returns, order value, what the channel kept,
what was paid, what is still open.

