# FAIZY customer app: ERP side

The customer app (React Native, ADR-013) has no backend of its own. It reads
and writes the FAIZY Odoo ERP through the JSON routes in
`faizy_website/controllers/api.py`. A customer created in the app is a
`res.partner` plus a portal `res.users` in the ERP; a request sent from the
app is a `faizy.order`.

## Routes

| Route | Auth | Purpose |
|---|---|---|
| `POST /web/session/authenticate` | none | Odoo's own login (email + password) |
| `POST /api/care/signup/code` | none | Emails a one-time code to prove the email. Same answer for known and unknown emails |
| `POST /api/care/signup` | none | Create customer + portal login. Off by default |
| `GET /api/care/home` | session | Customer, family, subscription, recent orders |
| `GET /api/care/orders`, `/orders/<id>` | session | Requests and their status / reviewed evidence |
| `GET /api/care/request/options` | session | Services and family members for a new request |
| `POST /api/care/assistant/token` | session | Short-lived ElevenLabs conversation token. Off until configured |
| `POST /api/care/request` | session | Create a request (402 `needs_plan` when a plan is required) |

## Sign-up (`POST /api/care/signup`)

Body: `name`, `phone`, `email`, `password` (8+ characters), `code` (from
`/api/care/signup/code`), optional `country_code`. Responses: 200 `{ok, partner}`, 400 `{errors}`,
403 `signup_closed`, 409 `already_registered`, 429 `too_many_attempts`.

- Shipped off. A Manager sets system parameter `faizy.app_signup` to `on`.
- An email or phone already on file is refused, never attached: the caller
  gets a login, so matching an existing customer by phone would hand their
  family and orders to anyone who knows the number.
- Rate limited: 5 attempts per caller address per hour and 60 from all
  callers per hour, refused attempts included (`faizy.api.throttle`). The
  per-address limit needs Odoo `proxy_mode` on and nginx forwarding
  `X-Forwarded-For`; otherwise every caller shares one address.
- Creates a portal user only. No subscription and no family member; the
  customer adds family afterwards and the plan gate applies as on the web.

## Speaking assistant (`POST /api/care/assistant/token`)

The app never holds the ElevenLabs API key. A signed-in customer asks this
route for a conversation token; the server calls ElevenLabs with the key.

- Off (503 `assistant_off`) until a Manager sets system parameters
  `faizy.elevenlabs_api_key` and `faizy.elevenlabs_agent_id`. Moving to
  another ElevenLabs account (for example the grant account) means recreating
  the agent there from `faizy/apps/customer/assistant/agent.md` and changing
  these two values. No app release is needed.
- 10 conversations per customer per hour, 200 from everyone per day (429).
- The assistant cannot create anything. It fills in the request on the phone;
  the customer's tap sends it through `POST /api/care/request`.

## Location pin

Requests and family members carry an optional map pin (`latitude`, `longitude`,
from `faizy.geo.mixin`). `POST /api/care/request` accepts `latitude` and
`longitude` together (both or neither, inside the valid range, never 0,0) and
`save_location: true` to keep the pin on the chosen family member. With no pin
sent, the request takes the family member's saved pin. `/api/care/home`,
`/request/options` and `/orders/<id>` return the pin or `null`. Staff see
latitude, longitude and an "Open in Google Maps" link on the request and family
member forms.

The app shows an OpenStreetMap map (Leaflet 1.9.4 from unpkg, free tiles with
attribution) in step 3 of a new request: tap or drag to place the pin, or "Use
my current location" (asked only on that tap). Phone: WebView; browser: Leaflet
drawn in the page. OSM's public tiles are for light use; heavy traffic needs a
tile provider (Umer's decision when usage grows).

## Open gaps before the app goes public

- A1 Passwordless login by WhatsApp code (OB-03). Needs the WhatsApp provider.
- A2 Audited 28 Nov 2026: the service catalogue carries no price fields
  (tested). Order amounts and activity counts go only to the logged-in
  customer for their own account, as the web portal already shows them.
  Whether the app shows them is Umer's decision (D3).
- A3 API versioning. A4 cookie vs token for the app session.
- A5 Rate limiting and email proof are in (`faizy.signup.code`: six digits,
  15 minutes, keyed hash stored, five wrong tries burn it). Email proof needs
  outgoing mail. `faizy_prod` already has it: Titan SMTP as
  mashood@myfaizy.com, set up and connection-tested on 23 Nov 2026 (Titan
  rejects any other sender, so codes go out from the company email, which is
  mashood@). Titan Free allows 50 emails an hour and 300 a day per mailbox,
  shared with all other mail the ERP sends. Real delivery of a code has not
  been tested yet.
  `faizy.app_signup_verify = off` turns the proof off for local tests only.
  Still missing: proof of the WhatsApp number, and confirmation of the proxy
  setting on production.
- A6 Push notifications.
- Voice assistant (ElevenLabs): built and wired through `POST /api/care/assistant/token`;
  agent definition in `faizy/apps/customer/assistant/agent.md`. No voice conversation held yet.
