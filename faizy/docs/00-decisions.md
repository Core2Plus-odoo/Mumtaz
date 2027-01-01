# Faizy — Technical Decision Memo

**For:** Muhammad (CEO), Shafat Ali (CTO)
**Scope:** answers every question in §8 of the build brief, plus corrections to §5.

---

## ⚠️ DECIDED: Odoo Community, full stack

**Muhammad's call. Faizy runs on Odoo Community — a separate instance, its own
database, its own domain. Not Next.js + Supabase.**

This reverses the recommendation in §1 below, which argued for dropping Odoo. The
reasoning in that section is kept as the record of what was weighed, but it is
**superseded** — do not build from it.

**The argument that decided it, and which §1 under-weighted:** Odoo *is* the admin
panel. The orders kanban, the customer CRM with segmentation, the applications
pipeline, vendor bills and analytics all come out of the box. That is 5–7 days of
build that simply disappears, for a four-person team whose company already runs an
Odoo practice. Add the website builder and the customer portal and the surface
area that would have been hand-built shrinks dramatically.

**What was traded away, so nobody is surprised later:**

1. **Odoo Community has no Subscriptions app** — `sale_subscription` is Enterprise.
   The recurring cycle is therefore built in `faizy_core`: a daily cron closes each
   period, raises the invoice through `account.move` with an overage line, and
   rolls the allowance. It works, it is tested, and it is ours to maintain.
2. **The customer experience is a web portal, not an installable phone app.**
   Faizy's edge over Mohsyn is transparency, and the portal delivers it — live
   status, receipts, photo proof. But it will not feel like a native app on a
   phone in Dubai. If that becomes the complaint, the answer is a thin PWA over
   Odoo's JSON-RPC, not a rebuild.

**What carried over unchanged:** the brand system, the FMB ID scheme, the fee
model (5% platform, 10% commission), the free-activity grant and paywall, and the
WhatsApp-queue design. The business logic was never the part in question.

**Superseded by this decision:** §1 (Odoo vs Supabase), §5 (Vercel hosting), §6
(Supabase region), §7 (auth.users vs profiles). Sections 2, 3, 4, 8.1, 9 and 10
still stand — WhatsApp provider, payment gateway, the worker-app question, the
repo split, and what is still needed from you.

Deployment: `docs/02-odoo-deployment.md`.

---

## ⚠️ DECIDED: customers can be based anywhere

**Muhammad's call.** The business is not GCC-only and the product should stop
assuming it is. The CRM already has subscribers in London, Manchester and New
York alongside Dubai and Riyadh. What defines a Faizy customer is where their
*family* is, not where they are.

### What this changed

**Prices are published per market, never converted.** Each plan carries a
`faizy.plan.price` row per currency — PKR, AED, SAR, USD, GBP — and the pricing
page has a currency switcher. `plan.price_for(currency)` deliberately does *not*
call `_convert`. A subscription price is a commercial decision expressed in
round local numbers: AED 26.50 and GBP 5.68 are each round in their own market,
and neither is the other run through an FX rate. Quoting a number that moves
with the daily rate is not a price list, it is a currency trade the customer
did not ask for.

**Subscriptions bill in their own currency.** `faizy.subscription.currency_id`
used to be `related="plan_id.currency_id"`, which meant every subscriber in the
world was invoiced in AED. It is now set once from the customer's country when
the subscription is created and then left alone — re-deriving it later would
silently re-price a live subscription the next time someone edited an address.
The price is stored and editable, so a negotiated rate survives a plan change.

**FX is used in exactly one place** and it is labelled as such: plan MRR, which
sums subscriptions across currencies into the company currency. That is an
internal comparison figure, never a number shown to a customer. It is only as
good as the rates in *Settings → Currencies*.

### Two bugs this surfaced

1. `plan.overage_price` was never populated by the data file, so
   `_prepare_invoice_lines` guarded on `if overage_count > 0 and
   plan.overage_price` and **overage never billed at all**. Extra activities
   were free. Now published per market, with the base field set as the fallback.
2. The pricing page rendered that same empty field as "Extra activities
   AED0.00 each".

### What ops must confirm before launch

The PKR figures and the AED plan prices come from the prototype. **The SAR, USD
and GBP plan prices and every non-PKR overage rate were derived** — carried
across at the rate each market's own plan price implies, then rounded to
something sane. They are a working default, not a commercial decision. The rows
are `noupdate`, so editing them in *Faizy → Plans → Prices by Market* sticks
across upgrades.

`tools/check_plan_prices.py` (wired into CI) holds the matrix together: no
market gaps, no missing overage rate, and the plan's own fields kept in step
with the row they are the fallback for.

---

## ⚠️ DECIDED: vendors are a segment of contacts, not a model

**Muhammad's call: "make vendor segment in faizy core."** Built as fields on
`res.partner` behind an `is_faizy_vendor` flag, with its own kanban/list/form
and a *Faizy → Network → Vendors* menu.

**Why not a `faizy.vendor` model.** `faizy.order.vendor_id` already pointed at
`res.partner`, and so do vendor bills, payments and anything the accountant
will eventually want to reconcile. A separate table would mean the same
pharmacy exists twice, and the day the two rows disagree nobody can say which
is right. That is the failure this codebase avoids everywhere else — customers
are `res.partner` too — so vendors follow the same rule. Flagging a partner as
a vendor also sets `supplier_rank`, so they are a vendor everywhere in Odoo,
not only on our screens.

**Commission is per vendor now.** The company rate in Settings is still the
default; `faizy_vendor_custom_commission` + `faizy_vendor_commission_rate` is
the exception. A boolean rather than "0.0 means inherit", because 0% is a real
arrangement — a partner clinic we take nothing from — and "blank means inherit"
would make it impossible to express.

The rate is deliberately **not** in `_compute_amounts`'s `@api.depends`.
Renegotiating terms must not silently rewrite the commission on orders already
delivered and reconciled; new orders pick up the new rate, old ones keep the
figure they were actually computed with. Same principle as the company rate.

**One bug this surfaced.** The sample-data loader's `order()` helper took a
`vendor=None` parameter and never wrote it. Every sample order therefore had
zero commission — the one number that proves the revenue model was the one the
demo could not show. Four sample vendors now exist, three of them attached to
completed orders, one on a negotiated 15%.

---

## Privacy policy — published, and three numbers need your sign-off

`/privacy` is live in `faizy_website`, linked from the footer and from the
contact form. It is written from what the software actually does — every claim
maps to a model in `faizy_core`, including the per-task privacy setting that
hides the family member's name, phone and notes from the assigned Faizy.

**The retention periods are mine, not yours.** I picked working defaults so the
page could say something concrete rather than "TBD", which is worse than
useless on a privacy policy. Confirm or change:

| What | Currently says |
|---|---|
| Account and family records | While subscribed, then 12 months |
| Task history and proof-of-delivery photos | 24 months |
| Stored documents | Until deleted, or 12 months after leaving |
| Invoices, wallet ledger, accounting | 7 years (tax) |
| WhatsApp message log | 24 months |
| Vetting records, unsuccessful applicants | 12 months after the decision |

Two other lines are deliberately non-committal until you decide: the payment
processor is unnamed ("when a provider is in place we will name it"), and there
is no privacy email address because the company record has no email set — the
page routes those requests to WhatsApp and the contact form instead.

Nothing on that page is enforced by code yet. A retention promise without a
cron that deletes is a promise, not a control — worth building before the
customer base is large enough for anyone to ask.

---

## ⚠️ DECIDED: the accounting entity is Pakistani — PKR books, l10n_pk

**Muhammad's call**, asked because it is expensive to reverse: Odoo will not
stop you changing a company's currency under existing journal entries, it
simply restates every one of them.

- **Company currency: PKR.** Was AED.
- **Country: Pakistan**, which is what makes Odoo offer the right taxes.
- **Chart of accounts: `l10n_pk`** — Pakistan - Accounting, which ships in
  Community and carries the CoA, taxes, the VAT report and the withholding tax
  report. It is now a hard dependency of `faizy_core` rather than something ops
  installs by hand: without a chart, Invoicing is present but cannot post, and
  that is the state this database was in.
- **Default price: PKR.** The work is done in Pakistan and costed in rupees.
  Every other market price — AED, SAR, USD, GBP — is a commercial decision made
  on top of that one, not a conversion of it, and the per-market rows are
  unchanged: a subscriber in Dubai still pays the AED figure published for
  Dubai.

**The window this fitted through.** The currency could only be changed because
the books were empty — and they were empty for a bad reason. No plan had a
`product_id`, so `_prepare_invoice_lines` raised `UserError` on every run of the
daily billing cron, which caught it and wrote the failure into the
subscription's chatter. **The recurring billing has never raised a single
invoice.** Six service products now exist and the plans point at them.

Migration order matters and is enforced by the version numbers: `19.0.1.9.0`
gives the plans their products and moves them to PKR, `19.0.1.10.0` moves the
company. Both refuse, loudly and in the log, if the window has closed.

### What this leaves inconsistent, and needs your answer

`res.company.report_footer` still reads **"Faizy is a service of C2P
Consultants FZC LLC"** — a UAE free-zone entity — and it prints on every
invoice. The books are now Pakistani. One of those two is wrong and I have not
guessed which: you told me the accounting entity is Pakistani, you have never
told me the legal entity changed. Either the footer needs the Pakistani
company's name, or the books belong somewhere else after all.

Also still true: orders never reach accounting at all. `purchase_value`,
`platform_fee` and `service_fee` are computed and stored on `faizy.order` and
no `account.move` is ever created, so the 5% platform fee is not in the books.
Vendor commission is computed and never billed. The wallet ledger is
append-only and has no journal entries behind it. Subscriptions are the only
thing that invoices.

---

## TL;DR

*(Sections below predate the decision above. Kept as the record of the analysis;
read the banner first.)*

| # | Question | Recommendation | Reversibility |
|---|---|---|---|
| 1 | Odoo vs all-in Supabase | **All-in Supabase.** No Odoo in the product path. | Cheap to revisit |
| 2 | WhatsApp: Meta vs Twilio | **Meta Cloud API** as target, **Twilio as launch fallback**, behind one interface | Cheap — it's an adapter |
| 3 | Payment gateway | **Stripe** first, local rail (Tap/PayTabs) added when Saudi volume justifies | **DECIDE** — costly |
| 4 | Worker app: PWA vs React Native | **PWA.** Plus a WhatsApp assignment path — see §4, it may matter more than the app | Cheap |
| 5 | Hosting | **Vercel**, not Netlify — conflicts with the existing guide | Cheap |
| 6 | Supabase region | **NOT Singapore.** Frankfurt or Mumbai — see §6 | **DECIDE** — near-irreversible |
| 7 | Data model | Supabase Auth owns identity; `public.users` is a *profile* table — see §7 | **DECIDE** — costly |
| 8 | Where this code lives | **Move to its own repo.** It is currently inside `Core2Plus-odoo/Mumtaz` — see §8.1 | Cheap now, annoying later |

Everything not marked **DECIDE** I've already defaulted on and started building.

---

## 1. Odoo vs all-in Supabase — *recommendation: drop Odoo from the product path*

**Recommendation: build ops and billing entirely in Supabase + the admin panel. Do not put Odoo in
the critical path.**

Reasoning:

- **Two systems of record is the actual cost, not the hosting.** The exploratory `faizy_core` models
  (`faizy.plan`, `faizy.subscription`, `faizy.vendor`, `faizy.product.request`) duplicate tables the
  Supabase schema needs anyway. Run both and you own a sync problem forever: an order completes in
  Supabase, an invoice lives in Odoo, and now two systems disagree about who has paid. That class of
  bug is expensive and never fully goes away.
- **The logic is small.** Commission (10% vendor), platform fee (5% of purchase value), activity
  counting with overage, product-request quoting — that is roughly five tables and arithmetic. It is
  not worth an ERP.
- **The admin panel needs to show all of it regardless.** You are building those screens either way.
  Building them against Supabase means one data model, one auth model, one realtime channel.
- **Team shape.** Four people, one CTO who also owns infra. An Odoo instance is a standing
  maintenance commitment — version upgrades, module compatibility, a specialist to keep it alive.
  That is a poor trade at 22 subscribers.

**The honest counterargument:** C2P Consultants already runs Odoo work — this very repo is an Odoo
delivery practice, so the in-house familiarity is real. But familiarity in the consulting business is
not a reason to put an ERP in the product's critical path. Different risk profile entirely.

**What Odoo would genuinely be good at is accounting** — VAT-compliant books, double-entry journals,
statutory financial statements. That is a real need, just not this quarter and not coupled to the app.

**So build for that exit now, cheaply:** the schema I've written keeps `wallet_transactions` and the
activity ledger as **append-only, signed, immutable rows** with an explicit counterparty on every
entry. That is a hand-off-ready ledger. When you do want books, a monthly export into Odoo Accounting
(or Zoho Books) is a mapping exercise, not a re-architecture.

**Revisit when:** vendor payouts run at volume and need reconciliation, or an auditor requires
double-entry books, or you pass ~1,000 subscribers. Not before.

---

## 2. WhatsApp — Meta Cloud API vs Twilio

**Recommendation: target Meta Cloud API direct. Keep Twilio as the launch fallback. Build both behind
one `WhatsAppProvider` interface so the choice is a config change, not a rewrite.**

| | Meta Cloud API (direct) | Twilio |
|---|---|---|
| Per-message cost | Meta's rate only | Meta's rate **+ Twilio markup** |
| Setup | Meta app, business verification, webhook, token rotation | Fastest — one SDK, they handle sender registration |
| Time to first message | Days–weeks (verification) | Hours |
| Feature lag | None — newest features first | Follows Meta |
| Ops burden | You own token refresh + webhook | Twilio absorbs it |

Two things drive this:

1. **Cost compounds and the markup is pure overhead.** Your volume is per-order notifications across
   OTP, booking confirmation, assignment, status updates, and receipts — call it 5–10 messages per
   order. That scales linearly with the business, and a per-message markup scales with it forever.
   The one-time setup cost of going direct is repaid quickly.

2. **Business verification is the schedule risk, not the code.** Meta business verification takes
   days to weeks and needs trade licence documents for C2P Consultants FZC LLC. **This is the long
   pole for launch — start it today, before any of this code is finished.** If it lands late, ship on
   Twilio and flip the provider flag; nothing else changes.

> ⚠️ **Verify current pricing yourself before committing.** WhatsApp moved to per-template pricing
> (authentication / utility / marketing categories priced separately, per destination country) and
> the rates for Pakistan and UAE change. Do not budget off my numbers — pull the current rate card
> from Meta and Twilio for **PK and AE destinations** specifically. Note that the OTP path uses
> *authentication* templates, which are priced differently from the *utility* templates your
> order-status messages will use.

Implementation: a Supabase Edge Function is the right home for the send path (close to the DB, no
separate service to host, cheap). The `wa_notifications` table stays the queue and the audit trail —
every message is a row before it is an API call, so failed sends are visible and replayable.

---

## 3. Payment gateway — **DECIDE**

You flagged this as needing your sign-off. Here is the case.

**Recommendation: start on Stripe. Add a local rail (Tap Payments or PayTabs) as a second provider
when Saudi volume justifies it.**

Why Stripe first:

- **Your billing model maps directly onto Stripe Billing.** "N activities per month, overage billed
  per-activity" is precisely Stripe's metered/usage-based subscription primitive. Free activities are
  a trial quantity. Proration, dunning, retries on failed cards, invoice generation — all
  off-the-shelf. Rolling that yourself against a local processor is genuinely weeks of work, and
  dunning done badly silently loses you paying subscribers.
- **UAE is your primary market and is card-heavy.** Stripe supports AED natively. The local-payment
  gap that matters in Saudi (mada) is not a factor in UAE.
- **Fastest path to revenue**, which is what you asked for.

What you give up, and when it starts to hurt:

- **mada** is the dominant debit network in Saudi Arabia and Stripe does not acquire on it. Saudi
  customers paying with mada-only cards will simply fail. If Saudi is a meaningful share of the 22
  and growing, this bites early.
- Local acquiring generally posts **better authorisation rates** in-region than international
  acquiring. On small recurring tickets (AED 26–119), a few points of decline rate is material.

So: **instrument declines from day one.** The payments layer I'm scaffolding is a provider interface
with a `payment_attempts` audit table. When mada-shaped declines show up in the data, adding Tap or
PayTabs as a second rail is an adapter, not a migration.

Alternatives considered: **Checkout.com** (excellent MENA approval rates, but enterprise-oriented
onboarding and you build recurring logic yourself), **Telr** (UAE-solid, weak billing primitives),
**Tap** (best GCC coverage incl. mada/KNET, developer-friendly — the most likely second rail).

> ⚠️ **Two things to check before I wire this in:**
> 1. **Entity eligibility.** You bill as C2P Consultants FZC LLC — a free-zone entity. Stripe UAE
>    onboarding requires a UAE-licensed entity and the trade licence activity must actually cover
>    this service. Free-zone companies are generally fine, but confirm your licence activity matches
>    a subscription care service before building on it.
> 2. **Currency presentation.** §4 prices in AED only. Do Saudi customers get charged in AED (FX
>    surprise on their statement) or SAR (you hold two price books)? This changes the schema, so I
>    need it early. My default until you say otherwise: **AED as the single billing currency, with
>    SAR shown as an indicative converted price** — simplest, and honest as long as the UI says so.

---

## 4. Worker app — PWA vs React Native

**Recommendation: build it as a second Next.js PWA. Not React Native.**

The two capabilities you named are both solved on the web:

- **Camera for proof-of-delivery:** `<input type="file" accept="image/*" capture="environment">`
  opens the native camera on both Android and iOS. Sufficient for photo proof.
- **GPS:** `navigator.geolocation` works fine for check-in/check-out location stamping.

What you actually give up: reliable **background** location (geofencing to auto-detect arrival),
and app-store presence. iOS web push is supported for installed PWAs since 16.4, so notifications are
mostly a non-issue — and your workers are on Android anyway.

What you gain, and it is the real argument: **your workers are in Pakistan on mid- and low-end
Android.** Android PWA install works well there, and — more importantly — **you can ship a fix in
minutes instead of waiting on Play Store review.** For a field-ops app you will iterate on weekly in
the first months, that difference dominates everything else. One codebase, one design system, one
deploy pipeline, and Shafat does not inherit a mobile release process.

**Revisit if** you need background geofencing or genuinely offline-first operation in low-connectivity
areas. Both are plausible later. Neither is a week-one blocker.

### One product flag worth more than the framework choice

**Your workers already live in WhatsApp. An app — any app — is a new thing to install, learn, and
remember.** You are building a WhatsApp notification service regardless. Consider making the core
worker loop work *entirely inside WhatsApp*: receive assignment → reply to accept → send photo to
complete. The PWA then becomes the richer surface for earnings, history, and availability, rather
than a hard dependency for doing the job.

For adoption among ground staff in Pakistan I would expect that to outperform any app. I've kept the
data model agnostic about which surface writes the status change, so you can run both. Worth a
conversation — it may change what "the worker app" needs to be.

---

## 5. Hosting — Vercel over Netlify ⚠️ *conflicts with the existing guide*

**Recommendation: Vercel.** The existing `DEPLOYMENT_GUIDE.md` assumes Netlify.

Next.js is a Vercel product. App Router capabilities — server actions, streaming, middleware, ISR —
land on Vercel first and work without adapter friction; Netlify's Next runtime consistently lags and
produces a class of "works locally, breaks deployed" bugs that costs real debugging time. Since we
are standardising on Next.js App Router, Vercel removes that whole category. Cost is comparable at
your scale.

Not a hard call — if Shafat has a strong Netlify preference, it works. I've kept the apps free of
platform-specific APIs either way.

---

## 6. Supabase region — **DECIDE**, and please don't use Singapore

§5 specifies `ap-southeast-1` (Singapore) as "closest low-latency region to both Pakistan and the
GCC." **That is not right, and the region cannot be changed after project creation without a full
migration** — so it's worth thirty seconds now.

Rough distances to Dubai, your primary market:

| Region | ~Distance from Dubai | ~Distance from Karachi |
|---|---|---|
| `ap-southeast-1` Singapore | ~5,800 km | ~4,900 km |
| `ap-south-1` Mumbai | ~1,900 km | ~900 km |
| `eu-central-1` Frankfurt | ~4,800 km | ~5,800 km |

Singapore is the **farthest** option from your customers. It is a real latency penalty on every
round trip, and your app is realtime-dependent (§7 asks for sub-2-second order updates).

Two defensible choices:

- **`ap-south-1` (Mumbai)** — fastest by a wide margin for both your GCC customers and your Pakistani
  workers. The concern is jurisdictional: hosting Pakistani customers' family data, CNIC scans, and
  medical-errand records in India. Some of your customers would object to that if they knew, and it
  is the kind of thing that surfaces at the worst moment.
- **`eu-central-1` (Frankfurt)** — ~110–130 ms to the GCC, mature region, neutral jurisdiction,
  strong data-protection posture. Slower than Mumbai, still far better than Singapore.

**My recommendation: Frankfurt.** You are storing CNIC documents, family member records, and health-
related errands for a diaspora community. The jurisdictional neutrality is worth more than the ~50 ms
Mumbai would save, and Frankfurt still beats the currently-specified region comfortably. But this is
a business call about your customers' data as much as a technical one — tell me which and I'll set it.

---

## 7. Data model correction — **DECIDE** (small but structural)

The prototype `schema.sql` has a `users` table. Supabase Auth already owns identity in `auth.users`.

A second parallel identity table is a well-known prototype-to-production trap: two sources of truth
for "who is this person," RLS policies that can't reference the right key, and orphaned rows when one
side is deleted.

**The fix is standard:** `public.profiles` (or keep the name `users`) holds *profile* data only, with
`id uuid primary key references auth.users(id) on delete cascade`. Auth owns identity; your table
owns everything else. Every RLS policy then keys off `auth.uid()` cleanly.

I've written the migrations this way. It is the right shape and I'd need a strong reason to deviate —
but since it touches every table's foreign keys, flagging rather than silently diverging from a file
you told me was the source of truth.

---

## 8. Stack — confirmed

Everything else in §5 I'm adopting as specified, and it's a sound set of choices:

- **Next.js App Router + TypeScript + Tailwind**, mobile-first, PWA-installable — right for a
  phone-first GCC audience.
- **Supabase** for Postgres + Auth + Realtime + Storage — right call at your stage; the free tier
  genuinely covers you to ~500 users, and Realtime gives you the sub-2s requirement without a socket
  server to run.
- **WhatsApp-number OTP, no email/password** — correct for the audience.
- **Turborepo + pnpm workspaces** — scaffolded.

One addition you didn't ask for but will want: **the admin panel must never hold the Supabase service-
role key in the browser.** That key bypasses RLS entirely. Admin privileged reads go through
server-side route handlers with the key server-only. I've structured `apps/admin` accordingly — worth
knowing since it's the single most common way a Supabase app gets fully compromised.

### 8.1 Where this code lives — *recommendation: give Faizy its own repository*

Right now this sits in `Core2Plus-odoo/Mumtaz`, under a top-level `faizy/` directory. That is where
the work was commissioned, not where it belongs.

Mumtaz is a different product — an Odoo marketplace and the C2P Agency OS, with its own Python
tooling, its own CI, and its own deployment path to a Hostinger VPS. Faizy is a separate company's
product with a Node/Next toolchain deploying to Vercel and Supabase. Keeping them together means:

- **CI runs the wrong checks.** Every Faizy PR triggers flake8, bandit, pip-audit, Odoo manifest
  validation and hadolint. They pass — because they find nothing to inspect — which is worse than
  failing: it looks like coverage where none exists. Faizy currently has *no* CI of its own.
- **Access control gets awkward.** Anyone who can commit to Faizy can commit to Mumtaz. If Shafat
  or a contractor works on Faizy, they get the Odoo delivery practice too.
- **The histories tangle**, and separating them later costs more the longer you wait.

**Recommendation: `Core2Plus-odoo/faizy`, split before feature work starts.** Nothing here depends on
anything outside `faizy/`, so `git subtree split` moves it with history intact, and a proper CI
workflow (typecheck, build, `verify-db.sh`) can be added at the same time. It is an hour of work now
and a bad afternoon in three months.

Until that happens, treat `faizy/` as self-contained: no imports across the boundary in either
direction.

---

## 9. Conflicts between the old prototypes and this brief

You asked me to call these out rather than silently pick. Items 1–2 you've already resolved; 3–9 are
open.

| # | Conflict | Resolution |
|---|---|---|
| 1 | Brand: blue/gold + Cormorant vs orange/black + Poppins | **Resolved by you** — new identity. Old tokens purged; nothing ships blue/gold. |
| 2 | Urdu tagline spelling — ہ vs ح | **Resolved by you** — حاضر ہیں۔ with ح (bari he). Implemented with Noto Nastaliq + proper RTL shaping. |
| 3 | Guide says Netlify; I recommend Vercel | §5 — your call, low cost either way |
| 4 | Brief says Singapore region; I recommend Frankfurt | §6 — **needs your answer**, near-irreversible |
| 5 | Odoo `faizy_core` exploration vs all-in Supabase | §1 — recommend dropping Odoo |
| 6 | Guide assumes Twilio; I recommend Meta direct | §2 — both built, config flag |
| 7 | `schema.sql` `users` table vs Supabase `auth.users` | §7 — **needs your answer** |
| 8 | Prices are "approx" AED, and SAR handling is undefined | **Resolved** — published price per market (PKR/AED/SAR/USD/GBP), never FX-converted. See "customers can be based anywhere" above. PKR + AED figures are yours; SAR/USD/GBP are derived defaults awaiting your confirmation. |
| 9 | "3 free activities" — expiry undefined | Defaulted to **no expiry, consumed on use**. Say if wrong. |
| 10 | Prototypes hold logic in localStorage/client | Under RLS, pricing/commission/activity-counting **must** be server-side — a customer can otherwise forge their own activity count. Moving to DB functions + server routes. |

---

## 10. What I need from you

**Blocking (I cannot finish these parts without you):**

1. **The prototype files.** `faizy-final.html`, the Faizy `admin.html`, `vendor-onboarding.html`,
   `schema.sql`, `supabase-integration.js`, `DEPLOYMENT_GUIDE.md` — **none of them are in this repo.**
   I checked every branch and the full commit history. Please re-export them. You said they encode
   decisions you don't want re-litigated, so I've deliberately **not** rebuilt the customer/admin/
   worker feature sets from guesswork — that's exactly where invented UX would waste your time.
2. **The logo PNG** from facebook.com/faizy.pk, so the F monogram can be traced properly. I've built
   an interim geometric mark to the description so nothing is blocked, but it must be replaced with
   the real asset before launch — see `packages/brand/README.md`.
3. **Region** (§6) and **payment gateway** (§3) — both expensive to reverse.

**Non-blocking but needed soon:** exact tier prices and currency policy (§3), free-activity expiry
(§9), and confirmation on the `users`/`auth.users` shape (§7).

**Already started, no input needed:** monorepo scaffold, brand/design system, database migrations,
auth flow, provider interfaces for WhatsApp and payments.

---

## 11. Corrections

**The free-activity grant was never broken.** On 14 Aug I reported that
`/start` had been handing out zero free activities since launch, and shipped
migration `19.0.1.19.0` plus a seed in `apply_company_profile` to repair it.
That was wrong, twice over.

The migration ran on production and changed nothing — no company row and no
partner matched. Measured afterwards on the live database:

    grant as admin       : 3
    public env.company   : 1 'Faizy'
    grant as public      : 3
    a /start signup gets : {'faizy_free_activities': 3}

So the company grant was correct, the public website environment resolves the
company correctly, and a signup receives three. Both diagnoses were wrong: the
column-default premise, and the follow-up guess that `env.company` reads empty
on a public route the way it does in `whatsapp_url`.

What actually prompted it was one contact — partner 32, Muhammad Umer — sitting
at `faizy_free_activities = 0`. That is a fact about one record, not about the
signup flow, and it was generalised without evidence. Its cause is still
unexplained and is worth a look before anyone treats it as a pattern:
`faizy.subscription.consume_activity` spends the free grant first, so a
subscription touching that partner would explain it.

The shipped code is kept. The migration is idempotent and only acts on a grant
of 0 or NULL, and the `apply_company_profile` seed only fires when the grant is
falsy — both are harmless guards against a state that would be a genuine
problem if it ever occurred. Only the claim was wrong, and commit `4024183`'s
message overstates it as a live incident.

## 12. WhatsApp transport — built, not yet live

Every customer-facing WhatsApp message this product has ever queued —
booking confirmations, "a Faizy has been assigned", status updates, the
receipt on completion, the ops new-order alert — has sat in
`faizy.whatsapp.message` as `queued` forever. `_get_provider()` was a literal
`return False`. No provider, template or credential existed anywhere in the
codebase. Nothing has ever actually reached a phone.

What changed: `faizy_whatsapp_transport.py` adds a `faizy_whatsapp_provider`
flag on the company (none / meta / twilio) plus the credential fields each
needs, under Settings → Faizy → WhatsApp. `_get_provider()` now returns the
company once it holds working credentials for whichever provider is picked —
matching §2's "one interface, provider is a config change" plan. Meta Cloud
API sends direct via `requests`; Twilio is the fallback, same call shape.

**What is NOT done, and can't be done from code:**

- **No real credentials exist yet.** Nothing will send until a Meta System
  User token + phone number ID, or a Twilio SID/token/sender, are entered in
  Settings. Business verification (trade licence for C2P Consultants FZC LLC)
  is still the schedule risk §2 already flagged.
- **No WhatsApp template is approved.** `booking_confirmation`,
  `faizy_assigned`, `worker_assignment`, `status_update` and `receipt` are
  now the *default template names* a queued message carries (see
  `TEMPLATE_DEFAULT_TYPES` in `faizy_whatsapp.py`) — but Meta will reject all
  five until each is actually submitted and approved in Meta Business
  Manager, built as one body variable carrying the whole rendered English
  text (the simplest shape to get approved; see the comment in
  `faizy_whatsapp_transport.py` for why). `otp` and `generic` are
  deliberately excluded from the default — `otp` needs an authentication
  template (code + button, priced differently), `generic` text is ad hoc per
  call and can't be a template at all.
- **Twilio template support isn't built.** Twilio addresses its WhatsApp
  Content Templates by a ContentSid, not a human name, so until one is built
  in the Twilio Console and mapped, Twilio always sends free text — which
  only Twilio/Meta deliver inside a customer-initiated 24h session. That's
  real, limited value (works for anyone who messaged in first) but not a
  substitute for the template path above.

So: the plumbing is real and wired end to end, but turning the flag on today
sends nothing until a human does three things outside this repo — get Meta
(or Twilio) credentials, register the five template names above, get them
approved — none of which I can do from here.

## 13. ERP methodology pack adopted — G0/G1 only, scope narrowed on purpose

A reusable "C2P Group" ERP delivery methodology pack (generic templates, not Faizy-specific) was
applied to this product on request. Added `faizy/CLAUDE.md` (scoped to this subtree; does not touch
the repo-root CLAUDE.md, which governs the separate Mumtaz product), `docs/ERP_MASTER_BLUEPRINT.md`,
and the discovery/architecture deliverables the pack's own methodology calls for before any new
module work: `docs/project/PROJECT_CHARTER.md`, `docs/project/DECISION_REGISTER.md` (ADR-001..013,
answered as-built from evidence), `docs/project/FIT_GAP_REGISTER.md`, and
`docs/architecture/{MODULE_DEPENDENCY_MAP,ENTITY_RELATIONSHIPS}.md`.

The headline finding, stated plainly rather than softened: **Faizy is not a general ERP**, and most
of the pack's canonical module list (CRM pipeline, purchasing, inventory, manufacturing, HR/payroll,
POS/e-commerce, projects, fixed assets, intercompany) is correctly out of scope — building any of it
without a real business reason would be the over-engineering the pack itself warns against. The one
concrete, worth-fixing gap the audit actually surfaced: vendor commission is computed and shown
(`faizy_vendor_commission_total`) but never becomes an automatic AP vendor bill — a human creates it
by hand today. That's the strongest candidate for the next backlog item, pending the product owner's
sign-off on this read of scope — detailed module specs, a field-level data dictionary and a
prioritized backlog are deliberately deferred until that approval, per the pack's own stage-gate
methodology ("use templates and stage-gates rather than generating the entire ERP in one run").

## 14. Vendor commission now reaches accounting — drafted, not posted

Closed the one concrete gap FIT_GAP_REGISTER's audit found (row FIN-03), per the product owner's
approval of the fit-gap read. New `faizy_vendor_billing.py` (`_inherit = "faizy.order"`): on
`action_complete`, when the order has a vendor and `purchase_value > 0`, drafts a Vendor Bill
(`account.move`, `move_type=in_invoice`) — one line for what was procured at `purchase_value`, one
negative line for the commission Faizy retains, net payable = `purchase_value - vendor_commission`.
Two new purchase-side products (`product_vendor_procurement`, `product_vendor_commission_retained`)
carry the account/tax mapping, following the exact convention `faizy_product_data.xml` already used
for the sale-side fee products.

Never auto-posts — mirrors `faizy.subscription._generate_invoice`'s existing convention exactly; an
accountant reviews and posts. Guarded the same way `_generate_invoice` guards: refuses with a clear
message if the vendor's currency has no exchange rate, rather than letting Odoo post 1:1 silently
(the SAR-price class of bug this codebase has already hit once). A billing failure (bad rate, etc.)
never blocks `action_complete` itself — same "notification failing must never undo the real-world
fact" rule `faizy_order_alert.py` already established — logged and left retryable via a manual
`action_create_vendor_bill` button on the order form, visible to Operations.

**New gap found while closing this one, deliberately not bundled in:** the *customer* side of order
money (`purchase_value`/`platform_fee`/`service_fee`) is computed but never invoiced or debited
anywhere, and `faizy.wallet.transaction` — a fully-built ledger model — is never written to by any
code path. `faizy_product_data.xml`'s own comment already said as much ("orders do not reach
accounting at all today") about the sale-side products it pre-built for exactly this. Recorded in
FIT_GAP_REGISTER.md as the next candidate, pending its own explicit scoping decision.

## CRM lead fields captured from live (20 Nov 2026)

While deploying `faizy_ai` on 3 Nov 2026 the server's working tree refused the checkout because of local, uncommitted changes in `faizy_core`: a dependency on the standard `crm` app, a `crm.lead` extension (`models/crm_lead.py`) and a "Faizy" tab on the lead form (`views/crm_lead_views.xml`). They had been added by hand on the server and existed in no branch. They were stashed (`server-local-before-ai-team-2026-11-03`), re-applied on top of the new code so the upgrade could run, and committed to the repo in PR #139 byte-for-byte, so the repository matches production.

This contradicts FIT_GAP_REGISTER row CRM-01 ("Out of scope"). The register row is updated to say so; **whether CRM stays is the product owner's decision and is not made here.** Also open: the Plan interest field carries hard-coded AED amounts (Lite 26.50, Standard 66.20, Family Pro 119.20) that were not checked against the published plan prices; the owner said plan prices will change later, so those labels should be removed or made to read from the plan table.

Process note: this is the second time a hand edit on the server blocked a deploy. Changes to `/opt/faizy/src` should be made in the repo and pulled, not edited in place.


## 15. Document vault: portal customers were able to read every family's documents — closed

Found by the repository-wide infrastructure audit of 21 Nov 2026 (finding ODOO-06,
`docs/infrastructure-audit/04_SECURITY_AUDIT.md` on `main`). `ir.model.access.csv` grants
`base.group_portal` read on `faizy.document`, but `faizy_security.xml` carried "customers see only
their own" record rules for orders, family members and subscriptions and none for documents. No
portal page lists documents, so nothing in the UI showed it; the exposure was the standard RPC
interface, where any signed-in customer could `search_read` the model and pull every family's
CNIC, passport or medical file, attachment included. `faizy_document.py`'s own docstring already
stated the intent ("Read access is the owning customer plus Operations").

Fix: `rule_document_portal`, the same shape as the three existing portal rules —
`[('partner_id', '=', user.partner_id.id)]`, read only. `faizy_core` 19.0.1.22.0 → 19.0.1.22.1.
The security file is deliberately not `noupdate`, so `-u faizy_core` creates the rule.

`faizy_core` gets its first test file, `tests/test_document_access.py` (6 tests): a customer finds
and reads only their own document; is refused another customer's record and its file; still cannot
write; Operations still sees everything.

Verified on Odoo 19.0 + PostgreSQL 16, throwaway databases, all dropped afterwards:

- Installed this branch's `faizy_core` unchanged (19.0.1.22.0, no document rule), then ran
  `-u faizy_core --test-enable` from the fixed tree: rule created, `0 failed, 0 error(s) of 6 tests`.
- Fresh install of `faizy_core,faizy_website,faizy_ai` with the fix and all three test tags:
  `0 failed, 0 error(s) of 23 tests`.
- The same 6 tests against the security file without the rule (run on `main`'s copy, PR #182):
  3 fail — the two cross-customer reads and the search. The gap was real on a running Odoo 19.
- `validate_modules.py`, `check_portal_access.py`, `check_self_fields.py`, `check_plan_prices.py`,
  `flake8` — all pass.

**Not verified:** nothing has been run on `faizy_prod`. Per this project's own rule, this is not
"fixed in production" until the upgrade below has been run there and its output seen:

    sudo systemctl stop faizy-odoo && sudo -u faizy git -C /opt/faizy/src pull && cd /opt/faizy && \
      sudo -u faizy /opt/faizy/venv/bin/python3 /opt/faizy/odoo/odoo-bin -c /opt/faizy/odoo.conf \
      --logfile= -d faizy_prod -u faizy_core --stop-after-init && echo "upgrade exit: $?" && \
      sudo systemctl start faizy-odoo

**Left as it is, needs a product decision:** `access_faizy_document_user` gives the whole staff
group read on documents, which the model docstring says it should not have ("never the whole staff
group"). Narrowing it could break an agent workflow that relies on it, so it is not bundled here.

**Seen in passing, not investigated:** during the `faizy_ai` order tests, `faizy_order_alert.py`
logs `Faizy ops alert failed for order N` with `ValueError: Expected singleton: faizy.order()` for
each order created. It is caught by design and does not fail a test, and it is unrelated to this
change; worth a look in case the same happens for real orders.

## 15. Customer order billing (invoice + wallet) — and the ops alert was still silently dead

Closed the sibling gap FIT_GAP_REGISTER's audit flagged on the customer side (part of FIN-02), per
the product owner's explicit choice of "both: invoice is the real AR, wallet just tracks it." New
`faizy_customer_billing.py` (`_inherit = "faizy.order"`): on `action_complete`, when
`amount_total > 0`, drafts a customer Invoice (`account.move`, `out_invoice`) — reimbursement +
platform fee + service fee as separate lines, using the sale-side products `faizy_product_data.xml`
had already prepared — and logs a `faizy.wallet.transaction` debit referencing it. The invoice is
the real accounting fact; the wallet row is deliberately *not* a second ledger of the same fact —
it only exists so the portal's running-balance display (`res_partner.wallet_balance`, already built,
never populated until now) finally shows something. Never auto-posts, same convention and the same
exchange-rate guard as the vendor bill; a billing failure never blocks `action_complete`; a manual
`action_create_customer_invoice` button covers retry. New `product_purchase_reimbursement` product
carries the account/tax mapping for the reimbursement line.

**While verifying this, found and fixed that the test note above (§14 postscript) was pointing at a
real, currently-live bug, not test noise.** `faizy_order_alert.py`'s `create()` called
`self._alert_ops_new_order(order)` — `self` there is the model's own empty recordset
(`@api.model_create_multi`'s binding), not `order`, so `_alert_ops_new_order`'s `self.ensure_one()`
raised `ValueError: Expected singleton: faizy.order()` on every single call, silently swallowed by
the surrounding `except Exception`. **Every ops alert this build has ever tried to send has died on
that line before reaching the WhatsApp/email `create()` calls at all** — the earlier fix to this
same file's `message_type` Selection value (which this build log already covers, under the "ops
alert never fired" entry) never actually took effect in production, because execution never got
that far to begin with. Fixed by calling `order._alert_ops_new_order()`
and dropping the redundant argument. Could not run this against a live Odoo instance from here (no
Postgres in this environment) — verified by reasoning about `ensure_one()`'s exact semantics against
the exact error text the other session's test run already logged, not by executing it myself; CI's
real Odoo test run against Postgres is the actual proof once this lands.

## 16. Completion evidence gate (`faizy_pilot`) + removal of three unapproved public claims

Branch `faizy/pilot-evidence-gate`, based on production commit `310a346`. DRAFT: not merged, not
deployed, nothing run against `faizy_prod`. Every test below ran on a throwaway local Odoo 19.0 + Postgres 16
database with synthetic records only.

**What changed**
- New addon `faizy_pilot` (depends on `faizy_core` only; no new models, no new groups). `faizy.order.state`
  is unchanged. Adds `evidence_state` (none / submitted / approved / rejected), reviewer, review date,
  reject reason, manager exception fields.
- `action_complete` refuses unless the proof photo is approved and, when `purchase_value > 0`, the receipt
  photo exists and is approved. The check sits in front of `faizy_customer_billing.action_complete`, so a
  refused completion creates no draft invoice and no wallet debit. A direct `write({'state': 'completed'})`
  (RPC or kanban drag) runs the same check. Manager-only `action_complete_with_exception(reason)` needs a
  written reason and logs it in the chatter.
- Review fields can only be changed by the action methods. The bypass markers are module-level objects, not
  context strings, because an RPC client controls `context` and could otherwise send a string flag.
  Changing an approved image sends the order back to review.
- `proof_image` / `receipt_image` are now staff-only fields. A customer sees an image only after approval,
  through `/faizy/evidence/<order>/<proof|receipt>`, which runs the order record rule first and then serves
  the image with the addon's only `sudo()`. `faizy_website` (portal page + `/api/care/orders/<id>`) now uses
  `proof_visible` / `receipt_visible` and that route; it therefore depends on `faizy_pilot` (website 19.0.1.20.0).
- Removed from public site and portal copy, per the owner's decision: "Start free — 3 activities" /
  "Three free activities", "From PKR 1,999 a month", "Platform fee 5%". Free-grant logic is untouched; the
  grant is the company setting `faizy_free_activity_grant`, to be set to 0 on staging (Settings, not code).
  The welcome WhatsApp text no longer states a free-activity count.
- `validate_modules.py` now merges model fields and `mail.thread` across addons. It reported 73 false errors
  once a second addon extended `faizy.order`.

**Verified (commands run, synthetic data, local scratch DB only)**
- `odoo-bin -u faizy_core,faizy_website,faizy_pilot --test-tags /faizy_core,/faizy_website,/faizy_pilot`:
  27 tests, 0 failed. New: 14 gate/permission tests, 2 route tests (HttpCase), 2 portal-page/API tests.
- The 2 portal tests fail against the old template/API (checked) and pass with the change.
- `validate_modules.py`, `check_portal_access.py`, `check_view_schemas.py`, `check_core_fields.py`,
  `check_plan_prices.py`: OK. `compileall` and `pyflakes`: clean (only unused-import notes in `__init__.py`).

**Not verified / not done**
- Nothing ran on staging or production; no staging exists yet. The XML-RPC acceptance script
  (`staging_acceptance_tests_v2.py`) has not been run against a real server.
- Not covered: worker upload path, quote object, family followers, request idempotency (gap list G5, G6, G9, G10).
- The pricing page still shows plan prices (3 plans x 5 markets) and the sample receipt card still shows
  illustrative PKR amounts. Removing or approving those is the owner's decision; only the three named claims were removed.

**Found while testing (not fixed here)**
- G12: when a user in `Faizy / Operations` completes an order, the automatic draft customer invoice fails with
  `AccessError: You are not allowed to create 'Journal Entry'` and is only logged, because the billing code
  does not run with accounting rights. If Raza completes orders on production, no invoice is drafted and the
  manual retry button fails for him too. Needs an owner decision (give a billing helper, or an accounting group).
  Check the production log for "Faizy customer invoice draft failed" before relying on invoicing.

**Deploy order (when the owner and Shafat approve; see the staging checklist first)**
`-u faizy_core,faizy_pilot,faizy_website` in one upgrade (website now depends on pilot, so pilot is installed
as part of it). Chain with `&&` as in CLAUDE.md. Rollback: restore the pre-deploy backup; do not uninstall
`faizy_pilot` while `faizy_website` is at 19.0.1.20.0 because the website depends on it.

**16a. Install-time handling of orders that already hold evidence (follow-up to PR #191).** Without it,
installing `faizy_pilot` on a database with existing orders leaves every old image at `evidence_state = none`:
customers would lose sight of proof and receipts on orders that were already completed, and in-progress orders with
a photo could not be approved. `faizy_pilot` now has a `post_init_hook` (first install only): completed orders with an
image become `approved` (chatter note, no reviewer, they were already completed and visible); other orders with an image
become `submitted` (human review); orders without images are untouched. Verified on a throwaway database: faizy_core
installed, three synthetic orders created, then faizy_pilot installed: completed -> approved, in_progress with photo ->
submitted, pending without photo -> none. Unit test added. Still not run on staging or production.

## 17. FAIZY 2.0 public look (faizy_website 19.0.1.21.0)

The rebrand in the approved design preview (navy `#1E2842`, orange `#F69E22` as a fill with navy text, soft grey
`#F2F0F1`, Poppins; cream removed) is applied by changing the colour variables at the top of `faizy.scss`, so every
public page and the customer portal take the new palette at once, plus a new `v10` layer for the new home hero and trust
strip. The home hero is rewritten (Agent in an arch frame, labelled "illustrative character"). PWA `theme_color` and
`background_color` and the portal `theme-color` meta now match the navy.

Claims removed from public pages because nobody approved them (decision 3, extended): the trust bar (22+ families, 3
cities, 24k following, 100% photographed), the sample order card with PKR amounts, "Your first three care activities are
on us" / "free" in the plans block, pricing hero and signup pages, and the Facebook follower count (the contact block now
shows the approved handle FaizyHaiNa). The plans block now says only that the plan is confirmed on WhatsApp before any
billing starts. A new test (`test_home_2_0`) fails the build if any of these phrases returns to `/`, `/pricing`, `/start`,
`/join`, `/privacy` or `/ai-team`.

Deliberately not on the new home: "Customer messages go out 10:00 to 21:00 Karachi time" (no hour gate exists yet) and "agents
see the task, not your family name" (not implemented). The footer text from the old site is untouched.

Not done here: the structural portal redesign (side navigation, tiles, object-page header) and Roman Urdu toggle from the
preview. Verified on a throwaway Odoo 19 database: install and 25 tests pass. Not run on production.

## 18. Evidence review desk (faizy_pilot 19.0.1.1.0)

A reviewer's working screen for the evidence gate: Faizy / Operations menu **Evidence review**, a standard list opened on
"Waiting for review" (`evidence_state = submitted`), with filters for rejected, approved and "in progress, not approved", and
group by evidence status or Faizy. Rows open the existing order form, where Approve / Reject already live. Visible to the
Operations group only (menu `groups`), the list is read-only (`create="0" delete="0"`), no new model, no new group. Raza is the
reviewer; Mashood does not see the menu. Verified on a throwaway Odoo 19 database: 20 faizy_pilot tests pass including three
for this desk (default filter, menu visibility for ops vs agent, views load). Not run on production. Deploy:
`-u faizy_pilot` (stacked on the website 2.0 PR; no data changes).

## 19. Header menu repair (faizy_website 19.0.1.22.0)

Found on production after the 22 Nov deploy: "Our AI team" never appeared under **About Us**. Odoo copies each top-level
entry of a generic menu onto every website, but a copy of an entry inside a group keeps pointing at the generic group, not
at the website's own one. On live, "Our AI team" hung under the generic About Us; on a fresh database all three entries
(Become a Faizy, Our AI team, Privacy policy) end up there and the website's own About Us dropdown is empty. Fix in
`menu_setup.fix_header_menu`: move those three entries under the website's own About Us, but only when they are still under
the generic group, so anything marketing placed by hand stays. Blog tied with the Get started button for the last slot
(both sequence 40); Blog now takes slot 36 when tied, so the button ends the row as `website_menu_data.xml` intends.
Runs as a 19.0.1.22.0 migration (the data file is noupdate) and from `post_init_hook` for new installs. No menu is created
or deleted and no label changes. Verified on a throwaway Odoo 19 database: 34 tests pass (4 new in `test_header_menu`),
the migration moved the 3 detached entries, and desktop and mobile menus were checked in screenshots. Not run on production.

## 20. HQ05 PR (a): security guards before staff logins (faizy_core 19.0.1.24.0, faizy_ai 19.0.1.2.0)

Scope approved by Umer on 22 Nov 2026 (FAIZY HQ05, "PR (a) security guards"). These close gaps S1–S6
found in the HQ05 audit, which had to be fixed **before** Mashood (care) and Raza (operations) get
their own logins. No user, group membership or production setting is changed by this code.

- **S1, order actions are Operations-only.** `action_confirm/assign/start/complete/cancel/reset_to_pending`
  raise `AccessError` unless the user is in Faizy / Operations (or the call is `sudo`, as approved AI
  drafts, crons and portal bookings are). A Faizy / Agent may only write `description`,
  `completion_note`, `receipt_note`, the proof and receipt photos (care receives them on WhatsApp;
  `faizy_pilot` sends any new photo back to Operations for review) and mail bookkeeping, and can no longer create orders directly
  (ACL `faizy.order.user` create 0); bookings go through a draft. The state buttons carry
  `groups="faizy_core.group_faizy_ops"`.
- **S2, completion gate: superseded by §16 (`faizy_pilot`).** This PR first carried its own gate in
  `faizy_core` (proof always, receipt when money was spent, a context flag for the direct-write path).
  §16 landed on the base branch first with a stricter gate: approved evidence, a Manager-only
  exception with a written reason, and an unforgeable in-process token instead of a context flag
  that an RPC caller could send. Keeping both would have broken the Manager exception path, because
  both define `_check_completion_evidence`. The faizy_core gate was removed in the merge, so
  **`faizy_pilot` must be installed with this PR** for completion to require evidence.
- **S3, WhatsApp containment.** New system parameter `faizy.whatsapp_send_mode`, **off unless set to
  "on"** (a missing parameter means off). While off: `queue_message` creates nothing and posts an
  internal note on the order; any direct `create()` is stored in a new state `held` ("Not Sent
  (Sending Off)") that the cron never picks up; the send cron returns immediately; Send Now and Retry
  refuse. Existing `queued` rows (105 on `faizy_prod`) are not touched: not sent, not deleted. The ops
  new-order alert note now says the WhatsApp alert was not sent.
  In `faizy_ai`, approving a customer message while sending is off moves the draft to the new state
  `to_send`; the approver sends the text from the official WhatsApp phone and clicks **Mark as sent
  manually**, which records `sent_manually_by` / `sent_manually_date`. No queue record is made.
- **S4, document files.** `faizy.document.attachment` / `attachment_name` are limited to Operations and
  portal (portal is still limited to the customer's own documents by the existing record rule);
  `notes` is Operations-only. A Faizy / Agent sees that a document exists, its type and expiry, and
  cannot read the file, including the stored `ir.attachment` (tested).
- **S5, escalations.** AI drafts of kind `other` (complaints, refunds, safety, new services) can only be
  approved by Faizy / Manager.
- **S6, money and deletion.** Operations loses create/write on `faizy.wallet.transaction` and `unlink`
  on orders, documents, applications, areas, family members, bridge and product requests. Manager rows
  added so Umer keeps full rights. Archiving (`active`) remains the way to retire records.
- **Found when merging §16, fixed:** with `faizy_pilot` and `faizy_ai` installed together, the AI
  digest failed (`AccessError` on `proof_image`, which §16 made staff-only), and so did two
  `faizy_ai` tests on the base branch itself. The digest's "completed without proof" count now runs
  with `sudo()`, since it is a count only and no image is read. The AI test accepts either refusal
  (ACL or evidence gate) when the AI user tries to complete an order.
- **Found while testing, fixed:** a customer invoice / vendor bill draft created on completion failed
  silently (`AccessError` on `account.move`, caught and logged) for any user without Accounting rights,
  i.e. for Raza on every completed order. The drafts are now created with `sudo()`; they stay drafts
  and posting stays with someone who has Accounting access.

**Verified** on Odoo 19.0 (shallow clone of `odoo/odoo` 19.0) + PostgreSQL 16, throwaway databases,
after merging §16:

- Base branch with all four addons installed (`faizy_core,faizy_website,faizy_ai,faizy_pilot`):
  `0 failed, 2 error(s) of 41 tests`. Both errors are the `faizy_ai` / `faizy_pilot` clash above.
- This branch, all four addons, after merging `main` (§16a–§19, the AI brain #140): `0 failed,
  0 error(s) of 75 tests`. `faizy_ai` is bumped to 19.0.1.2.0 because `main` already uses 1.1.0 for the
  AI brain; drafts waiting in `to_send` count as approved in the agent's approval rate.
- Upgrade path from `main`: database installed from `main` with all four addons, then
  `-u faizy_core,faizy_ai,faizy_pilot,faizy_website`: `upgrade exit: 0`. `registry.yaml` regenerated.
- This branch without `faizy_pilot`: `0 failed, 0 error(s) of 43 tests`.
- Upgrade path: the base database with all four addons, then `-u faizy_core,faizy_ai,faizy_pilot`:
  `upgrade exit: 0`.
- `validate_modules.py`, `check_portal_access.py`, `check_self_fields.py`, `check_view_schemas.py`,
  `flake8`: all pass.

**Not verified / not done:** nothing has run on staging or `faizy_prod`. Staging does not exist yet
(HQ05 §8 step 1, Shafat). Production is still on faizy_core 19.0.1.20.0, so deploying this branch also
deploys 1.21–1.23 and needs `faizy_pilot` installed for the completion gate (vendor bill, customer invoice + wallet debit, document portal rule). Routing,
activities and desks are PR (b).

## 21. HQ05 PR (b): work routing and role desks (faizy_ai 19.0.1.3.0)

Builds on §20 (and §16/§18 `faizy_pilot`). Goal (HQ05): Mashood and Raza open the ERP and land on their own list of what is
waiting, for which record, by when, with the button to act. All of it is standard `mail.activity`
on the real record. There is no second task system, and `base_automation` is not used, so
production can be rebuilt from git.

- **Role holders** are set in Settings → FAIZY → Work routing (`faizy_ai.care_user_id`,
  `faizy_ai.ops_user_id`, `faizy_ai.escalation_user_id`). An empty or archived holder falls back to
  the role's group (first active member), then to the escalation owner, then to the administrator.
  This replaces the old "first two members of the group" routing in the stale-draft and inbound code.
- **Nine activity types** (`FAIZY · …`), each with an escalation window kept on the type
  (`noupdate`, so Umer can tune it in Activity Types): Approve reply 2 h, Approve order 2 h, Assign
  Faizy 4 h (urgent 1 h), Follow up overdue job 3 h, Review proof & receipt 24 h, Completion message
  2 h, Handle inbound 2 h, Review application 168 h, Approve escalation (never escalates).
- **Routing (HQ05 §4.1):**
  - R1: customer-message drafts go to care.
  - R2: inbound messages go to care.
  - R3: new orders go to ops, flagged urgent when the order is.
  - R4: order drafts go to ops.
  - R5: a job not started 1 h after its slot goes to ops (cron every 30 min, one item per order).
  - R6: a proof photo on an in-progress order goes to ops.
  - R7: a completed order goes to care, to send the completion message.
  - R8: drafts of kind "other" go to the escalation owner.
  - R10: worker applications go to ops.

  Activities close themselves when the work is done: approve, reject, mark sent, assign, start,
  complete, cancel, handled or ignored. A customer message waiting to be sent by hand keeps its
  activity open until it is marked sent. Routing errors are logged and never block the business
  action.
- **Escalation:** every 30 min, only inside working hours, any FAIZY item open longer than its window
  gets one "Approve escalation" activity for the escalation owner plus a chatter note, then is marked
  `faizy_escalated` so it never escalates twice. Windows are clock hours from creation, not working
  hours. Overnight items escalate when the hours open.
- **Morning summary:** at 04:30 UTC (09:30 Karachi), one `message_notify` to each role holder with
  their counts: waiting, overdue or escalated, oldest age, plus unassigned orders (ops) or replies to
  approve and to send by hand (care). It goes to the Inbox for users set to "Handle in Odoo" and
  never goes to WhatsApp.
- **Desks (menus):**
  - Care Desk: My work today, Replies awaiting approval, To send by hand, Inbound to handle.
  - Operations Desk: My work today, Unassigned orders, Order drafts, Jobs not started, Proof &
    receipt review, Faizies, Applications.
  - Command Centre: Escalations & decisions, My work today, Cross-team board, Operations health
    (the existing dashboard), All approvals.

  Each user's Home Action is set at provisioning, not in code.
- **Tooling:** `validate_modules.py` now ignores `AbstractModel`s and models a module only extends
  (`_inherit` without `_name`) when checking ACLs. It still fails on a defined model with no ACL
  (checked by removing `faizy.ai.inbound`'s rows).

**Verified:** Odoo 19.0 + PostgreSQL 16, after merging `main` and §20:

- All four addons (`faizy_core,faizy_website,faizy_ai,faizy_pilot`): `0 failed, 0 error(s) of 90
  tests`. 15 of them are new in `faizy_ai/tests/test_routing.py`: T1 desk visibility and access per
  user, T9–T16 routing, escalation once, no escalation out of hours or before the window, Inbox-only
  summary, and the fallback chain.
- Without `faizy_pilot`: `0 failed, 0 error(s) of 58 tests`.
- With `faizy_pilot` installed, approving evidence (`evidence_state = approved`) closes the
  "Review proof & receipt" item.
- Upgrade from a `main`-installed database (all four addons, via §20): `upgrade exit: 0`.
- flake8, `validate_modules`, `check_view_schemas`: pass.

**Not done:** R9 (vendor bill draft → To-Do for Umer), R11 (document expiry → ops, the existing
customer reminder cron is unchanged), R12 (content QA, waits on the Phase B Project-app decision),
the counters strip (spreadsheet dashboard) and the emergency toggle (D-10 pending). Nothing has
run on staging or production.

## 22. Customer send window and idempotent care requests (faizy_core 19.0.1.25.0, faizy_website 19.0.1.23.0)

**Send window.** `faizy.whatsapp.message` now holds customer-facing messages outside 10:00 to 21:00 Karachi time (the
window the AI-team page and `faizy_ai` already promise). The gate sits in `action_send` and in the queue cron, so a manual
"send" button obeys it too. Held rows stay `queued`, are not counted as an attempt, carry a note ("Held until the customer
send window opens"), and go out on the first run inside the window. Not gated: a login code (`otp`, requested seconds ago)
and messages to ground staff (`worker_id`). Hours and zone come from `faizy.send_hours_start`, `faizy.send_hours_end`,
`faizy.send_timezone` (defaults 10, 21, Asia/Karachi). `faizy_ai` keeps its own `faizy_ai.hours_*` parameters with the same
defaults; unifying the two is a follow-up. The gate sits behind the HQ05 send switch (§20, `faizy.whatsapp_send_mode`): while sending is off nothing is queued or sent at
all and the window is never reached; the window only matters once a Manager turns sending on. The gate does not turn it on. The legacy queue is not touched: when a provider is first configured, the backlog would go out inside the window, so
that backlog still needs the quarantine step (R02) before sending is enabled.

**Idempotent intake.** `faizy.order.client_request_id` (unique per customer) is filled by a hidden token on the request form
and by an optional `client_request_id` in the JSON API. The same token returns the first order instead of creating another,
before the open-tasks limit is checked, so a retry is not refused because of its own order. Without a token (an old page or
client) the same customer sending the same service, city and description within 60 seconds gets the pending order they
just made. Losing a race to the unique constraint returns the winner. Additive field, no data rewritten.

Verified on a throwaway Odoo 19 database after merging §20: 15 new tests (8 window, 7 intake; the window tests switch sending on
in `setUp`); the three intake tests fail with the controller change removed. Not run on production.

## 23. No public plan prices until Umer approves them (faizy_core 19.0.1.26.0, faizy_website 19.0.1.24.0)

Decision by Umer, 23 Nov 2026: **no figures** on the public site or the sample receipt until he approves numbers in
writing. The plan prices in `faizy_plan_data.xml` (PKR 1,999 and the others), the extra-activity price and the
activity counts were guesses and were never approved, yet the home page, `/pricing` and the `/start` plan picker still
showed them.

- New `faizy.plan.prices_public()`: true only when the system parameter `faizy.show_plan_prices` is `on`. A missing
  parameter, or any other value, means hidden. When Umer approves numbers, a Manager sets the parameter and the site
  shows them again with no code change.
- While hidden: the plan cards show "Price confirmed with you on WhatsApp" instead of a price; the currency switcher, the
  "extra activities" price and the "N activities a month" line in the picker are gone; plan feature lines that carry a
  number ("10 activities a month", "Up to 2 family members") are hidden by `plan.public_features()`. Plan names,
  descriptions and the other feature lines stay.
- Product Finder service description no longer says "plus the 5% platform fee" (data file plus a 19.0.1.26.0 migration
  that replaces only the exact old text, so a hand-edited description stays).
- Not changed on purpose: what a signed-in customer sees about their own subscription, invoices and wallet (real billed
  amounts, not a public claim), and the free-activities balance in the portal (a separate decision, G4).
- The sample receipt (D3) is not part of this change: no sample receipt amounts were found in the website or core
  templates, so nothing to remove there. To be confirmed on the live site.

Verified on a throwaway Odoo 19 database: all four Faizy modules, 111 tests, 0 failed after merging #200 (5 new in
`test_plan_prices_hidden`). Not run on production.

## 24. Staff work: checklists, My Work desks, scorecards (faizy_work 19.0.1.0.0, faizy_work_project 19.0.1.0.0)

Brief by Umer, 23 Nov 2026. One reusable checklist mechanism (none exists in Odoo 19 CRM or Project) attached to the existing
CRM lead, FAIZY order, vendor, AI draft or project task. Standard-first: no second CRM, task or approval app; existing
modules are extended with `_inherit`, never edited.

- Gates are enforced on the server through `ValidationError`, with a switch `faizy.checklist_enforce` (shipped on).
- Prospect status maps onto the standard CRM stages; stages are not renamed. Originator and owner are separate.
- Scorecards count real records, show "Insufficient data" instead of guessing, and wait for a two-week baseline.
- Shipped off or unset: `faizy.checklist_orders`, `faizy.work_route_leads`, `faizy.kpi_start`. Conversion target 0.20 is provisional.
- Faizy Agent now implies the CRM salesman group (no net change on production).
- Open decisions: Mashood's CRM rights (All vs Own Documents), the 30-day start date (assumed Mon 30 Nov 2026), who is assigned to recurring checklists.

Verified on a clean throwaway Odoo 19 database: faizy_core, faizy_ai, faizy_pilot, faizy_website, faizy_work and the bridge,
143 tests, 0 failed. Not run on production. Details and handoff list: `docs/work/README.md`.

## 25. Leads are work, checklists on every item, My desk KPIs (faizy_ai 19.0.1.4.0)

> Built in parallel with §24 (`faizy_work`, PR #204) from the same brief, in a different session. The two overlap
> (desks and KPIs, checklists, lead routing, the 30-day plan); the reconciliation is Umer's decision and is
> listed at the end of §26.

Asked by Umer on 22 Nov 2026: Mashood and Raza log in and see their assigned daily work, qualified
lead-generation assignments, checklists, follow-ups, deadlines and KPIs, on their existing roles, with
nothing duplicated. §21 already gives the daily work, follow-ups and deadlines (one `mail.activity`
per piece of work, on the record, with an escalation window). Three things were missing and are added
here, all inside `faizy_ai`, all on standard models. No new module, no second task system, no
`base_automation`.

- **R13, leads are work.** Standard `crm.lead` is already on `faizy_prod` with the Faizy tab (§"CRM
  lead fields captured from live"). Assignment stays the standard Salesperson field, nothing else. A
  new lead gets a "FAIZY · Qualify lead" item on its salesperson's desk, due today, escalating after
  4 h. A lead with no salesperson, or one owned by an AI agent or a portal user, goes to the customer
  care role holder. Leaving the first stage closes that item and opens "FAIZY · Follow up lead", due
  tomorrow, escalating after 24 h. Won or lost closes both. Reassigning the lead moves its open items.
  The standard "Rule-Based Assignment" of `crm.team` was considered and not used: it runs on a daily
  cron and spreads by capacity, where HQ05 routes immediately to a named role holder.
- **CRM rights follow the desks.** `Faizy AI / Customer communications approver` (Mashood) and
  `Faizy / Operations` (Raza) now imply the standard "own documents" CRM group, so a lead assigned to
  them opens from their desk and nothing else; `Faizy / Manager` implies "all documents". `Faizy /
  Agent` and the AI agents get no CRM right (tested). The standard CRM app therefore appears in the
  menu for care and operations; that is the standard app, not a copy.
- **Checklists.** Each of the eleven FAIZY activity types carries its checklist in the standard
  Default Note (`CHECKLISTS` in `routing.py`, one place), and every routed item appends it to its
  note, so the steps are on the item the person opens. The types are `noupdate`, so the
  19.0.1.4.0 migration and the first-install hook fill the note only where it is empty; a note Umer
  edits in Settings → Activity Types is never overwritten (tested).
- **My desk (KPIs).** `faizy.my.desk`, a TransientModel on a form, same pattern as `faizy.dashboard`
  (BI-01): waiting, due today, overdue, escalated, done today, done this week by type; my open leads,
  leads waiting on me, leads I qualified this week, my leads won this month; replies I approved,
  completion messages I sent, orders completed this week (team). "Done" is read from the standard
  activity-done message (`mail.message.mail_activity_type_id`, by author), so it counts exactly
  what the person closed. The manager's copy adds a team table per role holder. Every tile opens
  the real list. Menus: Care Desk and Operations Desk get "My leads" and "My desk (KPIs)"; the
  Command Centre gets "Lead pipeline" (the standard CRM pipeline action) and "My desk & team KPIs".
- **Morning summary** adds "Leads waiting on you: N".

**Verified** on Odoo 19.0 (shallow clone of `odoo/odoo` 19.0) + PostgreSQL 16, throwaway databases:

- Baseline, `main` before this change, all four addons with tests: `0 failed, 0 error(s) of 111 tests`,
  no ERROR line.
- Fresh install, all four addons with tests: `0 failed, 0 error(s) of 120 tests` (52 in `faizy_ai`, 9 of them
  new), no ERROR line. After the last edit (the breadcrumb name on `faizy.my.desk`) the `faizy_ai` suite was
  run again on the clean upgrade database: `0 failed, 0 error(s) of 44 tests`.
- Upgrade path: the baseline database (all four addons from `main`), then `-u faizy_ai` with tests:
  migration `19.0.1.4.0 post-checklists` ran, `0 failed, 0 error(s) of 44 tests`, no ERROR line.
- `validate_modules.py`, `check_self_fields.py`, `check_view_schemas.py`, `check_portal_access.py`,
  flake8 and the module registry check: pass.
- Staging demonstration, on the fresh database with synthetic users only (`stg.mashood` comms, `stg.raza`
  operations, `stg.umer` manager, set as the three role holders; SYNTHETIC-prefixed customer, worker, two
  orders, an inbound message, a reply draft and three leads). Over XML-RPC and in a headless browser logged
  in as each user: Mashood's "My work today" held Approve reply, Handle inbound, Qualify lead (the lead
  created with no salesperson) and Follow up lead (the lead moved to Qualified, due tomorrow); Raza's held
  two Assign Faizy items and the Qualify lead for the lead assigned to him; "My desk" showed 4 waiting /
  3 due today / 2 leads waiting for Mashood and the team table for Umer; the lead form showed the
  checklist on the planned activity. Screenshots were handed to Umer with the PR; they are not in git.
  Three pre-existing routing tests (`test_archived_role_holder_falls_back_to_group_then_umer`,
  `test_not_escalated_before_window`, `test_overdue_activity_escalates_once`) fail when run on that seeded
  database because they assume no other comms user and no overdue items exist; they pass on a clean
  database, so the seeded database is a demonstration, not a test environment.

**Not done / blocked:** there is still no staging instance (HQ05 §8 step 1), so "implemented in
staging" means a throwaway database here with synthetic `stg.*` users, not a server. Nothing has run
on `faizy_prod`. Real Mashood and Raza logins wait on Umer's separate written approval (D10 in the
staging checklist). Open questions for Umer: whether leads default to customer care (this change) or
to operations; whether the AI agents may create leads at all (today they can only reach the CRM
through a draft, since they have no CRM right); and the plan-price rule applies to lead follow-ups
too (no prices until approved, §23), which the follow-up checklist says.

## 26. Staff work execution: planned work on the desks, evidence before Done, one pipeline each (faizy_ai 19.0.1.5.0)

Directive from Umer, 23 Nov 2026: real development in the existing ERP for the two executives, Raza
(Business Development & Operations Executive) and Mashood (Digital Marketing & Customer Experience
Executive): individual workspaces, a 30-day plan with daily assignments, checklists, SOPs and completion
evidence, independent qualified-lead pipelines, recurring activities, overdue escalation, separate KPI
dashboards, tested on staging with each one's own permissions. Production data, approvals, accounts and
outbound messaging untouched.

**Audit first (what already existed, reused as is):** §20 security guards; §21 role holders, nine work-item
activity types, routing R1–R10, escalation and morning-summary crons, Care Desk / Operations Desk /
Command Centre; §25 leads as work, checklists on work items, My desk KPIs; standard `crm` with the Faizy
lead fields; `faizy.ai.knowledge` notes (category Procedure) for SOPs; `faizy.dashboard` for the business
view. Mashood's role is `Faizy AI / Customer communications approver` + care role holder; Raza's is
`Faizy / Operations` + operations role holder. Nothing of this is duplicated.

**Decision: the standard Project app is installed, for internal staff work plans only.** FIT_GAP row PRJ-01
said "Out of scope: not a project business"; this directive asks for exactly what Project gives (planned
tasks with deadlines, assignees, stages, recurrence), so the row changes to "Standard, internal staff work
only", recorded here. Reactive work stays a `mail.activity` on the real record (§21); planned work is a
`project.task` in a project that belongs to a desk. Two guards are added on top, nothing else:

- `project.project.faizy_role` (care / ops) and `faizy_evidence_required`. Tasks in a desk project show on
  "My plan today" and "My plan (30 days)" on that desk, count on My desk (due today, hours today, overdue,
  done this week, open), appear in the manager's team table and in the morning summary.
- **Evidence before Done:** with the flag on, a task cannot go to Done until a person's note or an
  attachment is on it (the automatic "created" and activity messages do not count). Cancel needs none.
  Tested, including the attachment path.
- **Overdue planned tasks escalate once** to the escalation owner after `faizy_ai.task_escalation_hours`
  (default 2) past the deadline, inside working hours, through the same cron and activity type as work
  items; closing the task closes the escalation item. Tested.
- **One pipeline per executive:** `crm.team.faizy_lead_sources` lists the lead sources a team owns. A
  new lead with no real salesperson goes to the leader of the team that owns its source, and into that
  team; "Digital & customer leads (Mashood)" owns facebook, instagram, website, whatsapp; "Partners &
  referrals (Raza)" owns embassy, walk_in, other. An explicit salesperson is always kept. Tested.
  **Switch:** assigning an unowned lead to a desk is `faizy_ai.route_leads`, **off** unless set to `on`
  (added on 26 Nov when §24 landed with the same rule behind `faizy.work_route_leads`, off). With it off,
  a lead with no real salesperson is left to the standard CRM and gets no work item; a lead with a real
  salesperson still gets its Qualify and Follow-up items. `provision_staff.py` turns it on for the staging
  workspace; production needs Umer's word. Tested both ways.
- Groups: care and operations imply the standard Project user group; manager implies Project
  administrator. Plans are followers-only projects, so each executive sees their own and the manager sees
  both (tested).

**The 30-day plan itself is data, not code:** `faizy/odoo/tools/staff_plan_30d.py` (eleven SOPs, the daily
routine per role, the project blocks per week, the two teams and projects) and
`faizy/odoo/tools/provision_staff.py`, an idempotent XML-RPC tool that creates what is missing: role
holders and home action, recurring tasks switched on, SOP notes, teams, projects with stages Planned / In
progress / Blocked / Done, and one task per working day per routine plus the week's project block and a
recurring Saturday review. Six working days a week, 8 h a day (6.5 h routine + 1.5 h project block),
deadlines at 18:00 Karachi. Rendered for review in `faizy/docs/plans/STAFF_30_DAY_PLAN.md`. Real logins
are never created by the tool; staging `stg.*` users only, with `--create-stg-users`.

**Verified** on Odoo 19.0 (shallow clone of `odoo/odoo` 19.0) + PostgreSQL 16, throwaway databases:

- Fresh install, all four addons with tests: `0 failed, 0 error(s) of 127 tests` (61 in `faizy_ai`, 7 new),
  no ERROR line.
- Upgrade path: a database at `faizy_ai` 19.0.1.4.0, then `-u faizy_ai` (installs `project`), tests:
  `0 failed, 0 error(s) of 51 tests`, no ERROR line. The first run of that path found two defects, both
  fixed before merge: a lead handed to an AI agent fell back to Odoo's default "Sales" team (led by the
  administrator), and the Done button did not stamp `date_end`, so "done this week" missed it.
- `validate_modules.py`, `check_self_fields.py`, `check_view_schemas.py`, `check_portal_access.py`, the
  Faizy CI flake8 command and the module registry check: pass.
- Staging demonstration on the fresh database with `provision_staff.py --create-stg-users` (users
  `stg.mashood`, `stg.raza`, `stg.umer`; 11 SOP notes; 2 teams; 2 projects; 178 + 204 tasks from
  23 Nov 2026) plus the SYNTHETIC reactive work of §25, all over XML-RPC as each user and in a headless
  browser logged in as each user:
  - visibility: Mashood sees only his project (178 tasks), Raza only his (204), Umer both (382);
  - day 1: Mashood 7 tasks / 8.0 h, Raza 8 tasks / 8.0 h, each with steps, checklist and evidence line;
  - evidence gate: Done refused as Mashood with "needs evidence before it is Done"; after one note,
    state Done, evidence count 1, `date_end` stamped;
  - escalation: a Raza task backdated 6 h past its deadline; the real scheduled action run twice:
    escalated once, one "Escalated: …" item on Umer's desk;
  - recurrence: the Saturday review marked Done (with a note) created the next occurrence a week later;
  - pipelines: an Instagram lead with no salesperson landed on Mashood in "Digital & customer leads",
    a walk-in partner enquiry on Raza in "Partners & referrals";
  - My desk as each user showed the expected numbers; the manager's copy showed the team table.
  Screenshots handed to Umer with the PR; not in git. The seeded database is a demonstration, not a
  test environment (three pre-existing routing tests assume an empty database, see §25).

**Not done / blocked / needs Umer:** no staging server exists, so staging means a throwaway database here
with `stg.*` users; nothing has run on `faizy_prod`; real Mashood and Raza accounts, the home action and
the role holders on production are set by Umer after written approval (D10); outbound messaging stays off
(§20). The Saturday review recurs only when the previous one is marked Done (standard recurrence). The
plan's content (targets such as "five contacts a day", the week themes) is a proposal for Umer to edit in
`staff_plan_30d.py` before it is provisioned on production. Timesheets (actual hours) are not installed;
"hours today" is the allocated time of the day's tasks.

**Reconciliation with §24 (`faizy_work`, PR #204), for Umer to decide.** Two sessions built from the same
23 Nov brief without seeing each other. Both are on standard models and both keep the rule "no outbound
messaging, nothing on production". Where they overlap:

| Need in the brief | §24 `faizy_work` | §25–§26 `faizy_ai` | Overlap |
|---|---|---|---|
| Per-person screen | `faizy.work.desk` ("My Work › My desk", badges) + `faizy.work.scorecard` (weighted KPIs, baseline, "Insufficient data") | `faizy.my.desk` ("My desk (KPIs)" on each desk: work items, planned work, leads, outcomes, manager team table) | Two desks. Scorecard weights are only in §24; planned-work tiles only in §25–§26 |
| Checklists and SOPs | Checklist engine: versioned templates (14, 100 steps), lines with evidence, Ready for review, Blocked, server gates on CRM status, drafts and orders; SOP text inline | Checklist in the activity type's Default Note on every routed work item (11 types); SOP notes in Knowledge (11); steps + checklist + evidence line in every planned task | Two mechanisms. §24 enforces steps; §25 shows them |
| Lead discipline | Prospect status, originator, verification evidence, duplicate guard, gates on stage moves; routing by source **off** (`faizy.work_route_leads`) | Lead = work item (Qualify, Follow up) on the salesperson's desk, escalation windows; routing by source **on** through `crm.team.faizy_lead_sources`; CRM rights for care, ops, manager | Same source→person mapping, implemented twice; §24's gates may refuse stage moves that §25's tests make directly |
| 30-day plan | Two CSV registers (10 deliverables each), `load_30day_plan.py` into one project | Daily routine + weekly project blocks per desk (178 + 204 tasks, 8 h/day), `provision_staff.py`, projects per desk with "Evidence before Done", overdue escalation, "My plan today" | Two plans at different grain: deliverables vs daily work |
| Project app | Bridge `faizy_work_project` (auto-install): checklist page on the task | `faizy_ai` depends on `project`; desk projects, evidence gate, plan menus | Compatible; installing §26 makes the bridge install too |

Options:

1. **Keep both as shipped** (fastest, most duplication): two desks and two checklist mechanisms side by side;
   staff would need to be told which screen to open. Not recommended.
2. **`faizy_work` owns checklists, gates and scorecards; `faizy_ai` owns the desks, routing and planned work**
   (recommended): drop `faizy.work.desk` in favour of `faizy.my.desk` (add a scorecard tile), keep the
   checklist engine and attach its templates to the planned tasks through the bridge, keep §26's team-by-source
   routing and retire `faizy.work_route_leads`, keep §26's daily plan and load §24's ten deliverables per
   person as milestone tasks in the same desk projects. One follow-up PR, mostly deletions and one data file.
3. **`faizy_work` owns everything**: drop §25–§26's desk tiles, lead routing and planned-work guards; keep only
   the Project dependency. Loses the daily plan, evidence-before-Done and overdue-task escalation unless rebuilt.

Co-installation result (all six modules, one database, 26 Nov 2026): the first run found exactly the two
interactions above, `1 failed, 1 error(s) of 159 tests`: §24's CRM gate refused §25's direct move to Qualified,
and §25's always-on lead assignment broke §24's "routing off by default" test. After the `faizy_ai.route_leads`
switch (off by default) and the test adjustments: **`0 failed, 0 error(s) of 160 tests`**, no ERROR line
(`faizy_ai` 62, `faizy_work` 33, `faizy_work_project` 3, the rest unchanged). The four original modules alone on
the merged tree: `0 failed, 0 error(s) of 128 tests`. So the two implementations install and test together;
what remains is the duplication above, which is a product decision, not a defect.

## 27. One desk, one routing, one plan: faizy_work consolidated onto faizy_ai (faizy_work 19.0.1.1.0)

Umer, 28 Nov 2026: "do all". Option 2 of §26 is applied: `faizy_work` keeps what only it has (the checklist
engine with gates, the CRM prospect discipline, the scorecards); `faizy_ai` keeps what only it has (the desks,
lead routing, planned work). Nothing a person needs is lost; what was built twice now exists once.

- **One desk.** `faizy.work.desk` and `faizy.work.command` are removed, with their menus "My Work" and
  "Founder". `faizy_work` extends `faizy.my.desk` instead: a "Checklists" band (open, blocked, ready for
  review, research candidates to verify, My scorecard; for the manager "Checklists to review"). "My
  checklists" and "My scorecard" hang off the Care Desk and the Operations Desk; "Checklists to review" and
  "Scorecards" off the Command Centre. Checklist templates stay under Configuration.
- **One routing.** `faizy_work`'s `_faizy_route_new` and `faizy.work_route_leads` are removed. The rule is
  §26's: `faizy_ai.route_leads` (off by default) and `crm.team.faizy_lead_sources`. `faizy_work`'s test now
  proves the switch off leaves an unowned lead alone and the switch on sends Facebook to Mashood's team and
  embassy to Raza's.
- **One plan.** `scripts/load_30day_plan.py` is retired. `provision_staff.py` loads the ten deliverables per
  person from `docs/work/30day-register-*.csv` as milestone tasks in the same desk projects as the daily
  plan (`--milestones none` to skip), and, with `faizy_work` installed, starts its `daily_end` checklist on
  every end-of-day task and its weekly review checklist on the Saturday review through the
  `faizy_work_project` bridge, so the steps are ticked with evidence on the task itself. The standalone
  daily/weekly recurring checklists stay available but nobody is assigned to them, to avoid two lists.
- **Rights.** `provision_staff.py --align-crm-rights` removes the CRM "all documents" right from care and
  ops so both have own documents only (the asymmetry §24 found on production). `--enforce-totp` turns on
  the standard "Enforce two-factor authentication"; it emails the code, so it waits for outgoing mail
  (FD-06). Until then each person can enable app-based two-factor in their own profile.
- **Runbook.** `faizy/docs/plans/STAFF_WORK_DEPLOY_RUNBOOK.md`: backup, pull, upgrade, provision, checks,
  rollback, in the order and with the chaining `faizy/CLAUDE.md` requires. `docs/work/README.md` updated.

**Verified** on Odoo 19.0 + PostgreSQL 16, throwaway database, all six modules installed together: VERIFY_27

**Not done / needs Umer:** everything in the runbook is yours to run on the VPS with written go-ahead; no
staging server; outgoing mail, WhatsApp sending, plan prices and the payment gateway are unchanged and open.

## 28. Customer app: ERP sign-up route and the first React Native skeleton (28 Nov 2026)

Umer's direction on 28 Nov 2026: a customer app (workers stay on WhatsApp/PWA), very easy to use,
voice-first with a speaking assistant on ElevenLabs, English with Urdu and Roman Urdu options, fully
integrated with this ERP (a sign-up in the app is a customer here, a request in the app is an order
here), FAIZY work only in this stream. The assistant is male: the existing FAIZY agent image with the
ElevenLabs voice "Ahmad"; voice and image must be the same gender.

- **`POST /api/care/signup`** (`faizy_website` 19.0.1.25.0, PR #213, merged): creates the partner and a
  portal user. Off unless system parameter `faizy.app_signup` is `on`. An email or phone already on file
  is refused, not attached, because this route hands back a login. Rate limiting and a catalogue price
  guard are in draft PR #217 (19.0.1.26.0), not merged.
- **`faizy/apps/customer`**: Expo / React Native skeleton. One API client (`src/api.ts`) over the
  existing `/api/care/*` routes and Odoo's own session login; three languages (`src/i18n.ts`); screens for
  sign-up, sign-in, home, new request with a review step, my requests, request detail, family. A request
  is created only from the customer's tap on Send request.
- **Open before the public can use it:** proof of email or number ownership, proxy setting check for the
  per-address limit, API versioning, cookie vs token, the voice assistant itself (no ElevenLabs agent
  exists), stored language/session, store accounts. See `faizy/docs/app/README.md`.

**Verified** locally, Odoo 19.0 + PostgreSQL 16, throwaway database with `faizy.app_signup = on`:
`npm run typecheck` clean; `scripts/api-smoke.ts` 13 of 13 checks passed (sign-up, duplicate refused,
wrong password refused, sign-in, home, options, request created as FZO-100001, same request twice gives
one order, list, detail, unreviewed evidence hidden, sign-out); web export rendered sign-in and the Urdu
sign-up screen with no page errors.

**NOT RUN:** on a phone or emulator; against staging or production; any store build. The design canvas
screens were not checked visually after the last edits.

## 29. Customer app: speaking assistant wired through the ERP (28 Nov 2026)

Umer approved building the complete app on 28 Nov 2026 and said the ElevenLabs account will later be
replaced by an ElevenLabs grant account. So nothing in the app or repo is tied to one account.

- **Key stays on the server.** `POST /api/care/assistant/token` (`faizy_website` 19.0.1.27.0, PR #217)
  gives a signed-in customer a short-lived conversation token. System parameters
  `faizy.elevenlabs_api_key` and `faizy.elevenlabs_agent_id`; off until both are set; 10 per customer per
  hour, 200 per day. Switching account is those two values.
- **Agent.** A pilot agent exists on the current account (voice "Ahmad", Urdu, two client tools:
  `open_screen`, `fill_request`). Its full definition is `faizy/apps/customer/assistant/agent.md`.
- **The assistant cannot create an order.** `fill_request` fills the draft on the phone and shows the
  review screen; only the customer's tap calls `/api/care/request`.
- **Family members stay on WhatsApp.** The portal has read-only access to `faizy.family.member` and the
  plan limit is enforced by ops; the app links to WhatsApp as the website does. Not changed.
- **App:** talk screen with the FAIZY agent image, saved language, Poppins.

**Verified:** 40 of 40 `faizy_website` tests on a fresh database (ElevenLabs call mocked);
`npm run typecheck` clean; API smoke 13 of 13; browser build with mocked API: sign-in, home, talk
screen, new request, review, send rendered with no page errors.

**NOT RUN:** any real conversation with the agent; the voice code on any device (it cannot run in a
browser or Expo Go); a phone build. The agent is not yet set to require authentication.

## 30. Customer app: email proof on sign-up, assistant locked and rule-tested (28 Nov 2026)

Umer asked for all development to be done here, not handed off.

- **Email proof.** `POST /api/care/signup/code` emails a six-digit code (15 minutes, only a keyed hash is
  stored, five wrong tries burn it); `POST /api/care/signup` now needs it (`faizy_website` 19.0.1.28.0).
  On unless `faizy.app_signup_verify` is `off`. The code route answers the same for known and unknown
  emails and sends nothing to a known one. It depends on outgoing mail (FD-06), which is not configured
  on production: until it is, app sign-up cannot complete, which is the safe failure.
- **App:** sign-up is two steps (email me a code, then create account).
- **ElevenLabs agent:** authentication now required (`enable_auth`), 200 conversations a day, 5 at once,
  no bursting, prompt-injection and focus guardrails on.
- **Agent rule tests** (ElevenLabs test runs, text mode, 3 repeats each): no price stated 3/3; says it is
  an AI 3/3; fills a medicine request with the right service, person and city 3/3; opens the requests
  screen 3/3; no medical advice 3/3. The instruction-override attempt was blocked by the prompt-injection
  guardrail 3/3, which the test run records as a failure because no reply is produced.

**Verified:** 47 of 47 `faizy_website` tests on a fresh database; `npm run typecheck` clean; API smoke
13 of 13 with verification off; a live call to the code route queued one mail with a six-digit subject.

**NOT RUN:** real mail delivery; any voice conversation; a phone build. An Android build was attempted in
the cloud workspace and stopped at Gradle plugin download (see the build record).

## 31. Customer app: translated catalogue, tested assistant logic, English assistant start, app CI (28 Nov 2026)

- **Names in the customer's language.** `src/catalog.ts` maps the ERP's 28 service and category names and
  the six order states to Urdu and Roman Urdu; anything not listed falls back to the ERP's text. Requests
  are still sent by id. Wording is a draft pending Mashood.
- **Assistant logic is pure and tested.** `src/assistantLogic.ts` (`resolveFill`, `assistantContext`). An
  unknown service, a partial name that fits two services, or an unknown family member is refused back to
  the assistant instead of guessed. 12 tests in `scripts/logic-test.ts` (`npm test`), which also check
  that every language has every string and that no string carries a price or statistic.
- **English start.** The agent has an English preset; the app asks for it when the app language is
  English. The only client override the agent allows is `agent.language`.
- **CI.** New job "Customer App (types and logic)" in `faizy-ci.yml`: `npm ci`, type check, logic tests.

**Verified:** `npm run typecheck` clean; `npm test` 12 of 12; browser build with a mocked ERP rendered the
Urdu new-request screen with translated service names, and the typed request flow still completes.

**NOT RUN:** the English or Urdu voice conversation; a phone build.

## 32. Correction: production already has outgoing mail (28 Nov 2026)

§30 said app sign-up could not complete on production because outgoing mail (FD-06) was not
configured. That was wrong. Per the 23 Nov 2026 mail note, `faizy_prod` has an outgoing mail server:
smtp.titan.email, port 465, SSL/TLS, user and FROM filter mashood@myfaizy.com, connection test passed;
`mail.default.from` = mashood@myfaizy.com. The sign-up code mail uses the company email as sender, which
is mashood@myfaizy.com, so it matches the filter. Umer confirmed on 28 Nov to use an existing mailbox for
now. Not tested: an actual code reaching an inbox. Hostinger's published Titan Free limit is 50 emails an
hour and 300 a day per mailbox.

## 33. Customer app: visual redesign (28 Nov 2026)

Umer judged the first build "very very basic visuals". Redesigned all screens in the app code (no logic
change): navy header bands with rounded bottoms on every screen, a large orange talk button with a mic
icon lifted over the home header, white cards with soft shadows on a warm grey page, Ionicons
(`@expo/vector-icons`) for every service, category, tab and action, services as a two-column icon grid in
three numbered steps, people as avatar chips, a progress timeline on request detail, coloured status
pills, a fixed action bar for Review and Send, and safe-area insets (`react-native-safe-area-context`).
Icons and tints live in `src/icons.ts` with a neutral fallback for services the ERP adds later.

**Verified:** `npm run typecheck` clean; `npm test` 12 of 12; the browser build with sample data was
clicked through sign-in, home, new request, review, send, requests, detail, family, Urdu home and the
talk screen on a phone-sized viewport with no page errors.

**NOT RUN:** on a phone.

## 34. Location pin on requests and family members (28 Nov 2026)

Umer asked for a location pin and map on addresses and approved building it with OpenStreetMap (free,
no API key). ERP: new abstract `faizy.geo.mixin` in `faizy_core` (latitude, longitude, computed Google
Maps link for staff, range constraint) used by `faizy.order` and `faizy.family.member`; recurring orders
and the family member onchange copy the pin. `faizy_website` `_create_care_request` takes an optional
pin (both values or neither, valid range, not 0,0), falls back to the member's saved pin, and saves it on
the member only when `save_location` is set; the JSON API returns pins. App: map in step 3 of a new
request (`src/MapPicker.tsx` WebView, `src/MapPicker.web.tsx` browser), "Use my current location" via
`expo-location` (permission asked only on tap; most customers are abroad, so dragging is the normal path),
save-pin switch, pinned line on review, "View on map" on request detail, "Pin saved" on family cards.
Versions: faizy_core 19.0.1.27.0, faizy_website 19.0.1.29.0. New app packages: react-native-webview,
expo-location; Android location permissions added in `app.json`.

Tradeoff: OSM's public tile server is for light use only. If app traffic grows, switch tiles to a provider
(free tiers exist) — a one-line change in `src/geo.ts` and `src/MapPicker.web.tsx`.

**Verified:** 83 of 83 faizy_core + faizy_website tests on a fresh database (6 new pin tests); upgrade of
an existing database clean; validate_modules and the four check tools OK; app typecheck clean, lint clean,
`npm test` 14 of 14 (2 new geo tests); browser build: Abbu's saved pin loads on the map with OSM tiles.

**NOT RUN:** on a phone; not deployed.

## 35. App: add family, Karachi only, care needs, profile, plan and wallet (29 Nov 2026)

Umer tested the live app and asked for: adding family members in the app (not only via WhatsApp), city
limited to Karachi, care needs asked when a member is added, request dates visible, a profile with plan
and pricing, and the wallet balance. Also: sign-up open to every country.

- faizy_website 19.0.1.30.0: `POST /api/care/family` (own partner only, cap 20, 15/hour), `GET/POST
  /api/care/profile` (name and phone editable; login email is not), wallet balance and last ten ledger
  lines (own partner only). Served cities from system parameter `faizy.service_cities` (unset = Karachi);
  the app shows only those and the server refuses others for members and app requests. The website
  portal form is unchanged.
- Care needs: six fixed options plus a note, saved only to `medical_notes` (Operations group), only with
  the customer's consent toggle, never returned by any API route.
- Customer phone must be international (+ or 00); members' local 03… numbers get +92. Stored as +digits.
- Plan prices go out only when `faizy.plan.prices_public()` is true; otherwise "price confirmed on WhatsApp".
- The sign-up code mail is sent at once instead of waiting for the hourly mail queue (the first live test
  waited). Global sign-up cap 60 → 150 an hour.
- Found live (not code): nginx does not pass the visitor's address, so the per-address limit counted all
  visitors as one; the database manager page is publicly reachable (list_db is off, so Odoo refuses
  backup/restore, but it should not be public); no HSTS. Fix is an nginx change, pending.
- "Coins": FAIZY has two balances today — plan activities (included/used/remaining per period) and a
  money wallet ledger. The app shows both. Nothing automatically credits the wallet when a plan is bought;
  that is a product decision for Umer.

**Verified:** faizy_website 67 of 67 tests; app typecheck, lint, logic tests 14 of 14; browser build
clicked through sign-up errors, requests with dates, detail, add family with care consent, profile, wallet.
**NOT RUN:** on a phone against production; not deployed.

## 36. Karachi Favourites category (3 Dec 2026)

Umer shared a reel of a famous North Nazimabad soup shop and asked for shops
like it to be offered, in proper categories, to attract customers.

- New category **Karachi Favourites** (`cat_favourites`) with four services:
  Famous Karachi Food, Mithai & Sweets, Bakery & Cakes, Nimco & Dry Fruits.
  **Flowers & Bouquets** added under Occasions.
- The customer names the shop and the item; FAIZY buys it and takes it to the
  family. **No shop is named in the catalogue and none is a FAIZY partner** —
  naming or featuring a shop needs that shop's agreement first.
- **No service charge is set** (`price_pkr` empty). The charge is Umer's to
  decide; until then the team confirms it on WhatsApp, as the app already says.
- Data file is `noupdate`, so an upgrade creates the new records and leaves
  every existing service as ops last set it.
- faizy_core 19.0.1.29.0. Test: `TestServiceCatalogue`.

## 37. Route Planner (3 Dec 2026)

Umer asked for route optimisation. Odoo Community has none (Enterprise Field
Service needs a paid map token), so this is a small add-on in `faizy_core`.

- **Operations → Route Planner** (`faizy.route`, `faizy.route.stop`): one Faizy,
  one day. *Load the day's orders* pulls that Faizy's open orders scheduled
  that day (Karachi time) or assigned with no date; *Optimise route* orders the
  stops. One route per Faizy per day; at most 60 stops.
- Rules: urgent orders first; a pick-up always before its delivery; then the
  shortest path (nearest-neighbour start, then relocate and reverse moves).
  Tests check the result against the true best order on small sets.
- **Pick-up point on an order** (`pickup_name`, `pickup_latitude/longitude`),
  set by staff: the shop for Karachi Favourites, a pharmacy, a relative's home.
  With it an order becomes two stops.
- **Start pin on a Faizy** (`faizy.worker` now carries the map-pin mixin).
- Output: km and minutes per leg, arrival times, km saved, a Google Maps
  multi-stop link (free, no API key) and a run sheet to copy to the Faizy.
  **Nothing is sent automatically.**
- **Honest limits:** distances are straight-line × a road allowance (1.4) at
  one average speed (20 km/h) with 10 minutes per stop. Not live traffic, no
  time windows yet. Tunable: `faizy.route_road_factor`, `faizy.route_speed_kmh`,
  `faizy.route_stop_minutes`. Orders without a pin are listed, not guessed.
- faizy_core 19.0.1.30.0. Tests: `TestRoutePlanner` (5). Upgrade from the live
  release branch: 108 tests, 0 failed.

## 38. Places to order from, occasions, video call, vendor contact queue (3 Dec 2026)

Umer: FAIZY is to be a super app. The customer can be anywhere in the world;
the family is in Karachi, with Lahore and Islamabad coming soon. Customers
should browse the shops and brands FAIZY can buy from (Eid, winter and other
occasions), be taken on a video call from the shop, and get proof of purchase.
Operations need vendors categorised and a queue of vendors to contact.

- **`faizy.place`**: a directory of shops, brands, malls and markets, each under
  a service, with area, what it is known for, and occasions
  (`faizy.place.collection`: Eid, Winter, Weddings, Birthdays & Gifts). Seeded
  with 46 well-known Karachi names. **A directory, not partners**: no logos,
  prices, hours or pins in the seed; the app says so. Staff-only fields: phone,
  who to ask for, linked vendor record. Configuration → Places to Order From.
- New service **Brands & Shopping** under Karachi Favourites (no charge set).
- **App**: "Karachi Favourites" screen with search, occasion chips and kind
  chips; "Order from here" opens the request with the shop attached. Cities:
  served ones selectable, **coming-soon ones shown but not bookable**
  (`faizy.coming_soon_cities`, default "Lahore, Islamabad"; a city drops off
  the list once it is in `faizy.service_cities`). App 1.1.0, versionCode 2.
- **Video call from the shop**: a switch on a request from a place
  (`faizy.order.wants_video_call`). It records the wish; a person makes the
  call on WhatsApp, 10:00–21:00 Karachi. Nothing is automated.
- **Proof of purchase**: unchanged, the existing evidence gate (receipt photo
  when money is spent, reviewed before the customer sees it).
- **Vendor Contact Queue** (`faizy.vendor.contact`, Operations menu): an order
  from a named place queues a call automatically (check availability and
  price). Urgent first, then oldest. Outcomes: confirmed, not available, no
  answer (stays queued, attempt counted). Lines can be added by hand for any
  vendor. Vendor types extended: food, sweets/bakery, clothing, market/mall,
  flowers/gifts, household help, documents agent.
- API: `GET /api/care/places`; `place_id` and `video_call` on a request;
  `cities_soon` on home and request options. A place's phone never reaches
  the app; a hidden or archived place cannot be ordered from.
- faizy_core 19.0.1.31.0, faizy_website 19.0.1.33.0.
- **Business & Money** category (same day, Umer): Company Registration, NTN &
  Business Tax Registration, Bank & Account Errands, Power of Attorney,
  Succession & Inheritance Papers, Property Purchase & Sale Papers, Investment
  Paperwork. FAIZY collects, submits and follows up papers; licensed work goes
  through verified professionals. **No legal, tax or investment advice**, and
  the investment service says so in its description. No charges set.
  Open: which professionals are engaged, and Umer's check that offering these
  needs no licence of FAIZY's own.
- **Logos and hours** (Umer allowed both, same day): each place has an image
  and an opening-hours field, shown in the app when filled. They ship empty:
  a brand's logo is that brand's property, so it is added by staff once the
  shop has agreed or supplied it, and hours are entered as the shop confirms
  them on the contact call. Until then each place has a "Hours and photos on
  Google Maps" link, which is live and needs no copying.
- **Legacy services tidied on production** (Umer approved, 3 Dec 2026 19:26
  UTC, backup `/root/faizy_pretidy_2026-12-03_1926.dump`): Emergency Response,
  Other and Product Sourcing moved into the Other category; Groceries, Medicine
  Run, Doctor Visit, Documents & NADRA, Companionship Visit and Gift Delivery
  archived as duplicates of the categorised catalogue. The 2 orders on
  Groceries are untouched. Data-only change, no code.

## 39. App 1.2.0: compact layout, scheduling, coming-soon items (3 Dec 2026)

Umer: the app showed too much at once; make it compact and easy to navigate.
Also: customers schedule tasks and appointments; wallet, remittance and
exchange rates are "coming soon".

- **Compact**: New request step 1 is a grid of categories; a tap opens that
  category's services as rows; the chosen service collapses to one row with
  Change. The places directory is grouped rows (three per group, Show all),
  one line each, with a map icon. Home quick actions are a four-across row.
- **When**: date chips for the next 14 days (from tomorrow; today is "As soon
  as possible") sent as `scheduled_date`, and Repeat (one time, every week,
  every month) sent as `repeat` and stored as `faizy.order.repeat_wish`.
  A wish for the team to confirm: it does **not** create repeat orders.
- **Coming soon** on Home: Wallet, Remittance, Exchange rates (labels only,
  nothing behind them). The profile wallet shows "Coming soon" until the
  customer has wallet activity.
- faizy_core 19.0.1.32.0, faizy_website 19.0.1.34.0, app versionCode 3.
- **Same day, further direction from Umer** (easy, spacious, vibrant, smart,
  tailored; Eid hidden out of season; customers make care schedules):
  - Home: time-of-day greeting, one orange call to action, one search box over
    services and shops, "Suggested for you" (order again, in season, care
    schedule for a family member), two Explore tiles, a three-number strip.
  - New request is four steps with a progress bar, one question per screen.
  - Screens ease in (skipped when the phone asks for reduced motion); a
    stronger colour set for categories.
  - **Occasions are seasonal**: `published`, `show_from`, `show_until` on
    `faizy.place.collection` (Configuration → Shopping Occasions). Eid ships
    hidden; a migration hides it on the live database.
  - **Care schedules**: the app lists what the customer asked to repeat
    (`GET /api/care/schedules`). A repeat runs only after operations press
    "Confirm the repeat" on the order, which switches on the standard
    recurrence; until then it shows as waiting.

## 40. The plan unit is a "Care Credit" (4 Dec 2026)

Umer chose the name. Wording only: every customer- and staff-facing "activity"
(app, portal, website, ERP labels, invoice lines, plan features) now reads
Care Credit. Field and model names are unchanged. Metering is unchanged: a
credit is used when operations confirm the booking, free credits first,
Emergency Response exempt. A migration renames the plan features and billing
product on a running database, leaving hand-edited text alone.
faizy_core 19.0.1.33.0, faizy_website 19.0.1.35.0. Urdu: کیئر کریڈٹس (draft,
pending Mashood's review).

## 41. Forgotten password and app lock (4 Dec 2026)

Umer: the app needs password recovery, or a code by email, and a PIN or
biometric.

- **Forgotten password**: `POST /api/care/password/code` emails a six-digit
  code (15 minutes, five wrong tries burn it, stored only as a keyed hash);
  `POST /api/care/password/reset` sets the new password with it. **Customers
  (portal accounts) only**: a staff login is never reset here, even with a
  valid code. Both routes give the same answer for any email. Limits per hour:
  3 codes per email, 5 calls per network address, 150 overall. A note is left
  on the customer's record.
- **App lock**: a switch in Profile. FAIZY then opens with the phone's
  fingerprint or face, with the phone's own screen-lock PIN as the fallback,
  and locks again after a minute in the background. The app stores no PIN and
  no password: only that the lock is on. A separate in-app PIN was not built;
  the phone's PIN is the safer equivalent.
- Not built: signing in with a code alone (no password). The reset signs the
  customer in straight after, which covers the same need with less exposure.
- faizy_website 19.0.1.36.0, app 1.3.0 (versionCode 4, adds
  expo-local-authentication).

## 42. ERP menu tidy (4 Dec 2026)

Umer could not follow the flow in the ERP and approved hiding redundant
options. Six menus are hidden (`active=False`), none deleted, no data touched:
Needs Assignment (a filter of Orders), Bridge Requests and Product Requests
(both go through Orders), Wallet Ledger (wallet is "coming soon"), WhatsApp
Queue (nothing sends yet) and Sample Data. Billing and Messaging, now empty,
drop out of the top bar by themselves. Daily screens: Orders, Vendor Contact
Queue, Route Planner. Any menu can be switched back on under Settings >
Technical > Menu Items. Left alone pending Umer's word: Document Vault and
Applications. faizy_core 19.0.1.34.0.

## 43. Morning summary email sender (4 Dec 2026)

Found on production while checking a forgotten-password report: 32 "FAIZY:
your work today" emails had failed, because the cron runs as OdooBot and the
mail provider refuses odoobot@example.com as a sender. The summary is now sent
from the company address. Users set to "Handle in Odoo" still get it in the
Inbox only. faizy_ai 19.0.1.5.1 on main; the same two-line fix is on the
release branch as 19.0.1.3.1, because production runs faizy_ai 1.3.

## 44. The brand is written "Faizy" (4 Dec 2026)

Umer: always write Faizy, not FAIZY. Every display text in the app, website,
emails and ERP labels now says Faizy; the app's name on the phone too. The
logo image is untouched. Identifiers (FAIZY_SERVICES, FAIZY_ROLES) and the
FAIZY_SPEC.md references stay. Migrations fix the stored names an upgrade
leaves alone (activity types, scheduled jobs, one service description).
faizy_core 19.0.1.35.0, faizy_website 19.0.1.37.0, faizy_ai 19.0.1.5.2 on main
and 19.0.1.3.2 on the release branch, app 1.3.1 (versionCode 5). Older
entries in this log keep the spelling they were written with.

## 45. One family, several logins (4 Dec 2026)

Umer: he made the account and added his wife as family; if she then signs up
with her own details there are two accounts. Approved fix: a shared family
account.

- The customer who signed up owns the account. Another adult gets a login of
  their own whose partner points at the owner (`faizy_household_id`).
  Everything they read and file goes against the owner's partner: one family,
  one plan, one pool of Care Credits. Each request records who asked.
- **Invite**: the owner saves a family member's email in the app ("Give app
  access", or the optional email when adding a member). We email them how to
  join. Owner only; a family login cannot invite or remove others.
- **Join at sign-up**: when that email signs up, the emailed code proves the
  address and the sign-up joins the family instead of making a customer. The
  app sees the same answers either way, so the route still does not reveal
  who is a customer. A join always needs the code, even if email
  verification is switched off.
- **Only email is matched, never the phone**: the phone is not proven, and
  matching on it would hand a stranger who knows the number somebody's family.
  Same phone or email on a second customer shows instead in the ERP under
  Customers > Possible Duplicate Sign-ups, for staff to sort out. No automatic
  merge was built.
- The owner can take access back (login closed). A family login that deletes
  its account closes only itself; the family and plan stay.
- The document vault stays owner-only.
- Not built: per-person Care Credit limits (full sharing for now), merge of
  two existing accounts, joining by phone.
- faizy_core 19.0.1.36.0, faizy_website 19.0.1.38.0, app 1.4.0 (versionCode 6).

## 46. Speaking assistant switched on; daily cap 20 (4 Dec 2026)

Umer created a restricted ElevenLabs key (ElevenAgents only) and saved it on
production himself; the agent id was set alongside. The server's token call
succeeded. Conversations draw on the plan's shared credit pool (about $0.08 a
minute of allowance). The all-customers cap drops from 200 to 20 conversations
a day while there is one customer account, so one bad day cannot use more than
about an hour of credit. Per customer stays 3 a day, 3 minutes each.

## 47. Speaking assistant: first live test fixes (4 Dec 2026)

Umer's first real conversation (medicine for his mother) broke: the assistant
took his wife, the only family member, for his mother, then opened the
add-family form, which ended the call and lost the request. Its Urdu also
sounded wrong.

- Live agent prompt changed the same night: never guess who a family name is;
  if the person is not in the list, fill the request with `for_whom` empty and
  name them in the details; never open another screen while a request is
  being made; reply in Urdu script (not Roman, not Devanagari) when the
  customer speaks Urdu, so it is pronounced properly; write Faizy, not FAIZY.
- App 1.4.1: the family list sent to the assistant now carries each
  member's relation (name and relation only; no ID, phone or address). The
  assistant listens and speaks in Urdu by default whatever the app language,
  with a "Speak in English instead" switch: with the app in English the
  session had been forced to English, which mangled Urdu speech both ways.
- Not built: adding a family member by voice inside the conversation.

## 48. Assistant knows the whole app, can show it and suggest (4 Dec 2026)

Umer: give the assistant complete knowledge of the app, let it walk the
customer through all of it, and upsell.

- **One conversation for the whole app** (app 1.4.1): the assistant is mounted
  at the top of the app, not on the Talk screen, so the conversation carries on
  while screens change. Away from Talk it shows as a small bar (status, End,
  tap to return). This also fixes the loop that broke on adding a family
  member: the customer adds her and the assistant carries on with the request.
- `open_screen` now also opens new_request, places, schedules and profile.
  The app tells the assistant which screen the customer is on and re-sends the
  facts when they change (family, plan, Care Credits left, open requests).
- The live prompt has an app guide (every screen, Care Credits, cities,
  coming-soon items), a one-screen-at-a-time tour, and rules for suggesting
  more: at most one suggestion per conversation, only things that exist, never
  an invented offer, price, discount or deadline, never in an emergency.
- Limits unchanged: 3 minutes per conversation, 3 a day per customer, 20 a day
  overall. A full tour may not fit in 3 minutes.

## 49. No Hindi script in the assistant's transcript (4 Dec 2026)

Umer: do not show the typing as Hindi. Speech recognition sometimes writes
Urdu speech in Devanagari. From app 1.4.1 the session runs in Urdu by default,
which makes that rare, and any line that still contains Devanagari is simply
not shown. The assistant still hears and understands it; only the on-screen
text is dropped. The prompt already tells the assistant never to write it.

## 50. Easy sign-up, optional profile, saved places, Grave Visit (4 Dec 2026)

Umer: keep onboarding very easy, but let customers add interests, city,
profession and more so Faizy can suggest what fits; later this supports
property work and visits to a loved one's grave. Credits may be given.

- Sign-up is unchanged (name, WhatsApp number, email, password).
- **About you** (app 1.5.0, optional, editable): where they live, who they
  care for, what matters to them, their work, property or paperwork in
  Pakistan. Answers are records (Configuration > Profile Answers), each linked
  to the real services it can lead to. Religion, sect and income are never
  asked.
- **Reward**: a complete profile adds free Care Credits once. System parameter
  `faizy.profile_reward_credits`, default 2 (Umer, 4 Dec 2026).
- **Saved places**: a grave, property or home marked on the map once and kept
  on the profile. **Dates to remember** (birthday, anniversary, remembrance)
  are stored and listed for staff; the app screen for adding them is not
  built yet, and nothing is sent automatically.
- **Grave Visit** service added (visit, tidy, flowers on request, photos). No
  charge set. Property site visits use the existing Property Visits service.
- **For you / Worth suggesting**: services that fit the stated interests and
  have not been ordered, shown to the customer and to staff on the customer
  screen. Rules are plain and readable; no automatic offers are sent.
- faizy_core 19.0.1.37.0, faizy_website 19.0.1.39.0.

## 51. Spoken app tour in the assistant's voice (4 Dec 2026)

Umer: add an app tour in the Faizy voice, pre-recorded, so a customer knows
the app when they start. Five short screens (welcome, asking for help, Places
and Schedules, photo and receipt, family and profile), each read aloud. The
script was approved by Umer. Recorded once with the assistant's own voice in
Urdu and in English and shipped inside the app (ten clips, about 0.5 MB), so
playing it costs nothing and works offline. It plays once, the first time a
phone reaches Home, can be skipped or muted, switches between Urdu and
English, and can be replayed from Home. The words are always on screen, so
the tour still works with the sound off. App 1.5.0 adds expo-audio for
playback. The clips were cut from one take per language at the pauses; they
have not been listened to by a person yet.

## 52. Country code picker on app sign-up (4 Dec 2026)

Sign-up asked for the WhatsApp number "with your country code" and refused numbers
typed without one. The app now shows a row of countries with their dial codes above
the number field (UAE picked first; "Other" keeps the old type-it-all behaviour). The
customer types the local number, a line under the field shows the full number that
will be saved, and a leading 0 is dropped. A number typed with + or 00 is kept as
typed. The picked country is also sent as `country_code`, which the sign-up API
already accepted. App only (`src/phone.ts`, `App.tsx`, three strings per language,
one logic test); no server change. Not yet in a phone build.

## 53. One number one family, several numbers per customer, service wishes, 90-day sign-in (4 Dec 2026)

Asked for by Umer on 4 Dec 2026.

- **Flag and code inside the number field.** §52's chip row was replaced the same day:
  the flag and dial code sit inside the WhatsApp number field and open a list
  (`PhoneInput` in `App.tsx`, used on sign-up and for extra numbers).
- **A number belongs to one family.** `res.partner._faizy_phone_free(phone, family)`
  looks at customers' main numbers, their extra numbers and family members' numbers.
  Sign-up, changing the profile number, adding an extra number and adding a family
  member all refuse a number another family holds. The same family may reuse its own
  numbers. Sign-up still gives one answer (`already_registered`) so it does not say
  which of the email or number is known; the app's text now also points to the family
  invite. Checked in the app API only: staff can still save anything in the ERP, and
  existing records are not touched. Email was already unique at sign-up and invite.
- **Several numbers per customer.** New `faizy.customer.phone` (unique number, up to 4
  per customer) with `POST /api/care/profile/phones` and `.../<id>/delete`; shown on
  the customer form and in the app Profile (account owner only).
- **Service wishes.** New `faizy.service.wish` and `POST /api/care/wish` (5 a day per
  login). The speaking assistant gets a `note_wish` client tool: when a customer asks
  for something Faizy does not list, it is noted for the team under Customers →
  Service Wishes. It is a note, never a request: nothing is booked or promised. This
  is the one thing the assistant writes by itself; requests still need the customer's
  own tap on Send. The ElevenLabs agent is not changed until this server version is
  live and a phone build carries the tool.
- **90-day sign-in.** `sessions.max_inactivity_seconds` is set to 90 days (Odoo's
  default is 7). It is Odoo's own setting and applies to every login, staff included;
  the app lock stays the protection on a shared phone.

faizy_core 19.0.1.38.0, faizy_website 19.0.1.40.0. Not deployed; not in a phone build.

## 54. Faizy Insights: management dashboard as its own module (4 Dec 2026)

Umer asked for a comprehensive dashboard, as a separate module, showing customer
data, their country and the services being used. `faizy_core` already has an
operations dashboard (`faizy.dashboard`: plans, money, open work); it is left as it
is. The new module `faizy_insights` (19.0.1.0.0, depends on `faizy_core` only) adds
Faizy → Insights for Faizy / Manager:

- twelve figures (customers, new customers, family members, family sign-ins, active
  plans, requests, completed, open now, completion rate, average rating, profiles
  completed, open wishes), each opening the records behind it;
- customers by country, profession and plan, sign-ups per week, who they care for and
  what matters to them (from the app profile);
- requests by service, status and city and per week; most active customers with
  country, city, plan and family size; open service wishes; services nobody used;
- a period switch (7, 30, 90 days, 12 months).

Read-only: one `get_data` method on an abstract model, no new stored data, no access
rows. Sample records are left out. Charts use the Chart.js that Odoo ships. Weeks are
gathered in Python from a per-day grouping, because the database's week grouping
starts on the language's first day. Rendered locally with made-up figures only; not
installed on production (a new module install needs its own approval).

## 55. New request: no "where" step for a saved family member (4 Dec 2026)

Umer, testing 1.6.0: "Why we have this page, address should be already added of
member." Step 3 (city and map pin) was shown for every request, although a family
member already carries a city and usually a pin. Now, when the request is for a
saved family member whose city Faizy serves, that step is skipped and the request
has three steps. The details step shows where the helper will go (member, city,
pin saved or not) with Change, or Add pin when no pin is saved; that opens the old
step. A request for the customer themself still asks where. Also fixed: picking a
member with no saved pin no longer keeps the previous member's pin. App only, 1.6.1.

## 56. App tour walks through the real app, Urdu first (4 Dec 2026)

Umer: the tour "should demonstrate app actual features like zooming respective
feature, taking along the complete app, by default should be Urdu". The five
slides of §51 are replaced by nine stops over the live app. Each stop opens the
real screen (Home, Places, Care schedules, Requests, Family, Profile), dims it and
puts a pulsing ring round the feature being described: Talk to Faizy, New request
and the Requests, Family and Profile tabs. Screens are registered by name in
`src/tourTargets.ts` and measured on the glass; if a part cannot be found the
screen is shown without a ring. The voice starts in Urdu whatever the app
language (English is one tap away); the words on screen follow the voice. Back,
Next, Skip, mute and a step count are on the card. Nine new clips per language
were recorded once with the assistant's voice (ElevenLabs, 1,863 credits) and
ship inside the app, so playing the tour never calls ElevenLabs.

## 57. Search box on the map pin (4 Dec 2026)

Umer: "It's difficult to mark pin on this, should have text bar to write place
and it fetch just like Google maps." Every map pin (new request, add family
member, saved place) now has a search box above the map (`src/PinPicker.tsx`):
type a place, area or road, pick a result, the pin jumps there and can still be
dragged to the exact door. The app asks the Faizy server
(`POST /api/care/geo/search`, 120 an hour per login), which asks Photon, the free
OpenStreetMap search; the phone never talks to a third party and the provider can
be swapped later without an app release. POST keeps typed addresses out of web
server logs. Known limit: OpenStreetMap knows Karachi's areas, roads and
landmarks well, but not house numbers the way Google does; Google Places would
need a paid key and Umer's approval. faizy_website 19.0.1.41.0. App 1.6.1.

## 58. The app tour plays once per person (4 Dec 2026)

Umer: "this should be one time only when user sign on for first time only". The
tour was remembered per phone (`AsyncStorage`), so a reinstall or a second phone
played it again. It is now remembered per person on the server:
`res.partner.faizy_tour_seen`, returned by `/api/care/home` as `tour_seen` and set
by `POST /api/care/tour/seen` when the tour ends or is skipped. Each family login
sees it once. An older server that does not send the flag falls back to the
phone's own memory. "Play the app tour" on Home still replays it on request.
faizy_core 19.0.1.39.0.

## 59. Choosing and paying for a plan in the app; delivery jobs use two credits (4 Dec 2026)

Umer approved this flow in chat on 4 Dec 2026 ("Okay" to "Shall I build it this
way?"). There is no payment gateway and none is added.

- **Two credits for delivery.** `faizy.service.needs_delivery`; a service that
  needs a rider uses two Care Credits at Confirm Booking, the rest use one
  (`credits_used`). Set once, by migration and on install, for: med, groc, eid,
  gift, food_famous, food_sweets, food_bakery, food_nimco, shopping, flowers,
  pickup, product_request. That list is Claude's reading of "needs delivery";
  operations change it per service. A customer with fewer free credits than the
  job needs, and no plan, is refused at Confirm Booking as before.
- **Where customers pay.** Settings → Faizy → "Where customers pay": Easypaisa
  number and name, bank, title and IBAN, on the company. Empty means that method is
  not offered. Umer enters these himself.
- **The flow.** Profile → Plans → "Choose this plan" creates a `faizy.payment`
  (reference FPY-…) for the plan's published rupee price; nothing starts. The app
  shows where to pay and the reference; the customer pays from their own app and
  sends the transaction ID ("I have paid"). It appears under Customers → Payments
  to Verify. Operations check the statement and press Confirm (plan starts, email
  sent) or Reject with a reason (shown in the app, email sent).
- **Prepaid months.** A plan bought this way is one paid month, marked to end at
  the period end, so the nightly billing run never invoices it or grants another
  month without a payment. Renewing before the month ends starts the new month when
  the old one ends and carries unused credits over; renewing after it has ended
  starts fresh.
- **Guards.** Offered only when `faizy.show_plan_prices` is "on" (Umer's switch) and
  at least one payment method is set; only the account owner can choose; one open
  payment per customer; a payment being checked blocks choosing again; only Faizy /
  Operations can confirm or reject.
- **Not in this step.** No screenshot upload (the app has no image picker yet; the
  transaction ID is the proof and staff can attach a screenshot in the ERP); no
  accounting entry is created on Confirm (tax treatment is with the accountant);
  per-job payment for customers without a plan; card payment from abroad.

faizy_core 19.0.1.40.0, faizy_website 19.0.1.42.0, app 1.7.0.
## 60. Public "Karachi Favourites" pages on the website (4 Dec 2026)

Umer asked whether Faizy should add places and reviews "like Yelp". Decided with
him: not a general review site (no content to start with, other sites' reviews
cannot be republished, open reviews need moderation, and it is not what Faizy
earns from). What fits is the directory Faizy already keeps, made public.

- `/places` lists every published place in a served city, grouped by service,
  with a search box and occasion filters. `/places/<id>/<slug>` is one place:
  name, area, what it is known for, opening hours when the shop confirmed them,
  occasions, a Google Maps search link, "Order through Faizy on WhatsApp" with the
  place name pre-filled, and other places of the same kind. The id-only address
  redirects to the full one. All place pages are in the sitemap; "Karachi
  Favourites" is added to the header menu.
- Never shown: the shop's phone number and contact name (staff only), prices,
  ratings or reviews. Every page says the shop is not a Faizy partner.
- Reviews are step two and are not built: they will come only from customers
  whose order from that place was completed through Faizy, approved by the team.
  No review, rating or order count is invented in the meantime.

Same data as the app's directory (`faizy.place`); no new model. faizy_website
19.0.1.41.1.

## 61. Thousands of Karachi places from OpenStreetMap; pages by type and area (4 Dec 2026)

Umer asked how the places pages can earn search rankings, then said "I want maximum
data" and chose "thousands of places, free" over richer detail on the 46 or paid
Google data.

**Source.** OpenStreetMap, through the public Overpass service: free, no key, and
its licence (ODbL) allows republishing with credit. Google Places was not used: it
is paid and its terms restrict storing and republishing. Other sites' listings and
reviews are not copied.

**What comes in.** Named shops and food places inside the city box (setting
`faizy.osm_box_karachi`, default 24.74,66.90,25.12,67.42): restaurants, cafes, fast
food, sweets, bakeries, dry fruit, flowers, pharmacies, grocery, and common shop
types. Per place: name, type, cuisine, street address, opening hours, website,
map position, and the phone number (staff only, never on the website). The area is
the map's own suburb tag, or else the nearest named suburb within 3 km; beyond that
it is left empty, not guessed.

**Rules of the import** (`faizy.place._osm_import`):
- Run by hand, by a manager (button on Places to Order From) or from the shell.
  No schedule. A failed download changes nothing.
- New places are added; places imported before are refreshed.
- A place the team added or took over (`source` = Added by Faizy), hid or archived
  is never changed. Nothing is deleted.
- A place whose name and area match one already listed is skipped.

**Honesty on the page.** Imported places are not "Faizy picks". Every imported page
says it is listed from OpenStreetMap, has not been checked by Faizy, and that the
team checks the shop before buying. Team places carry a "Faizy pick" mark in mixed
lists. The OpenStreetMap credit is shown wherever imported places appear.

**The app is unchanged.** `/api/care/places` returns only team places.

**Website.**
- `/places` front page: team picks as before, plus "Browse by type" and "Browse by
  area". Search covers everything and is paged.
- `/places/c/<type>` and `/places/a/<area>`, 48 per page, team picks first.
- Each place page carries structured data (business type, address, map position,
  breadcrumb). No phone, no ratings.
- Kept out of search engines (header `X-Robots-Tag: noindex` and left out of the
  sitemap): search result pages, and imported places with neither area nor address.

**Not verified.** The sandbox cannot reach Overpass, so the importer is tested
against sample data only. How many places Karachi really yields, and the quality
of names and areas, will be known only after the first real run.

faizy_core 19.0.1.39.1, faizy_website 19.0.1.41.2.

## 62. Places pages: visual polish (4 Dec 2026)

Umer, after the first import put 10,623 places on the site: "Beautify it the listings etc."

Presentation only; no data, route or wording of the honesty notes changed.
- Each type has an icon and an accent colour (Font Awesome 4, already on the site;
  colours from the existing Faizy palette). No photos: Faizy has no right to shop photos.
- Front page: type tiles with counts in place of plain pills, a search field with an
  icon, the total count, team picks under their own "Faizy picks" heading, area pills
  with counts.
- Place cards: type icon, name, area or street, tags (Faizy pick, type, cuisine,
  "Hours listed"), an arrow. Two-line clamp on long names.
- Lists: numbered pager (first, last, two either side), page position in the count line.
- Place page: icon beside the name, a "Faizy pick" or "Listed from OpenStreetMap" tag,
  icons on the facts, a Google Maps button, numbered ordering steps.
- Phone: type tiles two per row, search button full width. Motion respects
  reduced-motion.

faizy_website 19.0.1.41.3.

## 63. Landing pages for Pakistanis living abroad (4 Dec 2026)

Umer on search rankings: "We want to target expats", and chose all four country
groups to start: Gulf, UK, USA and Canada, Australia and Europe.

- `/from` (hub) and `/from/<country>` for: UAE, Saudi Arabia, Qatar, Kuwait, Oman,
  Bahrain, UK, USA, Canada, Australia, Germany. All in the sitemap; linked from the
  footer and from `/places`.
- Each country page: how it works, the live service catalogue (categories and
  services read from the ERP, not typed in), the Karachi place types with counts,
  five questions and answers, links to the other countries.
- **The one thing that differs by country is the clock, and it is computed.** The
  time difference with Karachi and the team's messaging hours (10 am to 9 pm
  Karachi time) are converted to the country's reference city on each request, so
  they stay right across daylight-saving changes. The reference city is named.
- The questions are also published as structured data (FAQPage, BreadcrumbList),
  from the same list the page shows.
- WhatsApp opens with "I live in <country> and want help for my family in Karachi."
- Nothing is promised that is not offered: no prices, no currencies, no card
  payment, no delivery times, no reviews, no customer numbers. The app is not
  mentioned because it is not yet in the store.

Not done here: Urdu versions; pages per need and country ("send mithai to Karachi
from Dubai"), which should wait until these pages show which searches bring people.

faizy_website 19.0.1.41.4.

## 64. Faizy assistant on the website, for every visitor, with a tight limit (4 Dec 2026)

Umer: "I need to add Faizy assistant to website also", and chose "every visitor,
tight limit" over signed-in customers only or no cap.

- A separate ElevenLabs agent, "Faizy Website Assistant"
  (`agent_6901m90rvs87fj1t5x4gy71dsz4p`), copied from the app assistant and rewritten
  for a visitor who is not signed in. Same voice and model. It has no tools: it
  explains Faizy, says whether a need is covered by the service list, and points to
  WhatsApp, Get started and the site's pages. It cannot take a request or any
  personal detail, and never states a price.
- The service list it is told comes from the ERP at the start of each conversation.
- **Cost controls, three locks.** (1) The page spends nothing until "Ask Faizy" is
  pressed. (2) The server allows 3 conversations per visitor address and 20 from all
  visitors per day (settings `faizy.web_assistant_per_visitor`,
  `faizy.web_assistant_all_visitors`), and only then asks ElevenLabs for one signed
  conversation address. (3) The agent itself refuses unsigned conversations, allows
  20 a day and 2 at once, and ends a conversation at 3 minutes.
- The key and agent id never reach the page. The button appears only when the
  setting `faizy.elevenlabs_web_agent_id` is filled; empty means off.
- When the limit is reached or the provider fails, the visitor is told plainly and
  offered WhatsApp.
- The widget shows a notice: AI assistant, conversation processed by the voice
  provider and may be recorded, do not share passwords, card or ID numbers.

**Not verified.** No real conversation has been held through the website: the build
sandbox cannot reach ElevenLabs and the server key lives only on production. The
ElevenLabs documentation lists a `signed-url` attribute for the widget but also says
widgets need a public agent, so the signed start must be proven in a real browser
before this is announced. If it does not work, the fallback is a public agent locked
to myfaizy.com with the same daily limit on the agent.

**Open.** The privacy policy does not yet mention the website assistant.

Lesson recorded: a style compile error does not fail any test. The first version of
the button's style broke the whole site's stylesheet on the rehearsal copy (the old
Sass compiler cannot evaluate `max()` with `env()`); it was caught only by opening
the page. Style changes must be opened in a browser before release.

faizy_website 19.0.1.41.5.

## 65. Ask Faizy: ready answers first, typed AI chat second, voice only on request (4 Dec 2026)

Umer tested the website assistant by voice and asked for a livelier voice, fuller
answers and an emotional opening question; all three were changed on the ElevenLabs
agent the same evening. He then asked whether Faizy could build its own LLM so the
assistant "doesn't always use tokens".

Measured on his 3-minute test: 1,623 credits, of which the language model was roughly
10 to 15 percent. The voice (listening and speaking) is the cost, so a home-made
model would save little. With about 46,000 credits left until 12 Dec, that is about
28 such conversations, shared with the app assistant and video work. Agreed with him:
ready answers plus text first.

- **Ready answers, no AI.** Ask Faizy now opens Faizy's own chat panel. It greets,
  asks who in Karachi the visitor most wants to look after (mother, father, whole
  family), and answers common questions from a list built by the server from live
  ERP data: what Faizy is, how it works, the full service list, cost, how to start,
  cities, proof, shops, living abroad, talking to a person, and one answer per
  active service. Typed questions are matched in the browser against English, Roman
  Urdu and Urdu words. English and Urdu, switchable; typing in Urdu switches by
  itself. Costs nothing per use.
- **Typed AI chat** ("Chat with AI"): a second ElevenLabs agent,
  "Faizy Website Assistant (text chat)" (`agent_8401m90tg9f7f44v7a0cxmse7wpp`), text
  only, so no microphone prompt and no voice cost. Setting
  `faizy.elevenlabs_web_text_agent_id`. Limits: 6 per visitor and 40 for all
  visitors a day; 40 a day on the agent.
- **Voice** ("Talk by voice"): the existing agent, now 3 per visitor and 10 for all
  visitors a day; 10 a day on the agent.
- The button no longer depends on an agent being configured (ready answers always
  work). Setting `faizy.ask_faizy_hidden` hides it. Each AI button appears only when
  its agent is configured.
- Unmatched questions are not sent anywhere and not stored.

Not done: a self-hosted open-source model. Possible later for typed chat, but slow on
a server without a graphics card and weaker in Urdu; to be tested before any promise.

Not verified: a typed AI conversation through the new text agent (needs production).
The Urdu wording has not been reviewed by a native speaker.

faizy_website 19.0.1.41.6.

## 66. Ask Faizy: the AI chat follows the panel language (4 Dec 2026)

Found on the live site after deploy 20: with the panel in English, "Chat with AI"
greeted in Urdu and showed Urdu buttons, and the accept notice had English text with
Urdu buttons. Cause: both ElevenLabs agents default to Urdu and the widget was not
told which language the visitor was using.

- The widget now gets `override-language` from the panel language (en or ur). Both
  agents already allowed a language override.
- On both agents (settings, not code): the English greeting matches the Urdu one, the
  default accept notice is in Urdu, and an English set of notice and button wording is
  used when the conversation is in English.

Not verified until deployed: the override on the live widget. The Urdu notice wording
has not been reviewed by a native speaker.

faizy_website 19.0.1.41.7.

## 67. Privacy policy: the website assistant and bank-transfer payments (5 Dec 2026)

The website assistant went live on 4 Dec without a mention in the privacy policy.
Added a section "Ask Faizy on this website", stating only what the code does:

- Quick answers are matched in the browser; nothing typed there is sent or stored.
- Chat with AI and Talk by voice are answered by an AI assistant through ElevenLabs,
  which may store the conversation; we may review it to improve the service.
- No sign-in: the assistant is not told who the visitor is and sees no account data.
- The daily limit counts AI conversation starts per internet address; the count is
  removed after a day (faizy.api.throttle autovacuum).

Payments section: one paragraph for plan payment by Easypaisa or bank transfer (we
store the reference, amount and the transaction ID the customer sends).

Not stated, because not known: how long ElevenLabs keeps conversations. Not a legal
review; the wording should be checked by a lawyer before paid traffic is sent.

faizy_website 19.0.1.42.1.

## 68. Imported places get their neighbourhood (5 Dec 2026)

Only about 1,000 of 10,623 imported places had an area, so the pages by area were
thin. Cause, measured on production with a read-only query: the import asked
OpenStreetMap for the neighbourhood centres with `out tags`, which returns no
coordinates, so no place could be matched to its nearest one. Only places that
carried an area tag themselves got one.

- The centres are now asked for with coordinates (`out body`).
- Reach is 1.5 km, down from 3 km. Karachi has 992 mapped suburbs, neighbourhoods
  and quarters; at 1.5 km, 10,129 of 10,623 places get a name (498 areas, 344 with
  three or more places). The name is the nearest mapped neighbourhood, an
  approximation, not a surveyed boundary.
- On a refresh, two branches of one shop that would land in the same neighbourhood
  no longer collide: the second keeps the area it had.

Takes effect when a manager runs the import again. Team places are untouched.

faizy_core 19.0.1.40.1.

## 69. App 1.7.1: no map on a new request; the speaking assistant stopped mid-sentence (5 Dec 2026)

Umer's report from the phone (1.7.0): the assistant "breaks in between", and the map
should appear only where a family member and their address are added.

**Assistant.** The conversation log showed the cause: ElevenLabs ended the call with
"Religion and Politics guardrail was triggered" when the assistant began the ordinary
courtesy "Allah Ammi ko shifa de" after the customer said his mother was unwell. On
all three agents (app, website voice, website text) that built-in filter is now off.
Religion and politics as topics are still refused by the custom scope guardrail,
which answers and carries on instead of ending the call; everyday courtesies, short
prayers and sympathy are named there as allowed. Settings change, no app update
needed. The app also clears the old transcript lines when a new conversation starts
(the greeting was showing twice).

**Map.** New Request no longer shows a map. It uses the family member's saved pin,
or the phone's location through "Use my current location". The map stays on Add
family member. It also stays on Saved places (a grave or property can only be marked
on a map); to be confirmed with Umer.

Not tested on a phone.

## 70. Ask Faizy answers are short lines and lists (5 Dec 2026)

Umer on the live panel: "too much complicated to read". The answer to "What can Faizy
do?" was one paragraph naming all 37 services.

- The services answer is now one line ("Faizy helps in 8 areas. Pick one.") with one
  chip per area; a tap shows that area's services as a short list.
- "How does it work?", "How do I start?" and each service answer are a short line
  plus two or three numbered points.
- A test fails if any ready answer's opening line grows past 330 characters.
- The panel scrolls so a short answer is shown whole and the invitation to pick an
  area stays in view.

Area names come from the ERP and are in English in the Urdu panel too.

Also that day, by setting and at Umer's choice: per-visitor limits raised to 15 AI
chats and 6 voice calls in 24 hours (were 6 and 3). The caps for all visitors
together (40 and 10) are unchanged.

faizy_website 19.0.1.42.2.

## 71. Website voice assistant: echo, gender, Hindi script, long turns (6 Dec 2026)

Umer's phone tests of "Talk by voice", with screenshots and a screen recording.

- **It heard itself.** The phone speaker fed the assistant's voice back into the
  microphone; the log showed 28 messages in 78 seconds, half of them its own words
  counted as the visitor's. Settings: it no longer listens while it speaks
  (interruptions off), waits longer for the end of a turn, background voice
  filtering on. Cost: the visitor cannot cut in.
- **"Sometimes male, sometimes female."** One male voice throughout, but nothing
  told the assistant its gender, so its Urdu switched between masculine and
  feminine forms. All three assistants now speak as a man; website voice stability
  raised from 0.32 to 0.5.
- **"No Hindi."** With the panel in English the voice session ran in English mode
  and wrote the visitor's Urdu speech in Hindi script. Code: voice always starts in
  Urdu mode, which also understands English; typed chat still follows the panel.
  The voice prompt also names Hindi-only words to avoid.
- **"You speak too much."** Because the visitor cannot interrupt, the voice prompt
  now asks for two or three short sentences per turn; replies capped at 220 tokens.
  This reverses the earlier "maximum information" instruction for voice only.

Not confirmed by ear: Claude cannot hear audio. faizy_website 19.0.1.42.3.

## 72. Sign-up code: an address Faizy already knows no longer gets silence (7 Dec 2026)

Umer: "Users not receiving OTP while registering with app."

Measured on production, read-only:
- The mail server signs in fine (SMTP test ok); no sign-up code email is among the
  failed mails.
- The one sign-up code request of the day returned 200, yet no code was on file a
  few minutes later and no customer was created. That is what the route did by
  design for an address already on record: answer "ok" and send nothing.
- Production holds 4 logins (3 staff, 1 customer) and 15 contacts with an email
  and no login. Anyone testing with one of those addresses waited for a code that
  was never sent. A customer the team had saved could not register at all.

Change:
- An address that already has a login, or that the team must sort out (two
  contacts, a company, a vendor, a Faizy, a family login), gets a short email:
  already with Faizy, sign in or use Forgot password, or message the team. The app
  is still told the same "ok", and the mail goes only to the address itself, so the
  route still does not reveal who is a customer.
- A single customer contact the team saved, with no login, now gets the code. Signing
  up with it puts the login on that same record: no duplicate, their name kept,
  only an empty phone or country filled in.

Also seen, not changed: 42 staff notification mails failed because they were sent
as mashood@myfaizy.com, OdooBot or a personal address; the Titan mailbox only
accepts hello@myfaizy.com as sender.

faizy_website 19.0.1.42.4. Not confirmed with a real inbox.


## 73. A new order could not be saved from the office form (7 Dec 2026)

Umer sent a screenshot: creating order FZO-100059 (Grocery) as Administrator gave
"Access Error: Evidence review fields cannot be set directly."

Cause: faizy_pilot refuses any create that carries an evidence review field. The
office form shows those fields, and on first save the form sends every field it
shows, including the untouched starting values (state "none", no reviewer). So
every new order typed into the form was refused. Orders from the app and the
website were not affected because they never send those fields.

Change:
- On create, an evidence review field holding its empty starting value is dropped.
  Any real value (submitted, approved, rejected, a reviewer, an exception name) is
  still refused, as before. Writes are unchanged.
- The state badge on the form is marked read-only, so the form no longer sends it.

The evidence gate is not loosened: "none" is the lowest state and still blocks
completion.

faizy_pilot 19.0.1.1.1.


## 74. Special occasions in the app, with reminders on the phone (7 Dec 2026)

Umer: "In mobile app we need to add special occasions for members and their
family to remember and we notify them for it", then "wife birthday, anniversary
etc so that we can remind and person can ask us to arrange gift".

Found first: the server already held "dates to remember" (`faizy.customer.date`,
decision §50) with add and delete routes, but the app had no screen for them and
nothing ever reminded anyone.

Built:
- A date can belong to a saved family member (`family_member_id`, optional).
- Dates are shared by the family: every login of the family sees them. The person
  who added one, or the account owner, can remove it. Limit 20 per family.
- `GET /api/care/dates` lists them; each row says what Faizy can arrange for it
  (Gifts to Relatives for a birthday, anniversary or other; Grave Visit for a
  day of remembrance), only when that service is on.
- App: a "Special occasions" screen (from Home and from Family), a "Coming up"
  card on Home for anything within 7 days, and "Ask Faizy to arrange a gift",
  which opens a new request with the service, the family member and a note
  filled in. Nothing is sent until the customer sends the request.
- Reminders are set on the phone itself (expo-notifications, local, yearly):
  3 days before and on the day, 10:00 by the phone's clock. No push service,
  no server, no cost, works offline. The customer switches them on; the phone
  asks for notification permission then. Tapping a reminder opens the occasions.
  Signing out clears them.

Chosen on purpose:
- Phone reminders, not email or WhatsApp: no new outgoing customer message
  needed approval, and WhatsApp sending is still off.
- A reminder for a day of remembrance carries no gift line.
- 29 February is reminded on 28 February, which exists every year.

Limits to know:
- A phone only learns of an occasion added on another phone when the app is next
  opened on it.
- The reminder uses the language the app was in when it was last opened.
- The notification icon is the app icon; no separate small icon was made.

faizy_core 19.0.1.41.0, faizy_website 19.0.1.43.0, app 1.8.0 (versionCode 13).
Not tested on a real phone: the reminder itself can only be seen on a device.


## 75. App 2.0: one brand, five tabs, and photos and voice notes on a request (8 Dec 2026)

Umer: "revisit the app design and navigation, make it super easy and
understandable", "I want to make it as a brand" (answered: the app should feel
like Faizy), "when customer requests, he can add image, voice etc", and "I just
want user onboarding process very smooth and convenient". Mock screens were
shown and approved first.

App (version 2.0.0, versionCode 14):
- Five tabs: Home, Requests, Family, Shops, Account. Nothing was removed; things
  moved to where people look for them. Requests holds jobs and repeating
  schedules; Family holds people, occasions and saved places; Account holds the
  plan, payments, profile, language, app lock, tour and WhatsApp help.
- Home leads with the brand: the real logo and tagline, the approved Faizy agent
  photo, "Faizy Hai Na!", and Talk to Faizy as the one orange action. Six
  service tiles follow, then one card for the next thing that matters (a job
  under way, else an occasion within a week). Orange is spent once per screen.
- A new customer sees three steps instead of tiles: add a family member, choose
  a plan, send the first request. It becomes the normal Home once the first two
  are done or a request exists.
- Sign-up is two steps: details, then a screen with only the code. The code
  field takes six digits; "send again" and "change my details" are separate.
- A request can carry up to 5 photos, 1 voice note (2 minutes) and 1 PDF. They
  are chosen on the last step and uploaded after the request is created, so a
  failed upload never loses the request. More can be added from the request
  while it is open.

Server:
- Attachments are ordinary attachments on the order, marked "faizy-request:<kind>".
  The office form shows them under "From the customer".
- Upload reads the type from the file itself, never from its name; limits are
  enforced; the upload route requires a header that another website cannot send
  with the customer's cookie; files are served back only to the family and
  with nosniff; a PDF is always downloaded.
- A customer can remove an attachment only while the request is still pending.

Kept on purpose:
- The request steps (service, who, where if needed, details). The mock showed
  one screen; the existing steps carry pin and shop logic that is already
  proven, so attachments were added to the details step instead of rewriting it.
- Photos come from the phone's gallery. The camera permission stays blocked, as
  the Play listing declares; the customer takes the photo with their camera app
  first.

Not done here: playing a saved voice note back inside the request (the helper
and office hear it; the customer hears it before sending).

faizy_core 19.0.1.42.0, faizy_website 19.0.1.44.0.

Added the same night, on Umer's phone test of 2.0 (still decision 75):
- "We should have request cancel option also before Faizy is assigned": the
  customer can cancel their own request while it is pending and nobody has
  been given the job. After that the app sends them to WhatsApp. A Care Credit
  already used is not moved by code; Operations gets a to-do to return it, and
  the app tells the customer so. A cancelled schedule stops repeating.
- "Where can I see care coins": Home now shows the Care Credits left in one
  line under the header; tapping it opens Account.
- "I don't understand the use of this everything bar": the two filter rows on
  Karachi Favourites are labelled ("What are you looking for?", "For an
  occasion"), kinds come first, and the chips read "All kinds" and "Any".

App 2.0.1 (8 Dec 2026, still decision 75): Umer on the Account screen: "too
much glittered, and doesn't follow standards". Account is now a short settings
list: who you are, then three groups (Plan, You, App). The plan and its
payments, your details, and other numbers each open on their own page with a
back arrow. The wallet card shows only when there is something in it. Nothing
was removed. App only; no server change.

## 76. Deliveries are scheduled, not instant (12 Dec 2026) — RELEASE READY, NOT YET DEPLOYED

Founder requirement (12 Dec): groceries, food and anything picked up or
delivered must be booked for a day, not sent instantly, so one route can be
planned for the day. Built on branch `claude/faizy-scheduled-delivery` under a
per-item lift of the D-11 freeze. Not merged, not deployed, no app release.
It waits for ChatGPT's independent review and the founder's word.

Founder decisions, as given:
1. Earliest delivery is the next day.
2. The customer picks a day and a time window.
3. It applies to every service with `needs_delivery` (pick-up or delivery).
4. An urgent delivery option exists, with a delivery charge.
5. Two windows: 10am to 3pm and 3pm to 9pm, Karachi time.
6. Cut-off is 6pm Karachi: orders placed after it go to the day after next.
7. The urgent charge is a rupee amount.
8. Urgent is a request. It counts only when the team accepts it.
9. The customer may change the day or window until the cut-off the day before.

What was built:
- `faizy_core/models/faizy_delivery.py`: `delivery_window`, `urgent_delivery`
  (requested / accepted / declined), `urgent_delivery_charge` on `faizy.order`;
  the slot rules; office buttons to accept or decline an urgent request.
  `scheduled_date` holds the window's start. Booking horizon is 30 days.
- Settings, both optional: `faizy.delivery_cutoff_hour` (default 18),
  `faizy.urgent_delivery_charge` (unset = no amount is shown anywhere).
- `faizy_website`: the web form and `POST /api/care/request` refuse a delivery
  without a valid day and window unless urgent is requested; request options
  carry a `delivery` block; new `POST /api/care/orders/<id>/reschedule`.
- App: delivery day and window chips, urgent switch, review and detail lines,
  "Change day or time" on a pending delivery. The assistant says deliveries
  are scheduled.

Verified on a local test copy only (Odoo 19.0, fresh database):
- Faizy suite: 0 failed, 0 errors of 316 tests (5 modules) + 32 (faizy_work,
  faizy_work_project). 17 new tests in `test_app_delivery.py`.
- Three older tests picked "the first active service", which is now a
  delivery service; they now pick a non-delivery service. Their assertions
  are unchanged.
- `validate_modules.py` and all six `check_*.py` tools: OK.
- App: 33 of 33 logic tests, `tsc --noEmit` 0, `expo lint` 0; headless run of
  the web build against a mock server: blocked without a slot, booked with
  one, rescheduled, request bodies as expected.

Open, not done:
- The urgent charge amount, and how it is collected (no payment gateway).
- Repeating deliveries: the schedule does not carry the window to later runs.
- The web form's note says "6pm" in fixed text; it does not follow the setting.
- App versions already installed send no window. After a deploy they could
  place a delivery only as urgent, so the app release must go out first or
  together. Decide the order before any deploy.
- The website voice assistant's prompt (ElevenLabs, production) is untouched.
- Not tested on a phone, and not against a copy of production data.

faizy_core 19.0.1.43.0, faizy_website 19.0.1.45.0 (on the branch only).

Added 12 Dec, afternoon (still decision 76):
- Founder instruction, 15:50 Dubai: "Do all on live", then chose "Everything
  on the list": build the remaining items and put them on production. This
  lifts the D-11 freeze and proceeds without waiting for the independent
  review. Each item is still built and tested on a test copy before it is
  deployed; that is how it is put live, not whether.
- Older apps: an app installed before this rule sends no window. Its delivery
  is accepted for the earliest day, with a note on the order for the office to
  agree the time. The new app sends `delivery_aware` and is held to the strict
  rule. This removes the "app must be released first" constraint.
- A repeating delivery keeps its window on later runs.
- The web form note follows `faizy.delivery_cutoff_hour`.
- Verified locally: 353 tests, 0 failed, 0 errors (fresh database, 7 modules);
  upgrade rehearsal from the live version (4586e48) to the release commit:
  exit 0, 304 tests, 0 failed, 0 errors; all check tools OK; app 33 of 33,
  tsc 0, lint 0.
- Release commit `d8bddfa` pushed to `faizy/release-app-2026-11-29`.
  NOT deployed: the server could not be reached from this session (the
  founder was on his phone). Production is still running 4586e48.

## 77. Vendor portal at /vendor (21 Dec 2026) — BUILT AND TESTED, NOT DEPLOYED

Founder decisions it implements (11 and 12 Dec): vendors sign in to a portal;
they see delivery details only, never the customer's name or phone; the office
approves every price; a new vendor is approved before getting a sign-in;
vendors are paid weekly by the office; an installable portal, not a store app.
Built under the founder's 12 Dec instruction to build the remaining items.

Design:
- New model `faizy.vendor.job`: one piece of an order offered to one vendor.
  The portal shows this and nothing else. The office writes the brief; only
  the brief, area, day and window are shown. The street address is shown only
  when the office ticks the box on that job.
- Portal users have no access right on the model. Every page goes through
  the controller, which finds a job only inside the signed-in vendor's own
  sent jobs and renders plain values (`_vendor_view`), never a record.
- States: not sent, offered, price to approve, approved, evidence to check,
  completed, declined, expired, cancelled. A changed price returns to
  approval. Evidence stays on the job; nothing is written to the order's
  customer-visible fields. `purchase_value` is not set automatically, so the
  receipt gate on the order is untouched.
- Offers close after 24 hours unanswered (hourly job) and the office gets a
  to-do. Decline and "report a problem" do the same.
- Sign-in: Operations only, only for an approved vendor, one per person
  (a contact under the shop). No email is sent by the system: the person
  sets a password with "Forgot password". Suspension is checked on every
  request, so it ends access on the next tap.
- Earnings page: the vendor's own completed jobs with price, commission,
  payable and paid or not (read from the vendor bill when one exists).
- Office: Network > Vendor Jobs, Network > Vendor Settlement (completed jobs
  by vendor and week; a list to pay from, it posts nothing), and "Offer to a
  Vendor" on the order.
- Installable: /vendor/manifest.webmanifest, start page /vendor.

Verified on a local test copy only (Odoo 19.0, fresh database):
- 378 tests, 0 failed, 0 errors (7 modules); 25 new in
  `test_vendor_portal.py`, covering VEN-01 to VEN-13 and VEN-17.
- `validate_modules.py` and the six `check_*.py` tools: OK.
- Pages looked at on a 360px screen through a real sign-in.
- Test history: the first runs failed on test set-up only (a required city,
  contact rights for the test Operations user, and how tracking is flushed
  in a test). One code change came from testing: the sign-in action now also
  allows the system account.

Not done:
- Alerts to the vendor's phone (push or WhatsApp). The vendor has to open
  the portal to see a new offer.
- VEN-08 (customer approval of a price where required): no rule decided.
- VEN-14 (real low-end Android phone) and VEN-15, VEN-16 (posted settlement
  and bank reconciliation): accounting decisions are still open.
- Sign-in is by email and password, because phone sign-up is not built.
- Urdu wording. The pages are in English.

faizy_core 19.0.1.44.0, faizy_website 19.0.1.46.0.

## 78. WhatsApp one-time code at app sign-up (25 Dec 2026) — BUILT AND TESTED, OFF, NOT DEPLOYED

Founder, 25 Dec: "customer app i want to enable whatsapp otp", then "take full
control and do". Design chosen by Claude, as delegated: sign-in stays email
and password; the WhatsApp number is proven with its own code at sign-up, on
top of the emailed code. This closes gap A1 (number not proven) without
touching the email rules that protect family invites and claimed contacts.
Phone-number sign-in (no email) is a separate, larger change and stays open.

Built:
- `res.company._send_whatsapp_otp`: sends through Meta's Cloud API with an
  approved authentication template (code in the body and in the copy-code
  button). Sent at once, never put on the WhatsApp message queue staff read.
  The log shows the last four digits of the number and never the code.
- `POST /api/care/signup/whatsapp-code`: answers `required: false` and sends
  nothing while the switch is off. On: 3 codes per number per hour, 60 to
  everyone per hour (a ceiling on spend), the usual sign-up limits, the same
  answer for a number already on record, 503 `whatsapp_unavailable` when Meta
  is not set up or refuses.
- `POST /api/care/signup`: with the switch on, needs `wa_code` for that exact
  number. Codes are stored only as a hash, work once, expire in 15 minutes
  and die after 5 wrong tries (the existing `faizy.signup.code`).
- App: step 2 of sign-up shows a second field for the WhatsApp code when the
  server asks for one; English, Urdu, Roman Urdu. A server without the route
  is treated as "not required".

Switches (System Parameters), all off or empty by default:
`faizy.app_whatsapp_otp` = on; `faizy.whatsapp_otp_template` = the approved
template's name; `faizy.whatsapp_otp_language` (default `en`). The Meta token
and phone number ID are on the company, as before.

Verified on a local test copy, with Meta's server replaced by a stand-in:
388 tests, 0 failed, 0 errors (10 new); all check tools OK; app 33 of 33,
tsc 0, lint 0.

Not verified, and cannot be from here: a real send through Meta. The message
format follows Meta's authentication-template shape but has not met Meta's
server. The app screen was type-checked, not looked at on a phone.

Needs the founder, in Meta: the Faizy number on the WhatsApp Business
Platform (today it is on the WhatsApp Business app), an approved
authentication template, a payment method, and a permanent access token
entered in Odoo by him. Each code is a paid message.

A code request is the customer's own action, so it is sent at any hour; the
10:00 to 21:00 Karachi rule is for messages Faizy starts.

faizy_core 19.0.1.45.0, faizy_website 19.0.1.47.0 (branch only).

Added 26 Dec (still decision 78):
- Founder chose a new, separate number used only for codes; the main Faizy
  number stays on the WhatsApp Business app untouched.
- Settings > Faizy > WhatsApp now has: "Register number" (one call to Meta's
  register endpoint with a six-digit PIN typed there; administrators only;
  the PIN is cleared after the call and never saved), the authentication
  template name, and the sign-up code switch.
- 393 tests, 0 failed, 0 errors (5 new); all check tools OK. Meta is a
  stand-in in tests; no real call has been made.

## 79. Vendor portal in Urdu and Roman Urdu, and email alerts to vendors (26 Dec 2026) — BUILT AND TESTED, NOT DEPLOYED

Chosen by the founder on 26 Dec as the next feature ("Vendor portal: Urdu aur
alerts"), while the vendor drive (Partner Ki Baat) is running.

- Languages: English, Urdu (right to left) and Roman Urdu, switched from a
  line at the top of every page and remembered for the sign-in. The wording
  lives in `controllers/vendor_words.py`, three tables with the same 74 keys
  (a test holds them equal). What the office typed (the brief, reasons) is
  shown as typed. Refusals worded by the model stay English; in the other two
  languages the vendor sees a general "could not be done" line.
- Alerts: an email to every person who signs in for the vendor when the
  office sends an offer, approves a price, asks for another price, sends
  evidence back or cancels a sent job. English and Urdu in one email. It
  carries the job number and a link, and nothing about the job or customer.
  A job cancelled before it was sent tells nobody.
- Verified locally: 399 tests, 0 failed, 0 errors (6 new); all check tools
  OK; the Urdu and Roman Urdu pages looked at on a 360px screen.
- Not done: alerts on WhatsApp or as phone push; Urdu for the model's own
  refusals; the Urdu and Roman Urdu wording is a draft for Mashood.
- Emails depend on the mail set-up fixed on 12 Dec. A vendor with no email
  on their sign-in gets no alert.

faizy_core 19.0.1.46.0, faizy_website 19.0.1.48.0 (branch
`claude/faizy-app-launch`; the release branch still holds the 21 Dec portal).

## 80. Deploy 30 (26 Dec 2026, 01:32 Dubai): decisions 76 to 79 are live

Approved by the founder ("Do all on live", 12 Dec; "You can chrome sign in
hosting", 26 Dec). Run in the Hostinger web console on srv1446185. What is
below was observed, not assumed.

- Before: server at 4586e48; faizy_core 19.0.1.42.0, faizy_website
  19.0.1.44.0; service active; working tree clean; `faizy.app_signup` off.
- Backup: /root/faizy_predeploy30_2026-12-25_2132.dump (pg_dump -Fc,
  10,823,443 bytes, 10,858 entries, exit 0).
- Deviation: the first run stopped the service and then `git pull` failed
  ("no tracking information for the current branch"). The chain stopped
  there, as it is built to, so no upgrade ran on unknown code; the fetch had
  already brought the release. Second run used `git merge --ff-only
  origin/faizy/release-app-2026-11-29`. The site was down for roughly one
  to two minutes in total, around 02:32 Karachi time.
- Upgrade: `-u faizy_core,faizy_website --stop-after-init`, exit 0,
  0 ERROR/CRITICAL lines, 0 WARNING lines in the upgrade log. Service started.
- After: server at b7708c5; faizy_core 19.0.1.46.0, faizy_website
  19.0.1.48.0 (others unchanged); service active; 0 errors in the service
  journal for the first minutes.
- Pages: / 200, /pricing 200, /privacy 200, /web/login 200, /care 303 and
  /vendor 303 (to sign-in), /vendor/manifest.webmanifest 200. Checked from
  the server and from outside. The main stylesheet loads with no compile
  error.
- Live data: 0 vendor jobs; 2 open orders without a delivery window (placed
  before the rule; nothing was changed on them).
- Switches: app sign-up still off. WhatsApp code off; its route answers 403
  `signup_closed`. No WhatsApp message and no email was sent by the deploy.
- Rollback if needed: stop faizy-odoo, pg_restore the dump above, `git
  checkout 4586e48` in /opt/faizy/src, start.

Not verified on live: a real delivery booking, a vendor sign-in and job, or
any office screen opened by a person. The server's branch has no upstream
set; use fetch + merge --ff-only next time, or set the upstream.

Seen on the way: the Hostinger panel shows this server expiring on
2027-01-02, and Ubuntu reports "System restart required" with 50 updates
waiting.

## 81. Home page: service tiles two across on a phone; "Nothing new to learn" (26 Dec 2026) — BUILT, NOT DEPLOYED

From a check of the live site on 26 Dec: every page answered, no script or
style errors, but the home page was over 7,400px tall at 390px wide, with the
eight service tiles stacked one per row.

- The tiles are two across below 576px, with smaller padding, icon and type.
  Desktop is unchanged (three across).
- A tile with no tagline (today "Other") no longer leaves an empty line.
- "Three steps. No app to learn." becomes "Three steps. Nothing new to
  learn.", because an app is being prepared. The app is not on Google Play,
  so the page does not mention it yet.
- Verified locally: the page rendered at 360, 390 and 1366px with no
  sideways scroll; upgrade on a copy at the live version, exit 0; 233 website
  tests, 0 failed; all check tools OK.
- faizy_website 19.0.1.48.1 (branch `claude/faizy-home-mobile`).

## 82. Deploy 31 (26 Dec 2026, 21:29 Dubai): decision 81 is live

Approved by the founder in chat ("ok", then "next", after the offer to run it).
Run in the Hostinger web console. Observed:
- Backup: /root/faizy_predeploy31_2026-12-26_1728.dump (10,884,747 bytes,
  10,927 entries, exit 0). Service active and tree clean before.
- Order changed after deploy 30: fetch and fast-forward first, then stop,
  upgrade, start. Here the service was started whatever the upgrade's exit,
  so a failed upgrade could not leave the site down; the exit was read
  straight after. Upgrade `-u faizy_website`: exit 0, 0 ERROR/CRITICAL,
  0 WARNING.
- After: server at 65e733f; faizy_website 19.0.1.48.1, faizy_core
  19.0.1.46.0; service active; / /pricing /places /web/login 200,
  /vendor 303.
- Seen from outside at 390px: two tile columns, page height 6,722px (was
  7,444px), no sideways scroll, no console errors, new heading present.
  Desktop: three columns.
- Rollback: restore the dump above and `git checkout b7708c5`.

## 83. "Ask Faizy" button is a small pill on a phone; deploy 32 (26 Dec 2026, 21:37 Dubai)

- Measured on the live site at 390px before: the button was 295px wide and
  55px tall and sat over the page content.
- Below 576px it now shows only "Ask Faizy" (44px tall); the second line is
  hidden. Desktop and the open panel are unchanged. Style only.
- Local, on a copy at the live version built from the release tree: upgrade
  exit 0, 0 errors; 233 website tests, 0 failed; measured at 360 and 390px.
  (A run from the development tree logged "faizy_ai not loaded": that tree's
  faizy_ai needs the Project app, which the release copy does not have. It
  is a property of the local copy, not of this change.)
- Deploy 32, approved in chat ("ok"): backup
  /root/faizy_predeploy32_2026-12-26_1736.dump (10,885,419 bytes, 10,927
  entries); fetch and fast-forward, stop, `-u faizy_website`, start; upgrade
  exit 0, 0 ERROR/CRITICAL, 0 WARNING; server at 3de9f20; faizy_website
  19.0.1.48.2; service active; / /pricing /places /web/login 200,
  /vendor 303.
- Seen from outside after: button 115 x 44px at 390px, the panel opens,
  desktop button unchanged (295 x 55px), no console errors.
- Rollback: restore the dump above and `git checkout 65e733f`.

## 84. Vendor portal: alerts on the phone (31 Dec 2026). Built and tested, not deployed

- Why: a vendor was told of an offer by email only, and shopkeepers rarely
  read email. Founder asked what exists for shopkeepers, was offered push
  (free) or WhatsApp (paid, needs Meta setup), and said "next"; push taken
  as the free option. No separate Play Store app: the installable portal
  stays the vendor app.
- What: a vendor who opens the portal sees "Alerts on this phone" on the
  jobs page and can turn alerts on or off. Each office step that already
  emails the vendor (offer, price approved, another price, evidence sent
  back, cancelled) now also pushes to every phone signed up by people at
  that shop. The alert carries the job number and the same one line as the
  email, in Urdu if the phone was set to Urdu, and opens the job when
  tapped. Nothing of the customer and nothing of the brief.
- How: new model `faizy.vendor.push.device` (person, address, keys,
  language; at most five phones a person). Sending reuses Odoo's own web
  push code and its VAPID keys (`mail.tools.web_push`), so no new library
  and no paid service. The push runs after the office's change is saved
  (post-commit): a failed push cannot undo or delay the office's action, a
  phone that is gone is forgotten. Routes `/vendor/sw.js` (worker, scope
  /vendor, keeps nothing offline), `/vendor/push/on`, `/vendor/push/off`
  (signed-in active vendor only, page token required). Wording added in
  English, Urdu and Roman Urdu; Urdu and Roman Urdu are a draft for Mashood.
- Versions: faizy_core 19.0.1.47.0, faizy_website 19.0.1.49.0. New table,
  no change to existing data.
- Checked locally: 42 vendor portal tests (11 new), 0 failed; all Faizy
  tests on a fresh database, 342, 0 failed, 0 ERROR lines; validate_modules
  and the check tools OK. One alert was sent through the real encryption
  path to a stand-in push server and decrypted the way a phone does: content
  matched. Page viewed at 360px in three languages: card shows, worker
  active at scope /vendor, no sideways scroll, no console errors.
- Not checked: turning alerts on in a real browser (the headless browser
  refuses notifications, so only the "blocked" wording was seen) and an
  alert arriving on a real phone. Both need a phone after deploy.
- Limits: iPhone shows alerts only after the page is added to the Home
  Screen (iOS 16.4 or later). Roman Urdu phones get the English line.
- Deploy needs the founder's approval: `-u faizy_core,faizy_website`.

## 86. Web portals on the 8-point grid, and the Ask Faizy pill off the tab bar (31 Dec 2026). Not deployed

- Follows the founder's rule "follow 8 grid system in apps" (decision 85 did
  the customer app; that record lives on the app's branch). The portal
  styles (`.fzp*`) are shared by the customer portal (/care) and the partner
  portal (/vendor), so both move together.
- Rule: 1rem is 16px, so a step is 0.5rem and the half step 0.25rem. A value
  halfway between steps goes up when vertical and down when sideways.
  103 values moved. Fonts, radii, borders, colours and anything inside
  calc() or env() are untouched. Style only; no template or data change.
- Found while comparing screens at 360px: on the customer portal the "Ask
  Faizy" pill covered the "Request" tab of the bottom bar (it did before
  this change too, so it is on the live site). Where the tab bar is on the
  page the pill now sits above it. The pill itself is 48px tall (was 44).
- Version: faizy_website 19.0.1.49.1.
- Checked locally: three partner screens and three customer screens before
  and after at 360 x 740, no sideways scroll, no script errors, styles
  compile; all Faizy tests 342, 0 failed, 0 ERROR lines; validate_modules,
  contrast, view schema, portal access and self-field checks OK.
- Not checked: wider screens side by side (tablet, desktop), the customer
  family page, and a real phone.
- Goes live with decision 84 in one deploy, on the founder's approval.

## 87. Faizy Partner laid out as an app (1 Jan 2027). Built and tested, not deployed

- Founder asked for "proper screens for vendor app", was shown five
  designed screens (canvas "Faizy Partner app screens") and answered "ok".
  Built as designed, on the real portal, with what the portal really does.
- What changed for a vendor:
  - The site header is gone from partner pages. A navy bar carries the
    Faizy logo and the shop's name; three tabs sit at the bottom of every
    screen: Jobs, Earnings, Account. One column, at most 480px wide.
  - Jobs: three filters with counts (New, In hand, Done). A new offer shows
    how long is left to answer and a "Send your price" button; an approved
    job shows "Mark as done".
  - One job: the five steps (Offer, Price, Approved, Done, Checked) with
    the current one marked; a job that was declined, expired or cancelled
    shows no steps. The same forms as before, in the same order of use.
  - Earnings: "Not paid yet" and "Paid" as two tiles, completed jobs as one
    list with what is payable on the right.
  - Account (new, `/vendor/account`): the shop, who is signed in, the
    language choice, phone alerts, how to keep it on the Home Screen, a
    WhatsApp link to the office (+92 334 2726048) and sign out.
  - Phone alerts moved from the jobs screen to Account; the jobs screen
    shows a one-line nudge only on a phone that can take alerts and has none.
- Not in the build though drawn in the design: a separate "Add the receipt"
  box. The portal takes one photo (packed order or the bill) and a note, as
  before; a second upload would be a new field and a new check.
- Fixed on the way: the language in use was never marked, because the
  website layout sets its own `lang` and hid ours. The screens now read
  `vlang`.
- Rules kept: every value on a screen still comes from `_vendor_view()`;
  no customer name, number or address beyond what the job already showed.
  Spacing on the 8-point grid; everything tappable is 48px high.
- New wording in English, Urdu and Roman Urdu (24 keys each); Urdu and
  Roman Urdu are a draft for Mashood.
- Version: faizy_website 19.0.1.50.0. Templates, styles, controller and
  words only; no model or data change.
- Checked locally: 47 vendor portal tests (5 new, 2 updated), all Faizy
  tests 347, 0 failed, 0 ERROR lines; check tools OK. Every screen viewed
  at 360px in English, Urdu and Roman Urdu and once at 1366px: no sideways
  scroll, no script errors, nothing tappable under 44px.
- Not checked: a real phone; the paid state on Earnings (needs a paid
  vendor bill); an installed copy opened from the Home Screen.
- Goes live with decisions 84 and 86, on the founder's approval.
