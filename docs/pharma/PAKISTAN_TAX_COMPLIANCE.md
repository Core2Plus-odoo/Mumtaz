# Pakistan tax compliance: what the system does and what it leaves to the tax adviser

Prepared 19 December 2026. This is a design record, not tax advice. Every rate, threshold and due date must be
confirmed by the company's licensed tax adviser against the law in force on the day. The system is built so that
it cannot apply a rate nobody approved.

## 1. The rule the whole design follows

No tax rate is written in code. A rate exists only as a **tax rule** that names its revenue authority, its legal
reference, its evidence (the adviser's opinion), its effective dates and, where the law distinguishes, whether it
applies to a person on the Active Taxpayers List. One person drafts a rule and a different Tax Approver approves
it. An approved rule cannot be edited: it is end-dated and replaced.

## 2. Who collects what

| Authority | Scope in this system | In the system as |
| --- | --- | --- |
| FBR | Sales tax on goods; income tax and its withholding | authority `FBR` on rules, events and register entries |
| SRB, PRA, KPRA, BRA | Sales tax on services in Sindh, Punjab, Khyber Pakhtunkhwa, Balochistan, and its withholding | authority per province; a provincial rule is refused under FBR |
| ICT | Services tax in Islamabad Capital Territory, administered federally | authority `ICT` |

## 3. What is built

| Need | Where | Status |
| --- | --- | --- |
| Product tax classification with evidence, by two people | Tax Centre > SKU Classification Register | built, tested |
| Sale and invoice blocked when the product has no approved classification or carries the wrong tax | tax gate | built, tested |
| Rules per authority and per Active Taxpayers List status | Tax Centre > Tax Rules | built, tested 19 Dec 2026 |
| Immutable tax events, reversed by new events | Tax Centre > Tax Events | built, tested |
| Tax identity of partners: NTN, STRN, SRB and PRA numbers, ATL status with the date checked | partner form, "Pakistan tax" page | built 19 Dec 2026 |
| Tax withheld **from** the company by couriers (income tax and sales tax on each parcel) | Withholding Register, filled when a courier slip is posted | built, tested |
| Tax withheld **from** the company by marketplaces | Withholding Register, filled when a statement is confirmed | built, tested |
| Comparison of what was withheld with what the approved rule expects | Withholding Register | built, tested; active only where Tax configured a class key and approved a rule |
| Certificate or payment receipt (CPR) recorded before a credit is treated as evidenced; return period recorded when claimed | Withholding Register | built, tested |
| Tax withheld **by** the company from vendors: deposit receipt and statement period | Withholding Register, entered by hand | register built; not yet created automatically from vendor bills |
| Chart of accounts | Odoo's Pakistan chart, for the production database | setup tool built; accountant review pending |

## 4. What the law changed recently (to brief the adviser, not to rely on)

Checked on 19 December 2026 from the sources listed. Items marked secondary come from firm summaries or the press.

- **E-commerce withholding.** The Finance Act 2025 added a tax on payments for digitally ordered goods and services
  and made couriers (for cash on delivery) and payment intermediaries (for online payments) the persons who collect
  it from the seller and deposit it, with a periodic statement. Press and firm summaries quote rates between a
  quarter of one percent and two percent depending on the case (secondary). This is the tax the courier deducts on
  remittance slips; the system records it per parcel.
- **Sales tax on e-commerce.** The same Act lets sales tax on digitally ordered goods be collected through the
  courier or payment intermediary; an FBR circular of 2 August 2025 explains who the collecting person is (official).
- **A later Finance Act exists.** FBR publishes a withholding rate card updated for the Finance Act 2026. Rates quoted
  from 2025 material may be out of date. Use the current FBR rate card.
- **Digital invoicing.** FBR required all sales-tax-registered persons to connect their invoicing to its system
  through a licensed integrator or PRAL, with deadlines extended in stages to the end of 2025 (official notification
  reported by firms and press). **Not built**: see section 5.
- **Withholding of sales tax.** Federal withholding follows the Eleventh Schedule to the Sales Tax Act; each province
  has its own withholding rules for services (secondary: firm summary, 2023). Rates and who counts as a withholding
  agent differ by authority.
- **Pharmaceuticals.** Press reports in 2026 describe a reduced sales tax regime for medicines under the Eighth
  Schedule and budget changes around it (secondary, unverified). The treatment of each product is exactly what the
  SKU classification with adviser evidence is for.

Sources: FBR circular No. 02 of 2025-26 (Sales Tax and Federal Excise), FBR withholding rate card (updated for the
Finance Act 2026), FBR SRO 1775 of 10 September 2025, KPMG Pakistan "A Brief on Finance Act 2025" and "A Brief on
Federal and Provincial Sales Tax Withholding Requirements" (2023), EY tax alerts of 30 April and 11 August 2025,
Dawn 24 April, 2 August and 26 September 2025.

## 5. Not built, and why

| Gap | What it needs |
| --- | --- |
| FBR digital invoicing (invoice sent to FBR, FBR number and QR on the invoice) | choice of licensed integrator or PRAL, sandbox credentials, and the current technical specification. Cannot be tested without them |
| Automatic withholding on vendor bills (the company as withholding agent) | the adviser's list of which payments the company must withhold on, per authority |
| Sales tax return and withholding statement files in the authorities' upload formats | the current file formats from FBR, SRB and PRA |
| Deposit due dates calculated by the system | the adviser's confirmation of each due-date rule; today the date is entered by Tax |
| Annual income tax, minimum tax, super tax, advance tax computations | outside an operational ERP; adviser's computation |

## 6. What the adviser must supply before go-live

1. The tax class and legal reference for each product, with the opinion reference.
2. The rules to load: per authority, per tax type, per ATL status, with effective dates.
3. The class keys to use for courier and marketplace withholding, so the register can compare.
4. The company's own registrations and ATL status, and those of its couriers, marketplaces and main vendors.
5. Confirmation of the Pakistan chart of accounts and its default taxes.
