# FAIZY customer app

React Native (Expo) app for FAIZY customers (ADR-013). It has no backend of
its own: every screen reads and writes the FAIZY Odoo ERP through
`/api/care/*` (see `faizy/docs/app/README.md`).

## Status (28 Nov 2026)

Not run on a phone, not built for a store, not pointed at production.

Works against a local ERP (checked in a browser build and by the API smoke
script): create account, sign in, home, new request (pick service, for whom,
city, details, review, send), my requests, request detail with reviewed
evidence only, family list, WhatsApp links, sign out. English, Urdu and Roman
Urdu, remembered between launches. Poppins font. Urdu wording is a draft
pending review.

Speaking assistant: written and type-checked, never run. It needs a phone
build (it does not work in Expo Go or the browser), the ERP route
`POST /api/care/assistant/token` (PR #217) and the two ERP parameters in
`assistant/agent.md`. In the browser build the Talk screen shows a note
instead.

Service names and request statuses are shown in the chosen language from a
table in `src/catalog.ts` (anything not listed falls back to the ERP's text).
Sign-up is two steps: an emailed code, then the account.

Not built: push notifications, adding a family member inside the app (it is
a WhatsApp link, as on the website, because the team adds members), store
builds.

## Phone build (needed for the assistant)

```bash
npx expo prebuild --clean
npx expo run:android   # or run:ios on a Mac
```

The app identifier is `com.myfaizy.app` (app.json). Confirm it before the
first store upload; it cannot be changed afterwards.

## Run

```bash
npm install
EXPO_PUBLIC_API_BASE=http://<erp-host>:8069 EXPO_PUBLIC_ODOO_DB=<db> npm start
```

There is no production default; a build must name its server and database.

## Checks

```bash
npm run typecheck
npm test   # request-filling logic, labels and language completeness
# end-to-end against a local ERP with faizy.app_signup = on, synthetic data only
API_BASE=http://127.0.0.1:8079 ODOO_DB=<local db> npm run smoke
```

`scripts/api-smoke.ts` refuses any server that is not local unless
`ALLOW_REMOTE=staging` is set. Never run it against production.

## Rules the app keeps

- A request is created only when the customer taps Send request.
- No prices, plan numbers or statistics on any screen.
- Evidence is shown only after FAIZY has reviewed it.
- The real FAIZY logo only (`assets/faizy-logo.png`).
