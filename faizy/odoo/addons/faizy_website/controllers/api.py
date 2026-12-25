import logging
import re

import requests

from odoo import SUPERUSER_ID, fields, http
from odoo.exceptions import AccessDenied, AccessError, MissingError, UserError
from odoo.http import request
from odoo.tools.mimetypes import guess_mimetype

from .main import whatsapp_url
from .portal import (
    WA_ADD_MEMBER,
    WA_CHANGE_PLAN,
    WA_NEW_TASK,
    FaizyCustomerPortal,
)

_logger = logging.getLogger(__name__)


# ── Serializers ──────────────────────────────────────────────────────────
#
# One function per model, called from every route that touches that model, so
# the same order never gets described two different ways depending on which
# endpoint returned it. Dates and Monetary values are converted explicitly
# rather than left for json.dumps to choke on.

def _not_json():
    """Refuse a POST whose body is not declared as JSON.

    Every write route here reads JSON from the body whatever the declared type,
    and runs on the session cookie. Without this check another website could
    send a text/plain form carrying a JSON body and act as a signed-in customer
    (a cross-site request: browsers send that without asking). Requiring
    application/json forces a CORS preflight, which this server never grants.
    """
    if request.httprequest.mimetype == "application/json":
        return None
    return request.make_json_response({"ok": False, "error": "json_required"}, status=415)


def normalize_phone(raw, default_dial=None):
    """An international number as +<digits>, or None when it cannot be one.

    Customers are abroad, so their own number must carry its country code
    (+971..., 00971...). Family members are in Pakistan, so a local 03... number
    gets Pakistan's code through `default_dial`. Nothing is guessed beyond that:
    a number that is not clearly international is refused, not stored wrong.
    """
    value = re.sub(r"[\s\-().]", "", raw or "")
    if value.startswith("00"):
        value = "+" + value[2:]
    if value.startswith("+"):
        digits = value[1:]
    elif default_dial:
        digits = default_dial + value.lstrip("0")
    else:
        return None
    if not digits.isdigit() or not 8 <= len(digits) <= 15:
        return None
    return "+" + digits


def _family_member(member):
    return {
        "id": member.id,
        "name": member.name,
        "relationship": member.relationship,
        "relationship_label": dict(
            member._fields["relationship"].selection
        ).get(member.relationship),
        "city": member.city or None,
        "fmb_id": member.fmb_id,
        "app_access": member.app_access,
        "latitude": member.latitude if (member.latitude or member.longitude) else None,
        "longitude": member.longitude if (member.latitude or member.longitude) else None,
    }


def _family_row(row):
    """A `_member_rows()` dict — {member, hint, tone} — as JSON."""
    data = _family_member(row["member"])
    data["hint"] = row["hint"]
    data["tone"] = row["tone"]
    return data


def _subscription(sub):
    if not sub:
        return None
    return {
        "id": sub.id,
        "plan": sub.plan_id.name,
        "state": sub.state,
        "activities_used": sub.activities_used,
        "activities_included": sub.activities_included,
        "activities_remaining": sub.activities_remaining,
        "period_end": sub.period_end.isoformat() if sub.period_end else None,
        "currency": sub.currency_id.name,
    }


def _order_summary(order):
    return {
        "id": order.id,
        "name": order.name,
        "title": order.title,
        "state": order.state,
        "state_label": dict(order._fields["state"].selection).get(order.state),
        "priority": order.priority,
        "is_urgent": order.priority == "1",
        "family_member": order.family_member_id.name or None,
        "service": order.service_id.name or None,
        "place": order.pickup_name or None,
        "video_call": bool(order.wants_video_call),
        "repeat": order.repeat_wish or None,
        "delivery_window": order.delivery_window or None,
        "urgent_delivery": order.urgent_delivery or None,
        "fmb_id": order.fmb_id or None,
        "created_at": order.create_date.isoformat() if order.create_date else None,
        "amount_total": order.amount_total,
        "currency": order.currency_id.name,
    }


# What a customer may add to a request, and how much of it.
ATTACH_KINDS = {
    # kind: (how many per request, largest size in bytes, accepted content types)
    "photo": (5, 6 * 1024 * 1024, {"image/jpeg", "image/png", "image/webp"}),
    "voice": (1, 3 * 1024 * 1024, {
        "audio/mp4", "video/mp4", "audio/x-m4a", "audio/aac", "audio/mpeg", "audio/3gpp", "video/3gpp",
        "audio/ogg", "audio/webm", "video/webm", "audio/x-wav", "audio/wav"}),
    "file": (1, 10 * 1024 * 1024, {"application/pdf"}),
}


def _attachment_row(order, attachment):
    mark = order.REQUEST_ATTACHMENT_MARK
    return {
        "id": attachment.id,
        "kind": (attachment.description or "")[len(mark):] or "file",
        "name": attachment.name,
        "size": attachment.file_size,
        "url": "/api/care/orders/%s/attachments/%s" % (order.id, attachment.id),
    }


def _order_detail(order):
    """Everything the web order-detail page shows, and nothing it doesn't.

    `worker_name` is read via sudo() for the same reason the HTML route does
    it that way: the customer is entitled to know who is coming, not to the
    roster faizy.worker carries alongside it — cnic, phone, email, base_rate —
    which has no portal ACL on purpose. Evidence images are returned as
    /faizy/evidence URLs (the session cookie fetches them directly) and only
    once a reviewer has approved them; `proof_visible` / `receipt_visible`
    come from faizy_pilot and are computed with sudo, because the customer
    cannot read the image fields themselves.
    """
    data = _order_summary(order)
    data.update({
        "service": order.service_id.name,
        "city": order.city,
        "street": order.street or None,
        "latitude": order.latitude if (order.latitude or order.longitude) else None,
        "longitude": order.longitude if (order.latitude or order.longitude) else None,
        "worker_name": order.worker_id.sudo().name or None,
        "description": order.description or None,
        "completion_note": order.completion_note or None,
        "receipt_note": order.receipt_note or None,
        # Only reviewed evidence. The raw /web/image URLs are staff-only now;
        # this route is served by faizy_pilot after the record rule and approval.
        "proof_image_url": (
            "/faizy/evidence/%s/proof" % order.id if order.proof_visible else None
        ),
        "receipt_image_url": (
            "/faizy/evidence/%s/receipt" % order.id if order.receipt_visible else None
        ),
        "purchase_value": order.purchase_value,
        "service_fee": order.service_fee,
        "platform_fee": order.platform_fee,
        "privacy_mode": order.privacy_mode,
        "attachments": [_attachment_row(order, a) for a in order.sudo()._request_attachments()],
        "can_attach": order.state not in ("completed", "cancelled"),
        "can_cancel": order.sudo()._customer_can_cancel(),
        "can_reschedule": order.sudo()._customer_can_reschedule(),
        "urgent_delivery_charge": (
            order.urgent_delivery_charge if order.urgent_delivery == "accepted" and order.urgent_delivery_charge else None
        ),
        "scheduled_date": (
            order.scheduled_date.isoformat() if order.scheduled_date else None
        ),
    })
    return data


def _catalog():
    categories = (
        request.env["faizy.service.category"].sudo().search([], order="sequence")
    )
    out = []
    for category in categories:
        services = category.service_ids.filtered("active")
        if not services:
            continue
        out.append({
            "id": category.id,
            "name": category.name,
            "icon": category.icon or None,
            "services": [
                {
                    "id": service.id,
                    "name": service.name,
                    "icon": service.icon or category.icon or None,
                    "description": service.description or None,
                    # A rider goes out: booked for a day and a window, not "now" (§76).
                    "needs_delivery": bool(service.needs_delivery),
                }
                for service in services
            ],
        })
    return out


class FaizyCareAPI(FaizyCustomerPortal):
    """The JSON data API behind /care, for the Android/iOS app.

    Same server, same models, same rules as the web portal — this is a data
    facade in front of it, not a second backend. Every route below reuses the
    exact validation the web form uses (`_create_care_request`, `_needs_plan`,
    `_member_rows`, inherited from FaizyCustomerPortal) rather than
    re-implementing it, so a booking cannot be accepted by the app and
    refused by the website, or the free-activity gate enforced in one place
    and forgotten in the other.

    Auth is the same session cookie a web login sets. There is deliberately
    no login route here: call Odoo's own `/web/session/authenticate` — plain
    JSON-RPC, unchanged across Odoo versions, exactly what the website login
    page itself calls — to establish the session, then every route below
    checks it the same way the website does (`auth="user"`). Reimplementing
    login would mean duplicating password verification and lockout behaviour
    Odoo already gets right, to save the mobile client one JSON-RPC envelope.

    `csrf=False` throughout: CSRF is an attack where a page in the victim's
    *browser* forges a request using cookies the browser attaches
    automatically. A native app is not a browser tab and does not attach
    this session cookie to requests it did not make itself, so the attack
    this token defends against does not apply here — `auth="user"` still
    requires the caller to hold a real session.
    """

    _ITEMS_PER_PAGE = 30

    # ── Sign-up from the app ─────────────────────────────────────────────
    #
    # The one route here that is not behind a session, because the caller
    # has no account yet. Three rules keep an anonymous write safe:
    #
    # 1. Shipped off. Nothing is created unless a Manager sets the system
    #    parameter `faizy.app_signup` to "on" (same pattern as
    #    `faizy.show_plan_prices`). Missing or anything else means off.
    # 2. Never attach to an existing customer. The website's /start matches a
    #    returning customer by phone, which is right there because it hands
    #    back no access. Here the caller walks away with a login, so matching
    #    by phone would give a stranger who knows a customer's number that
    #    customer's family and orders. An email or phone already on file is
    #    refused and the person is sent to sign in or to WhatsApp.
    # 3. Portal user only, never internal.
    #
    # 4. Rate limited. Every attempt, accepted or refused, is counted per
    #    caller address and across all callers, so the route cannot be used
    #    to flood the customer list or to test which numbers are customers.
    #
    # 5. The email must be proven. The app first asks /api/care/signup/code
    #    for a six-digit code, which is emailed; sign-up needs that code. On
    #    unless system parameter `faizy.app_signup_verify` is "off" (for local
    #    tests). It needs outgoing mail to work: with no mail server the code
    #    never arrives and nobody can sign up, which is the safe way to fail.
    #    The WhatsApp number is still not proven (docs/app/README.md, gap A1).

    _SIGNUP_PARAM = "faizy.app_signup"
    _SIGNUP_MIN_PASSWORD = 8
    _SIGNUP_PER_ADDRESS = 5      # attempts per address per hour
    _SIGNUP_ALL_CALLERS = 150    # attempts from everyone per hour
    _SIGNUP_WINDOW_MINUTES = 60

    _SIGNUP_VERIFY_PARAM = "faizy.app_signup_verify"

    def _app_signup_verified(self):
        value = request.env["ir.config_parameter"].sudo().get_param(self._SIGNUP_VERIFY_PARAM)
        return value != "off"

    def _signup_throttled(self):
        throttle = request.env["faizy.api.throttle"].sudo()
        address = request.httprequest.remote_addr or "unknown"
        within_own = throttle.allow(
            "signup", address, self._SIGNUP_PER_ADDRESS, self._SIGNUP_WINDOW_MINUTES
        )
        within_all = throttle.allow(
            "signup_all", "all", self._SIGNUP_ALL_CALLERS, self._SIGNUP_WINDOW_MINUTES
        )
        return not (within_own and within_all)

    def _valid_email(self, email):
        return bool(email) and "@" in email and not email.startswith("@") and not email.endswith("@")

    @http.route(
        ["/api/care/signup/code"],
        type="http", auth="public", website=True, methods=["POST"], csrf=False,
    )
    def api_care_signup_code(self, **kw):
        """Email a one-time code to the address in the JSON body.

        Answers the same whether or not the email is already a customer, so
        the route cannot be used to find out who is one. An address already
        on file gets a short note instead of a code, unless it is a customer
        the team saved who has no sign-in yet: they get the code.
        """
        if not self._app_signup_enabled():
            return request.make_json_response(
                {"ok": False, "error": "signup_closed"}, status=403
            )
        if self._signup_throttled():
            return request.make_json_response(
                {"ok": False, "error": "too_many_attempts"}, status=429
            )
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        email = (post.get("email") or "").strip().lower()
        if not self._valid_email(email):
            return request.make_json_response(
                {"ok": False, "errors": {"email": "invalid"}}, status=400
            )

        env = request.env
        known = (
            env["res.users"].sudo().with_context(active_test=False)
            .search_count([("login", "=ilike", email)], limit=1)
            or env["res.partner"].sudo().with_context(active_test=False)
            .search_count([("email", "=ilike", email)], limit=1)
        )
        invite = env["faizy.family.member"]._open_invite_for(email) if not known else None
        claim = self._claimable_contact(email) if known else None
        if known and not claim:
            # Somebody who is already with Faizy used to get silence here and
            # waited for a code that never came (decision §72). The mail goes
            # only to the address itself, so it tells a stranger nothing.
            self._send_already_with_faizy(email)
        elif invite:
            # This email is saved on somebody's family: the code joins that
            # family instead of opening a second account (decision §45). The
            # app gets the same answer; only the email says what will happen.
            self._send_join_code(invite, email)
        else:
            # A new address, or one the team saved on a customer who has no
            # sign-in yet: the code proves it is theirs.
            code = env["faizy.signup.code"].sudo().issue(email)
            company = env.company.sudo()
            mail = env["mail.mail"].sudo().create({
                "subject": env._("Your Faizy code: %s", code),
                "email_to": email,
                "email_from": company.email_formatted or company.email or False,
                "auto_delete": True,
                "body_html": env._(
                    "<p>Your Faizy verification code is <strong>%(code)s</strong>.</p>"
                    "<p>It works for %(minutes)s minutes. If you did not ask for it, "
                    "you can ignore this email.</p>",
                    code=code,
                    minutes=env["faizy.signup.code"].VALID_MINUTES,
                ),
            })
            # Sent now, not left for the hourly mail queue: the code only
            # lives 15 minutes. A failure stays on the mail as an exception
            # for staff to see; the caller gets the same answer either way.
            mail.send(raise_exception=False)
        return request.make_json_response({"ok": True})

    def _claimable_contact(self, email):
        """The one customer contact the team saved with `email` and who has no sign-in yet.

        Signing up with that address, proven by its code, gives that contact
        their login. Anything less clear-cut is left to the team: two contacts
        with the address, a company, a vendor, a Faizy, somebody's family login.
        """
        env = request.env
        Partner = env["res.partner"].sudo().with_context(active_test=False)
        partners = Partner.search([("email", "=ilike", email)], limit=2)
        if len(partners) != 1:
            return None
        partner = partners
        if (
            not partner.active or partner.is_company or partner.parent_id
            or partner.is_faizy_vendor or partner.faizy_household_id
            or env["res.users"].sudo().with_context(active_test=False).search_count(
                ["|", ("partner_id", "=", partner.id), ("login", "=ilike", email)], limit=1)
            or env["faizy.worker"].sudo().with_context(active_test=False).search_count(
                [("partner_id", "=", partner.id)], limit=1)
        ):
            return None
        return partner

    def _send_already_with_faizy(self, email):
        env = request.env
        company = env.company.sudo()
        mail = env["mail.mail"].sudo().create({
            "subject": env._("You are already with Faizy"),
            "email_to": email,
            "email_from": company.email_formatted or company.email or False,
            "auto_delete": True,
            "body_html": env._(
                "<p>Someone asked for a Faizy sign-up code for this email address.</p>"
                "<p>This address is already with Faizy, so no code was sent. If you have a "
                "Faizy account, open the app and sign in; if you forgot the password, tap "
                "<strong>Forgot password?</strong> on the sign-in screen.</p>"
                "<p>If you cannot sign in, message the Faizy team on WhatsApp: "
                "<a href=\"%(url)s\">%(url)s</a>. If you did not ask for this, you can ignore "
                "this email.</p>",
                url=whatsapp_url("") or "https://myfaizy.com",
            ),
        })
        mail.send(raise_exception=False)

    # ── one family, several logins (decision §45) ────────────────────────
    # The account owner saves a family member's email. When that person signs
    # up with it, the emailed code proves the address is theirs and the sign-up
    # joins the owner's family: same family, plan, Care Credits and requests,
    # with a login of their own. Only email is matched, never the phone, which
    # nobody has proven.
    _JOIN_PREFIX = "join:"
    _INVITES_PER_HOUR = 10

    def _send_join_code(self, member, email):
        env = request.env
        code = env["faizy.signup.code"].sudo().issue(self._JOIN_PREFIX + email)
        company = env.company.sudo()
        owner = member.partner_id.sudo()
        mail = env["mail.mail"].sudo().create({
            "subject": env._("Your Faizy code: %s", code),
            "email_to": email,
            "email_from": company.email_formatted or company.email or False,
            "auto_delete": True,
            "body_html": env._(
                "<p>Your Faizy verification code is <strong>%(code)s</strong>.</p>"
                "<p>%(owner)s has added you to their family on Faizy. When you finish "
                "signing up with this code you will join that family, with your own "
                "sign-in.</p>"
                "<p>It works for %(minutes)s minutes. If you did not ask for it, "
                "you can ignore this email.</p>",
                code=code, owner=owner.name, minutes=env["faizy.signup.code"].VALID_MINUTES,
            ),
        })
        mail.send(raise_exception=False)

    def _invite_family_member(self, member, email):
        """Save `email` on the member and tell them how to join. Returns an error code or None."""
        env = request.env
        taken = (
            env["res.users"].sudo().with_context(active_test=False)
            .search_count([("login", "=ilike", email)], limit=1)
            or env["res.partner"].sudo().with_context(active_test=False)
            .search_count([("email", "=ilike", email)], limit=1)
            or env["faizy.family.member"].sudo()
            .search_count([("email", "=ilike", email), ("id", "!=", member.id)], limit=1)
        )
        if taken:
            return "in_use"
        owner = member.partner_id.sudo()
        member.sudo().write({"email": email, "app_invited_on": fields.Datetime.now()})
        company = env.company.sudo()
        mail = env["mail.mail"].sudo().create({
            "subject": env._("%s added you to their family on Faizy", owner.name),
            "email_to": email,
            "email_from": company.email_formatted or company.email or False,
            "auto_delete": True,
            "body_html": env._(
                "<p>%(owner)s has added you to their family on Faizy, so you can ask for "
                "help and follow requests too.</p>"
                "<p>Open the Faizy app, choose Create account and sign up with this email "
                "address (%(email)s). You will join their family; no second account is made.</p>"
                "<p>If you do not know %(owner)s, you can ignore this email.</p>",
                owner=owner.name, email=email,
            ),
        })
        mail.send(raise_exception=False)
        member.sudo().message_post(body=env._("Invited to the app by the customer (%s).", email))
        return None

    def _own_family_member(self, member_id):
        """(member, error response). Only the account owner manages app access."""
        me = request.env.user.partner_id
        if me != self._customer():
            return None, request.make_json_response({"ok": False, "error": "owner_only"}, status=403)
        member = request.env["faizy.family.member"].search(
            [("id", "=", member_id), ("partner_id", "=", me.id)], limit=1)
        if not member:
            return None, request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        return member, None

    @http.route(
        ["/api/care/family/<int:member_id>/invite"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_family_invite(self, member_id, **kw):
        env = request.env
        if not env["faizy.api.throttle"].sudo().allow(
            "family_invite", str(env.user.id), self._INVITES_PER_HOUR, 60
        ):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        member, refused = self._own_family_member(member_id)
        if refused:
            return refused
        email = ((request.get_json_data() or {}).get("email") or "").strip().lower()
        if not self._valid_email(email):
            return request.make_json_response({"ok": False, "errors": {"email": "invalid"}}, status=400)
        if member.app_partner_id:
            return request.make_json_response({"ok": False, "errors": {"email": "already_joined"}}, status=400)
        error = self._invite_family_member(member, email)
        if error:
            return request.make_json_response({"ok": False, "errors": {"email": error}}, status=400)
        return request.make_json_response({"ok": True, "member": _family_member(member)})

    @http.route(
        ["/api/care/family/<int:member_id>/revoke"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_family_revoke(self, member_id, **kw):
        """Take app access back: the invite is withdrawn or the login is closed."""
        refused = _not_json()
        if refused:
            return refused
        member, refused = self._own_family_member(member_id)
        if refused:
            return refused
        login_partner = member.app_partner_id.sudo()
        if login_partner:
            users = request.env["res.users"].sudo().search([("partner_id", "=", login_partner.id)])
            users.filtered(lambda u: u._is_portal()).with_user(SUPERUSER_ID).sudo().write({"active": False})
            login_partner.write({"faizy_household_id": False})
        member.sudo().write({"app_partner_id": False, "app_invited_on": False, "email": False})
        member.sudo().message_post(body=request.env._("App access removed by the customer."))
        return request.make_json_response({"ok": True, "member": _family_member(member)})

    # ── forgotten password ───────────────────────────────────────────────
    # A customer proves they can read their sign-in email with a one-time
    # code, then sets a new password. Customers (portal accounts) only: a
    # staff login can never be reset from here. Both routes answer the same
    # whether or not the email belongs to anyone.
    _RESET_PER_ADDRESS = 5       # per network address per hour
    _RESET_PER_EMAIL = 3         # codes per email per hour
    _RESET_ALL_CALLERS = 150     # from everyone per hour

    def _reset_throttled(self, email=None):
        throttle = request.env["faizy.api.throttle"].sudo()
        address = request.httprequest.remote_addr or "unknown"
        ok = throttle.allow("pwreset", address, self._RESET_PER_ADDRESS, 60)
        ok = throttle.allow("pwreset_all", "all", self._RESET_ALL_CALLERS, 60) and ok
        if email:
            ok = throttle.allow("pwreset_email", email, self._RESET_PER_EMAIL, 60) and ok
        return not ok

    def _reset_customer(self, email):
        """The active customer account that signs in with `email`, or nothing."""
        user = request.env["res.users"].sudo().search([("login", "=ilike", email)], limit=1)
        return user if user and user.active and user.share and user._is_portal() else user.browse()

    @http.route(
        ["/api/care/password/code"],
        type="http", auth="public", website=True, methods=["POST"], csrf=False,
    )
    def api_care_password_code(self, **kw):
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        email = (post.get("email") or "").strip().lower()
        if not self._valid_email(email):
            return request.make_json_response({"ok": False, "errors": {"email": "invalid"}}, status=400)
        if self._reset_throttled(email):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        env = request.env
        if self._reset_customer(email):
            code = env["faizy.signup.code"].sudo().issue("reset:" + email)
            company = env.company.sudo()
            mail = env["mail.mail"].sudo().create({
                "subject": env._("Your Faizy password code: %s", code),
                "email_to": email,
                "email_from": company.email_formatted or company.email or False,
                "auto_delete": True,
                "body_html": env._(
                    "<p>Your Faizy code to set a new password is <strong>%(code)s</strong>.</p>"
                    "<p>It works for %(minutes)s minutes. If you did not ask for it, ignore this "
                    "email and your password stays as it is.</p>",
                    code=code, minutes=env["faizy.signup.code"].VALID_MINUTES,
                ),
            })
            mail.send(raise_exception=False)
        return request.make_json_response({"ok": True})

    @http.route(
        ["/api/care/password/reset"],
        type="http", auth="public", website=True, methods=["POST"], csrf=False,
    )
    def api_care_password_reset(self, **kw):
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        email = (post.get("email") or "").strip().lower()
        password = post.get("password") or ""
        if self._reset_throttled():
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        errors = {}
        if not self._valid_email(email):
            errors["email"] = "invalid"
        if not isinstance(password, str) or len(password) < self._SIGNUP_MIN_PASSWORD:
            errors["password"] = "too_short"
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        user = self._reset_customer(email)
        # The code is checked even when there is no such customer, so the two
        # cases take the same path and give the same answer.
        valid = request.env["faizy.signup.code"].sudo().check("reset:" + email, post.get("code"))
        if not (user and valid):
            return request.make_json_response({"ok": False, "errors": {"code": "invalid"}}, status=400)
        user.write({"password": password})
        user.partner_id.message_post(body=request.env._("Password changed from the Faizy app with an emailed code."))
        return request.make_json_response({"ok": True})

    # ── The WhatsApp number is proven too (decision §78) ─────────────────
    #
    # Off unless a Manager sets `faizy.app_whatsapp_otp` to "on". When on,
    # sign-up needs a second code, sent to the WhatsApp number itself, on top
    # of the emailed one. The email rules above do not change. A code is
    # stored only as a hash, is never written to the message queue staff
    # read, and each number can be sent a handful an hour whoever asks.

    _WA_OTP_PARAM = "faizy.app_whatsapp_otp"
    _WA_OTP_PREFIX = "wa:"
    _WA_OTP_PER_NUMBER = 3       # codes per number per hour
    _WA_OTP_ALL_NUMBERS = 60     # codes to everyone per hour: a ceiling on spend

    def _app_whatsapp_otp(self):
        return request.env["ir.config_parameter"].sudo().get_param(self._WA_OTP_PARAM) == "on"

    @http.route(
        ["/api/care/signup/whatsapp-code"],
        type="http", auth="public", website=True, methods=["POST"], csrf=False,
    )
    def api_care_signup_whatsapp_code(self, **kw):
        """Send a one-time code to the WhatsApp number in the JSON body.

        `required: false` means this server does not ask for one and nothing
        was sent. The answer is the same for a number that is already a
        customer's, so the route cannot be used to find out whose it is.
        """
        if not self._app_signup_enabled():
            return request.make_json_response({"ok": False, "error": "signup_closed"}, status=403)
        if not self._app_whatsapp_otp():
            return request.make_json_response({"ok": True, "required": False})
        if self._signup_throttled():
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        phone = normalize_phone((post.get("phone") or "").strip())
        if not phone:
            return request.make_json_response(
                {"ok": False, "errors": {"phone": "needs_country_code"}}, status=400)
        throttle = request.env["faizy.api.throttle"].sudo()
        within_number = throttle.allow("wa_otp", phone, self._WA_OTP_PER_NUMBER, self._SIGNUP_WINDOW_MINUTES)
        within_all = throttle.allow("wa_otp_all", "all", self._WA_OTP_ALL_NUMBERS, self._SIGNUP_WINDOW_MINUTES)
        if not (within_number and within_all):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        company = request.env.company.sudo()
        if not company._faizy_whatsapp_otp_ready():
            return request.make_json_response({"ok": False, "error": "whatsapp_unavailable"}, status=503)
        code = request.env["faizy.signup.code"].sudo().issue(self._WA_OTP_PREFIX + phone)
        try:
            company._send_whatsapp_otp(phone, code)
        except UserError:
            return request.make_json_response({"ok": False, "error": "whatsapp_unavailable"}, status=503)
        return request.make_json_response({"ok": True, "required": True})

    def _app_signup_enabled(self):
        value = request.env["ir.config_parameter"].sudo().get_param(self._SIGNUP_PARAM)
        return value == "on"

    @http.route(
        ["/api/care/signup"],
        type="http", auth="public", website=True, methods=["POST"], csrf=False,
    )
    def api_care_signup(self, **kw):
        """Create a customer and their portal login from a JSON body.

        Body: name, phone (WhatsApp number), email, password, and optionally
        country_code (ISO alpha-2). On success the app calls
        `/web/session/authenticate` with the same email and password, exactly
        as for any other login; this route does not open a session itself.
        """
        if not self._app_signup_enabled():
            return request.make_json_response(
                {"ok": False, "error": "signup_closed"}, status=403
            )

        if self._signup_throttled():
            return request.make_json_response(
                {"ok": False, "error": "too_many_attempts"}, status=429
            )

        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        name = (post.get("name") or "").strip()
        phone = (post.get("phone") or "").strip()
        email = (post.get("email") or "").strip().lower()
        password = post.get("password") or ""
        country_code = (post.get("country_code") or "").strip().upper()

        errors = {}
        if not name:
            errors["name"] = "required"
        if not phone:
            errors["phone"] = "required"
        else:
            raw_phone = phone
            phone = normalize_phone(phone)
            if not phone:
                errors["phone"] = "needs_country_code"
        if not self._valid_email(email):
            errors["email"] = "invalid"
        if len(password) < self._SIGNUP_MIN_PASSWORD:
            errors["password"] = "too_short"
        if errors:
            return request.make_json_response(
                {"ok": False, "errors": errors}, status=400
            )
        # An email saved on a family is always proven with its code, whatever
        # the verification switch says: the code is what stops a stranger who
        # knows the address from joining that family.
        invite = request.env["faizy.family.member"]._open_invite_for(email)
        Code = request.env["faizy.signup.code"].sudo()
        if invite:
            verified = Code.check(self._JOIN_PREFIX + email, post.get("code"))
        else:
            verified = not self._app_signup_verified() or Code.check(email, post.get("code"))
        if not verified:
            return request.make_json_response(
                {"ok": False, "errors": {"code": "invalid"}}, status=400
            )

        # The number is proven after the email, so a wrong email code never
        # spends the WhatsApp one.
        if self._app_whatsapp_otp() and not Code.check(self._WA_OTP_PREFIX + phone, post.get("wa_code")):
            return request.make_json_response(
                {"ok": False, "errors": {"wa_code": "invalid"}}, status=400
            )

        env = request.env
        Users = env["res.users"].sudo().with_context(active_test=False)
        Partner = env["res.partner"].sudo().with_context(active_test=False)
        # A contact the team saved with this email and no sign-in: the code
        # just proved the address, so the login goes on that contact (§72).
        claim = (not invite and self._claimable_contact(email)) or Partner
        if (
            Users.search_count([("login", "=ilike", email)], limit=1)
            or Partner.search_count([("email", "=ilike", email), ("id", "not in", claim.ids)], limit=1)
            or Partner.search_count([("phone", "in", [phone, raw_phone]), ("id", "not in", claim.ids)], limit=1)
            # A number belongs to one family: one saved as another customer's
            # extra number or on another family's member is taken too. The
            # family being joined may already hold it (decision §53).
            or not Partner._faizy_phone_free(phone, claim or (invite.partner_id if invite else None))
        ):
            # One answer for all three, so the route does not say which of
            # the email or the number is already a customer.
            return request.make_json_response(
                {"ok": False, "error": "already_registered"}, status=409
            )

        country = env["res.country"].sudo().search(
            [("code", "=", country_code)], limit=1
        ) if country_code else env["res.country"]

        owner = invite.partner_id.sudo() if invite else env["res.partner"]
        if claim:
            partner = claim
            # The team's record stays as they wrote it; only gaps are filled.
            partner.write({
                "is_faizy_customer": True,
                **({} if partner.phone else {"phone": phone}),
                **({} if partner.country_id or not country else {"country_id": country.id}),
            })
        else:
            partner = env["res.partner"].sudo().create({
                "name": name,
                "phone": phone,
                "email": email,
                "country_id": country.id or False,
                # A family login is not a second customer: it shares the owner's.
                "is_faizy_customer": not owner,
                "faizy_household_id": owner.id or False,
            })
        env["res.users"].sudo().with_context(no_reset_password=True).create({
            "name": partner.name if claim else name,
            "login": email,
            "email": email,
            "password": password,
            "partner_id": partner.id,
            "group_ids": [(6, 0, [env.ref("base.group_portal").id])],
        })
        if owner:
            invite.sudo().write({"app_partner_id": partner.id})
            owner.message_post(body=env._(
                "%(name)s joined this family from the mobile app with their own sign-in (%(email)s).",
                name=name, email=email,
            ))
        elif claim:
            partner.message_post(body=env._(
                "Got their own sign-in from the mobile app, on the record the team already had."))
        else:
            partner.message_post(body=env._("Signed up from the mobile app."))

        return request.make_json_response({
            "ok": True,
            "partner": {"id": partner.id, "name": partner.name},
            "joined_family": bool(owner),
            "family_of": owner.name if owner else None,
        })

    @http.route(["/api/care/home"], type="http", auth="user", website=True, csrf=False)
    def api_care_home(self, **kw):
        me = request.env.user.partner_id
        partner = self._customer()
        orders = request.env["faizy.order"]
        family = request.env["faizy.family.member"].search(
            [("partner_id", "=", partner.id)]
        )

        return request.make_json_response({
            "partner": {
                "id": me.id,
                "name": me.name,
                "first_name": (me.name or "").split(" ")[0],
            },
            # Whose family this is. A family login shares the owner's plan,
            # Care Credits, family and requests.
            "household": {
                "is_owner": me == partner,
                "owner_name": partner.name,
            },
            # The app tour plays once per person, at their first sign-in (decision §58).
            "tour_seen": me.sudo().faizy_tour_seen,
            # The optional profile: how much is filled, and what filling it earns.
            "profile": {
                "progress": me.sudo().faizy_profile_progress,
                "rewarded": me.sudo().faizy_profile_rewarded,
                "reward_credits": 0 if me.sudo().faizy_household_id else max(int(
                    request.env["ir.config_parameter"].sudo().get_param("faizy.profile_reward_credits", 2) or 0), 0),
            },
            "free_activities": partner.faizy_free_activities,
            "needs_plan": self._needs_plan(partner),
            "subscription": _subscription(partner.faizy_subscription_id),
            "family": [_family_row(r) for r in self._member_rows(family)],
            "cities": self._service_cities(),
            "cities_soon": self._cities_soon(),
            "family_count": len(family),
            "order_count": orders.search_count([("partner_id", "=", partner.id)]),
            "open_count": orders.search_count([
                ("partner_id", "=", partner.id),
                ("state", "not in", ("completed", "cancelled")),
            ]),
            "recent_orders": [
                _order_summary(o)
                for o in orders.search([("partner_id", "=", partner.id)], limit=5)
            ],
            "wa_new_task": whatsapp_url(WA_NEW_TASK),
            "wa_add_member": whatsapp_url(WA_ADD_MEMBER),
            "wa_change_plan": whatsapp_url(WA_CHANGE_PLAN),
        })

    @http.route(["/api/care/orders"], type="http", auth="user", website=True, csrf=False)
    def api_care_orders(self, page="1", **kw):
        partner = self._customer()
        Order = request.env["faizy.order"]
        domain = [("partner_id", "=", partner.id)]

        try:
            page_num = max(int(page), 1)
        except (TypeError, ValueError):
            page_num = 1

        step = self._ITEMS_PER_PAGE
        total = Order.search_count(domain)
        orders = Order.search(domain, limit=step, offset=(page_num - 1) * step)

        return request.make_json_response({
            "orders": [_order_summary(o) for o in orders],
            "page": page_num,
            "page_size": step,
            "total": total,
        })

    @http.route(
        ["/api/care/orders/<int:order_id>"],
        type="http", auth="user", website=True, csrf=False,
    )
    def api_care_order_detail(self, order_id, **kw):
        try:
            order = request.env["faizy.order"].browse(order_id)
            # Forces the record rule to run — a foreign id raises rather than
            # returning someone else's family details as JSON.
            order.check_access("read")
            order.read(["name"])
        except (AccessError, MissingError):
            return request.make_json_response({"error": "not_found"}, status=404)

        return request.make_json_response(_order_detail(order))

    # ── Photos, a voice note and a file on a request ─────────────────────
    #
    # The app sends the request first, then each attachment to it. An upload
    # is a multipart form, which another website could also post on the
    # customer's cookie; the X-Faizy-App header cannot be sent cross-site
    # without a CORS preflight, which this server never grants.

    def _own_order(self, order_id):
        order = request.env["faizy.order"].browse(order_id)
        try:
            order.check_access("read")
            order.read(["name"])  # forces the record rule to run
        except (AccessError, MissingError):
            return None
        return order

    @http.route(
        ["/api/care/orders/<int:order_id>/attachments"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_order_attach(self, order_id, kind="", **kw):
        env = request.env
        if request.httprequest.headers.get("X-Faizy-App") != "1":
            return request.make_json_response({"ok": False, "error": "bad_request"}, status=400)
        if not env["faizy.api.throttle"].sudo().allow("order_attach", str(env.user.id), 30, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        order = self._own_order(order_id)
        if not order:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        if order.state in ("completed", "cancelled"):
            return request.make_json_response({"ok": False, "error": "request_closed"}, status=400)
        if kind not in ATTACH_KINDS:
            return request.make_json_response({"ok": False, "errors": {"kind": "invalid"}}, status=400)
        most, largest, accepted = ATTACH_KINDS[kind]
        upload = request.httprequest.files.get("file")
        if not upload:
            return request.make_json_response({"ok": False, "errors": {"file": "required"}}, status=400)
        data = upload.read(largest + 1)
        if not data:
            return request.make_json_response({"ok": False, "errors": {"file": "required"}}, status=400)
        if len(data) > largest:
            return request.make_json_response({"ok": False, "error": "attachment_too_big"}, status=400)
        # The type is read from the file itself, never from what the phone claims.
        mimetype = guess_mimetype(data)
        if mimetype not in accepted:
            return request.make_json_response({"ok": False, "error": "attachment_type"}, status=400)
        mark = order.REQUEST_ATTACHMENT_MARK
        have = order.sudo()._request_attachments().filtered(lambda a: a.description == mark + kind)
        if len(have) >= most:
            return request.make_json_response({"ok": False, "error": "attachments_full"}, status=400)
        extension = {
            "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/pdf": "pdf",
        }.get(mimetype) or (upload.filename or "").rsplit(".", 1)[-1].lower()[:5] or "m4a"
        if not re.fullmatch(r"[a-z0-9]{2,5}", extension):
            extension = "m4a"
        label = {"photo": "Photo", "voice": "Voice note", "file": "File"}[kind]
        attachment = env["ir.attachment"].sudo().create({
            "name": "%s %s.%s" % (label, len(have) + 1, extension),
            "raw": data, "mimetype": mimetype, "description": mark + kind,
            "res_model": "faizy.order", "res_id": order.id,
        })
        return request.make_json_response({"ok": True, "attachment": _attachment_row(order, attachment)})

    @http.route(
        ["/api/care/orders/<int:order_id>/cancel"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_order_cancel(self, order_id, **kw):
        """The customer cancels their own request, only before a helper has it."""
        refused = _not_json()
        if refused:
            return refused
        order = self._own_order(order_id)
        if not order:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        record = order.sudo()
        if not record._customer_can_cancel():
            return request.make_json_response({"ok": False, "error": "cannot_cancel"}, status=400)
        reason = ((request.get_json_data() or {}).get("reason") or "").strip()[:300]
        credit_to_return = record.action_customer_cancel(reason)
        return request.make_json_response(
            {"ok": True, "credit_to_return": credit_to_return, "order": _order_detail(order)})

    @http.route(
        ["/api/care/orders/<int:order_id>/reschedule"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_order_reschedule(self, order_id, **kw):
        """The customer moves a delivery to another day or window, until the
        cut-off the day before and only while nobody has the job (decision §76)."""
        refused = _not_json()
        if refused:
            return refused
        order = self._own_order(order_id)
        if not order:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        record = order.sudo()
        if not record._customer_can_reschedule():
            return request.make_json_response({"ok": False, "error": "cannot_reschedule"}, status=400)
        post = request.get_json_data() or {}
        try:
            day = fields.Date.to_date((post.get("scheduled_date") or "").strip() or False)
        except ValueError:
            day = False
        window = (post.get("delivery_window") or "").strip() or False
        errors = record._faizy_check_delivery_slot(day, window)
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        record.write({
            "delivery_window": window,
            "scheduled_date": record._faizy_delivery_datetime(day, window),
        })
        record.message_post(body="The customer moved this delivery from the app.")
        return request.make_json_response({"ok": True, "order": _order_detail(order)})

    def _own_attachment(self, order_id, attachment_id):
        order = self._own_order(order_id)
        if not order:
            return None, None
        attachment = order.sudo()._request_attachments().filtered(lambda a: a.id == attachment_id)
        return order, attachment

    @http.route(
        ["/api/care/orders/<int:order_id>/attachments/<int:attachment_id>"],
        type="http", auth="user", website=True, methods=["GET"], csrf=False,
    )
    def api_care_order_attachment(self, order_id, attachment_id, **kw):
        _order, attachment = self._own_attachment(order_id, attachment_id)
        if not attachment:
            return request.not_found()
        stream = request.env["ir.binary"].sudo()._get_stream_from(attachment)
        # A file is always downloaded, never opened in the page it came from.
        response = stream.get_response(
            as_attachment=attachment.mimetype == "application/pdf", max_age=0)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @http.route(
        ["/api/care/orders/<int:order_id>/attachments/<int:attachment_id>/delete"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_order_attachment_delete(self, order_id, attachment_id, **kw):
        refused = _not_json()
        if refused:
            return refused
        order, attachment = self._own_attachment(order_id, attachment_id)
        if not attachment:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        if order.state != "pending":
            # Once a helper has the job, what they were given stays on record.
            return request.make_json_response({"ok": False, "error": "request_closed"}, status=400)
        attachment.unlink()
        return request.make_json_response({"ok": True})

    # ── Speaking assistant ───────────────────────────────────────────────
    #
    # The assistant runs on ElevenLabs. The app must never hold the
    # ElevenLabs API key (anyone could read it out of the app and spend the
    # account), so a signed-in customer asks this route for a short-lived
    # conversation token and the key stays here on the server.
    #
    # Off until a Manager sets both system parameters:
    #   faizy.elevenlabs_api_key   the account key
    #   faizy.elevenlabs_agent_id  the Faizy agent
    # Moving to another ElevenLabs account is these two values and nothing
    # else. The assistant itself cannot create anything: it fills in the
    # request on the phone and the customer's own tap sends it through
    # /api/care/request like any other request.

    _ASSISTANT_KEY_PARAM = "faizy.elevenlabs_api_key"
    _ASSISTANT_AGENT_PARAM = "faizy.elevenlabs_agent_id"
    _ASSISTANT_TOKEN_URL = "https://api.elevenlabs.io/v1/convai/conversation/token"
    _ASSISTANT_PER_CUSTOMER = 3    # conversations per customer per day (Umer, 2 Dec 2026)
    _ASSISTANT_ALL_CUSTOMERS = 20   # conversations from everyone per day (Umer, 4 Dec 2026; was 200)

    @http.route(
        ["/api/care/assistant/token"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_assistant_token(self, **kw):
        refused = _not_json()
        if refused:
            return refused
        params = request.env["ir.config_parameter"].sudo()
        api_key = params.get_param(self._ASSISTANT_KEY_PARAM)
        agent_id = params.get_param(self._ASSISTANT_AGENT_PARAM)
        if not api_key or not agent_id:
            return request.make_json_response(
                {"ok": False, "error": "assistant_off"}, status=503
            )

        partner = request.env.user.partner_id
        throttle = request.env["faizy.api.throttle"].sudo()
        within_own = throttle.allow(
            "assistant_day", str(partner.id), self._ASSISTANT_PER_CUSTOMER, 24 * 60
        )
        within_all = throttle.allow(
            "assistant_all", "all", self._ASSISTANT_ALL_CUSTOMERS, 24 * 60
        )
        if not (within_own and within_all):
            return request.make_json_response(
                {"ok": False, "error": "assistant_limit"}, status=429
            )

        try:
            response = requests.get(
                self._ASSISTANT_TOKEN_URL,
                params={"agent_id": agent_id},
                headers={"xi-api-key": api_key},
                timeout=10,
            )
            response.raise_for_status()
            token = response.json().get("token")
        except (requests.RequestException, ValueError) as error:
            # The key is in the request headers, never in the message.
            _logger.warning("Faizy assistant: token request failed (%s)", type(error).__name__)
            token = None
        if not token:
            return request.make_json_response(
                {"ok": False, "error": "assistant_unavailable"}, status=502
            )

        return request.make_json_response({
            "ok": True,
            "token": token,
            "customer": {"first_name": (partner.name or "").split(" ")[0]},
        })

    # ── Profile and plans ─────────────────────────────────────────────────
    #
    # The customer's own details and the plans on offer. Plan prices go out
    # only when `faizy.plan.prices_public()` says so (faizy.show_plan_prices,
    # Umer's written approval); until then the app says the price is
    # confirmed on WhatsApp, exactly like the website. The login email is not
    # changed from the app: it is the account key and changing it needs proof.

    def _wallet(self, partner):
        """The customer's own wallet: balance and the last ten ledger lines.

        Read with sudo() because portal users have no access to the ledger;
        the domain is the caller's own partner, never anything from the request.
        """
        Txn = request.env["faizy.wallet.transaction"].sudo()
        lines = Txn.search([("partner_id", "=", partner.id)], limit=10)
        currency = (lines[:1].currency_id or request.env.company.currency_id).name
        return {
            "balance": partner.sudo().wallet_balance,
            "currency": currency,
            "lines": [{
                "date": line.create_date.date().isoformat() if line.create_date else None,
                "type": line.txn_type,
                "amount": line.amount,
                "currency": line.currency_id.name,
                "reference": line.order_id.name or line.reference or None,
            } for line in lines],
        }

    @http.route(["/api/care/profile"], type="http", auth="user", website=True, methods=["GET"], csrf=False)
    def api_care_profile(self, **kw):
        me = request.env.user.partner_id
        partner = self._customer()
        Plan = request.env["faizy.plan"].sudo()
        show_prices = Plan.prices_public()
        plans = []
        for plan in Plan.search([("active", "=", True)], order="sequence, id"):
            plans.append({
                "id": plan.id,
                "code": plan.code,
                "name": plan.name,
                "credits": plan.activities_included if show_prices else None,
                "description": plan.description or None,
                "features": [f.name for f in plan.feature_ids.sorted("sequence")],
                "prices": [
                    {"currency": price.currency_id.name, "amount": price.amount}
                    for price in plan.price_ids
                ] if show_prices else None,
            })
        return request.make_json_response({
            "name": me.name,
            "email": request.env.user.login,
            "phone": me.phone or None,
            "phones": [self._phone_row(row) for row in partner.sudo().faizy_phone_ids],
            "country": me.country_id.name or None,
            "household": {"is_owner": me == partner, "owner_name": partner.name},
            "subscription": _subscription(partner.faizy_subscription_id),
            "free_activities": partner.faizy_free_activities,
            "plans": plans,
            "prices_public": bool(show_prices),
            "wallet": self._wallet(partner),
            "wa_change_plan": whatsapp_url(WA_CHANGE_PLAN),
            # Paying for a plan by Easypaisa or bank transfer (decision §59).
            "payment": self._payment_details() if show_prices else {"ready": False, "easypaisa": None, "bank": None},
            "pending_payment": self._payment_row(self._open_payment(partner)),
        })

    @http.route(["/api/care/profile"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_profile_update(self, **kw):
        env = request.env
        if not env["faizy.api.throttle"].sudo().allow("profile", str(env.user.id), 20, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        values, errors = {}, {}
        if "name" in post:
            name = (post.get("name") or "").strip()[:80]
            if not name:
                errors["name"] = "required"
            values["name"] = name
        if "phone" in post:
            phone = normalize_phone(post.get("phone"))
            if not phone:
                errors["phone"] = "needs_country_code"
            elif not self._phone_free_for_me(phone):
                errors["phone"] = "taken"
            values["phone"] = phone
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        if values:
            env.user.partner_id.sudo().write(values)
        return request.make_json_response({"ok": True})

    # ── About the customer (decision §50) ────────────────────────────────
    # Sign-up asks four things. Everything else is optional, asked one
    # question at a time, and stored on the caller's own partner: where they
    # live, who they care for, what matters to them, their work, and whether
    # they have property or paperwork in Pakistan. A complete profile earns
    # free Care Credits once (system parameter faizy.profile_reward_credits,
    # default 2). Religion, sect and income are never asked.
    _ABOUT_MAX_PICKS = 8
    _PLACES_MAX = 20
    _DATES_MAX = 20

    # ── Choosing and paying for a plan (decision §59) ───────────────────
    #
    # No gateway. The customer chooses a plan, pays from their own Easypaisa
    # or bank app, and sends the transaction ID. A person on the team checks
    # the statement and confirms in the ERP; nothing starts before that.

    def _payment_details(self):
        return request.env.company.sudo()._faizy_payment_details()

    @staticmethod
    def _payment_row(payment):
        if not payment:
            return None
        return {
            "id": payment.id, "reference": payment.name, "plan": payment.plan_id.name,
            "amount": payment.amount, "currency": payment.currency_id.name, "state": payment.state,
            "reject_reason": payment.reject_reason or None,
        }

    def _open_payment(self, partner):
        """The payment the app should show: one in progress, else a rejection from the last week."""
        Payment = request.env["faizy.payment"].sudo()
        current = Payment.search(
            [("partner_id", "=", partner.id), ("state", "in", ("awaiting", "submitted"))], limit=1)
        if current:
            return current
        last = Payment.search([("partner_id", "=", partner.id)], limit=1)
        week_ago = fields.Datetime.subtract(fields.Datetime.now(), days=7)
        return last if last.state == "rejected" and last.reviewed_on and last.reviewed_on >= week_ago else Payment

    def _own_payment(self, payment_id):
        return request.env["faizy.payment"].sudo().search(
            [("id", "=", payment_id), ("partner_id", "=", self._customer().id)], limit=1)

    @http.route(["/api/care/plan/choose"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_plan_choose(self, **kw):
        env = request.env
        refused = _not_json()
        if refused:
            return refused
        if not env["faizy.api.throttle"].sudo().allow("plan_choose", str(env.user.id), 10, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        partner = self._customer()
        if env.user.partner_id != partner:
            return request.make_json_response({"ok": False, "error": "plan_owner_only"}, status=403)
        Plan = env["faizy.plan"].sudo()
        if not Plan.prices_public() or not self._payment_details()["ready"]:
            return request.make_json_response({"ok": False, "error": "plans_not_open"}, status=409)
        post = request.get_json_data() or {}
        try:
            plan = Plan.search([("id", "=", int(post.get("plan_id") or 0)), ("active", "=", True)], limit=1)
        except (TypeError, ValueError):
            plan = Plan
        if not plan:
            return request.make_json_response({"ok": False, "errors": {"plan": "invalid"}}, status=400)
        # Easypaisa and local transfers are in rupees: only a published rupee price will do.
        currency = plan.default_currency()
        price = plan._published(currency)
        if not price or price.amount <= 0:
            return request.make_json_response({"ok": False, "error": "price_not_set"}, status=409)
        Payment = env["faizy.payment"].sudo()
        open_ones = Payment.search([("partner_id", "=", partner.id), ("state", "in", ("awaiting", "submitted"))])
        if open_ones.filtered(lambda p: p.state == "submitted"):
            return request.make_json_response({"ok": False, "error": "payment_being_checked"}, status=409)
        open_ones.write({"state": "cancelled"})
        payment = Payment.create({
            "partner_id": partner.id, "paid_by_id": env.user.partner_id.id, "plan_id": plan.id,
            "currency_id": currency.id, "amount": price.amount,
        })
        return request.make_json_response(
            {"ok": True, "payment": self._payment_row(payment), "details": self._payment_details()})

    @http.route(["/api/care/payment/<int:payment_id>/paid"], type="http", auth="user", website=True,
                methods=["POST"], csrf=False)
    def api_care_payment_paid(self, payment_id, **kw):
        env = request.env
        refused = _not_json()
        if refused:
            return refused
        if not env["faizy.api.throttle"].sudo().allow("payment_paid", str(env.user.id), 10, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        payment = self._own_payment(payment_id)
        if not payment or payment.state != "awaiting":
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        post = request.get_json_data() or {}
        method = post.get("method")
        reference = " ".join(str(post.get("transaction_ref") or "").split())[:60]
        details = self._payment_details()
        errors = {}
        if method not in ("easypaisa", "bank") or not details[method]:
            errors["method"] = "invalid"
        if len(reference) < 4:
            errors["transaction_ref"] = "required"
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        payment.write({"method": method, "transaction_ref": reference, "state": "submitted"})
        payment.message_post(body=env._("The customer says they have paid, from the mobile app."))
        return request.make_json_response({"ok": True, "payment": self._payment_row(payment)})

    @http.route(["/api/care/payment/<int:payment_id>/cancel"], type="http", auth="user", website=True,
                methods=["POST"], csrf=False)
    def api_care_payment_cancel(self, payment_id, **kw):
        refused = _not_json()
        if refused:
            return refused
        payment = self._own_payment(payment_id)
        if not payment or payment.state != "awaiting":
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        payment.state = "cancelled"
        return request.make_json_response({"ok": True})

    # ── Other numbers and service wishes (decision §53) ─────────────────

    _PHONES_MAX = 4
    _WISH_PER_DAY = 5
    _WISH_MAX_CHARS = 300

    @staticmethod
    def _phone_row(row):
        return {"id": row.id, "phone": row.phone, "label": row.label or None}

    def _phone_free_for_me(self, phone):
        """No other family holds `phone`; the caller's own family may."""
        return request.env["res.partner"]._faizy_phone_free(phone, self._customer())

    @http.route(["/api/care/profile/phones"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_phone_add(self, **kw):
        env = request.env
        if not env["faizy.api.throttle"].sudo().allow("profile", str(env.user.id), 20, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        partner = self._customer().sudo()
        phone = normalize_phone(post.get("phone"))
        errors = {}
        if not phone:
            errors["phone"] = "needs_country_code"
        elif phone == partner.phone or phone in partner.faizy_phone_ids.mapped("phone"):
            errors["phone"] = "already_saved"
        elif not self._phone_free_for_me(phone):
            errors["phone"] = "taken"
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        if len(partner.faizy_phone_ids) >= self._PHONES_MAX:
            return request.make_json_response({"ok": False, "error": "phones_full"}, status=400)
        row = env["faizy.customer.phone"].sudo().create({
            "partner_id": partner.id, "phone": phone, "label": (post.get("label") or "").strip()[:30] or False,
        })
        return request.make_json_response({"ok": True, "phone": self._phone_row(row)})

    @http.route(["/api/care/profile/phones/<int:phone_id>/delete"], type="http", auth="user", website=True,
                methods=["POST"], csrf=False)
    def api_care_phone_delete(self, phone_id, **kw):
        refused = _not_json()
        if refused:
            return refused
        row = request.env["faizy.customer.phone"].sudo().search(
            [("id", "=", phone_id), ("partner_id", "=", self._customer().id)], limit=1)
        if not row:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        row.unlink()
        return request.make_json_response({"ok": True})

    @http.route(["/api/care/wish"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_wish(self, **kw):
        """Note something Faizy does not offer yet. A note for the team, never a request."""
        env = request.env
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        text = " ".join((post.get("wish") or "").split())[:self._WISH_MAX_CHARS]
        if len(text) < 3:
            return request.make_json_response({"ok": False, "errors": {"wish": "required"}}, status=400)
        if not env["faizy.api.throttle"].sudo().allow(
            "wish_day", str(env.user.partner_id.id), self._WISH_PER_DAY, 24 * 60
        ):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        source = post.get("source") if post.get("source") in ("assistant", "app") else "app"
        env["faizy.service.wish"].sudo().create({
            "name": text,
            "partner_id": self._customer().id,
            "asked_by_id": env.user.partner_id.id,
            "city": (post.get("city") or "").strip()[:60] or False,
            "source": source,
        })
        return request.make_json_response({"ok": True})

    @http.route(["/api/care/tour/seen"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_tour_seen(self, **kw):
        refused = _not_json()
        if refused:
            return refused
        request.env.user.partner_id.sudo().faizy_tour_seen = True
        return request.make_json_response({"ok": True})

    # ── Place search for the map pin (decision §57) ─────────────────────

    # Photon is OpenStreetMap's free search-as-you-type service. The app asks
    # this server, not Photon, so the customer's phone is never seen by a
    # third party and the provider can be changed without an app release.
    _GEO_SEARCH_URL = "https://photon.komoot.io/api/"
    _GEO_PER_HOUR = 120
    # West, south, east, north: Pakistan.
    _GEO_BBOX = "60.8,23.6,77.9,37.2"

    # POST, so the address being typed is not written into web server logs.
    @http.route(["/api/care/geo/search"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_geo_search(self, **kw):
        env = request.env
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        near_lat, near_lng = post.get("near_lat"), post.get("near_lng")
        query = " ".join(str(post.get("q") or "").split())[:80]
        if len(query) < 3:
            return request.make_json_response({"ok": True, "places": []})
        if not env["faizy.api.throttle"].sudo().allow("geo", str(env.user.id), self._GEO_PER_HOUR, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        params = {"q": query, "limit": 6, "lang": "en", "bbox": self._GEO_BBOX}
        try:
            lat, lng = float(near_lat), float(near_lng)
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                params.update(lat=lat, lon=lng)
        except (TypeError, ValueError):
            pass
        try:
            response = requests.get(
                self._GEO_SEARCH_URL, params=params, timeout=6,
                headers={"User-Agent": "Faizy/1.0 (https://myfaizy.com)"},
            )
            response.raise_for_status()
            features = response.json().get("features") or []
        except (requests.RequestException, ValueError, AttributeError) as error:
            _logger.warning("Faizy place search failed (%s)", type(error).__name__)
            return request.make_json_response({"ok": False, "error": "search_unavailable"}, status=502)
        places = []
        for feature in features:
            try:
                lng, lat = (float(v) for v in feature["geometry"]["coordinates"][:2])
                props = feature.get("properties") or {}
            except (KeyError, TypeError, ValueError):
                continue
            parts = [props.get(key) for key in ("street", "district", "city", "state")]
            name = props.get("name") or props.get("street") or props.get("district") or props.get("city")
            if not name:
                continue
            detail = ", ".join(dict.fromkeys(p for p in parts if p and p != name))
            places.append({"name": str(name)[:80], "detail": detail[:120], "latitude": lat, "longitude": lng})
        return request.make_json_response({"ok": True, "places": places})

    def _about_payload(self, me):
        Option = request.env["faizy.profile.option"].sudo()
        options = Option.search([("active", "=", True)])
        picked = (me.faizy_cares_for_ids | me.faizy_interest_ids).ids

        def group(question):
            return [
                {"id": o.id, "name": o.name, "icon": o.icon or None, "picked": o.id in picked}
                for o in options.filtered(lambda o: o.question == question)
            ]

        professions = me._fields["faizy_profession"].selection
        reward = int(request.env["ir.config_parameter"].sudo().get_param("faizy.profile_reward_credits", 2) or 0)
        if me.faizy_household_id:
            reward = 0  # family logins share the owner's credits; no reward of their own
        return {
            "progress": me.faizy_profile_progress,
            "answered": me._faizy_profile_answers(),
            "reward_credits": max(reward, 0),
            "rewarded": me.faizy_profile_rewarded,
            "country_code": me.country_id.code or None,
            "country": me.country_id.name or None,
            "city": me.faizy_live_city or None,
            "profession": me.faizy_profession or None,
            "professions": [{"code": code, "name": name} for code, name in professions],
            "has_property": me.faizy_has_property or None,
            "cares_for": group("cares_for"),
            "interests": group("interest"),
            "for_you": [
                {"id": s.id, "name": s.name, "description": s.description or None}
                for s in me._faizy_suggested_services()[:3]
            ],
            "places": [self._place_row(p) for p in me.faizy_place_ids],
            "dates": [self._date_row(d, me) for d in me._faizy_family_dates()],
        }

    # What Faizy can arrange for each kind of occasion: one tap from the
    # reminder to a request, already filled in. Only a service that is on.
    _DATE_SERVICE = {
        "birthday": "faizy_core.service_gift", "anniversary": "faizy_core.service_gift",
        "other": "faizy_core.service_gift", "remembrance": "faizy_core.service_grave_visit",
    }

    def _date_row(self, record, me):
        member = record.family_member_id
        service = request.env.ref(self._DATE_SERVICE[record.kind], raise_if_not_found=False)
        service = service.sudo() if service else None
        return {
            "arrange": {"id": service.id, "name": service.name} if service and service.active else None,
            "id": record.id, "kind": record.kind, "name": record.name,
            "date": fields.Date.to_string(record.date),
            "next_date": fields.Date.to_string(record.next_date) if record.next_date else None,
            "days_away": record.days_away,
            "family_member_id": member.id or None,
            "family_member": member.name or None,
            # The person who added it, or the account owner, may remove it.
            "can_remove": record.partner_id == me or not me.faizy_household_id,
        }

    @staticmethod
    def _place_row(place):
        pinned = place._has_pin()
        return {
            "id": place.id, "kind": place.kind, "name": place.name, "locality": place.locality or None,
            "city": place.city, "notes": place.notes or None,
            "latitude": place.latitude if pinned else None, "longitude": place.longitude if pinned else None,
        }

    @http.route(["/api/care/about"], type="http", auth="user", website=True, methods=["GET"], csrf=False)
    def api_care_about(self, **kw):
        return request.make_json_response(self._about_payload(request.env.user.partner_id.sudo()))

    @http.route(["/api/care/about"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_about_save(self, **kw):
        """Save any subset of the answers. Unknown keys are ignored; nothing is required."""
        env = request.env
        if not env["faizy.api.throttle"].sudo().allow("about", str(env.user.id), 40, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        me = env.user.partner_id.sudo()
        values, errors = {}, {}
        if "country_code" in post:
            country = env["res.country"].sudo().search(
                [("code", "=", (post.get("country_code") or "").strip().upper())], limit=1)
            if country:
                values["country_id"] = country.id
            else:
                errors["country_code"] = "invalid"
        if "city" in post:
            values["faizy_live_city"] = (post.get("city") or "").strip()[:60] or False
        if "profession" in post:
            profession = post.get("profession") or False
            if profession and profession not in dict(me._fields["faizy_profession"].selection):
                errors["profession"] = "invalid"
            values["faizy_profession"] = profession
        if "has_property" in post:
            answer = post.get("has_property")
            if answer not in ("yes", "no", None, False, ""):
                errors["has_property"] = "invalid"
            values["faizy_has_property"] = answer or False
        Option = env["faizy.profile.option"].sudo()
        for key, field, question in (
            ("cares_for", "faizy_cares_for_ids", "cares_for"), ("interests", "faizy_interest_ids", "interest"),
        ):
            if key not in post:
                continue
            ids = post.get(key)
            bad = not isinstance(ids, list) or len(ids) > self._ABOUT_MAX_PICKS
            if bad or any(not isinstance(i, int) for i in ids):
                errors[key] = "invalid"
                continue
            # Only real, active answers to that question; anything else is dropped.
            values[field] = [(6, 0, Option.search(
                [("id", "in", ids), ("question", "=", question), ("active", "=", True)]).ids)]
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        if values:
            me.write(values)
        earned = me._faizy_reward_profile()
        return request.make_json_response({"ok": True, "earned_credits": earned, "about": self._about_payload(me)})

    @http.route(["/api/care/about/places"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_about_place_add(self, **kw):
        """Save a place marked on the map: a grave, a property, a house."""
        env = request.env
        if not env["faizy.api.throttle"].sudo().allow("about_place", str(env.user.id), 20, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        me = env.user.partner_id.sudo()
        Place = env["faizy.customer.place"].sudo()
        if Place.search_count([("partner_id", "=", me.id)]) >= self._PLACES_MAX:
            return request.make_json_response({"ok": False, "error": "places_full"}, status=400)
        name = (post.get("name") or "").strip()[:80]
        kind = post.get("kind") or "other"
        errors = {}
        if not name:
            errors["name"] = "required"
        if kind not in dict(Place._fields["kind"].selection):
            errors["kind"] = "invalid"
        city = self._service_city(post.get("city") or "Karachi")
        if not city:
            errors["city"] = "not_served"
        values = {}
        lat, lng = post.get("latitude"), post.get("longitude")
        if lat is not None or lng is not None:
            try:
                lat, lng = float(lat), float(lng)
                if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
                    raise ValueError
                values.update(latitude=lat, longitude=lng)
            except (TypeError, ValueError):
                errors["location"] = "invalid"
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        place = Place.create(dict(
            values, partner_id=me.id, name=name, kind=kind, city=city,
            locality=(post.get("locality") or "").strip()[:120] or False,
            notes=(post.get("notes") or "").strip()[:500] or False,
        ))
        return request.make_json_response({"ok": True, "place": self._place_row(place)})

    @http.route(["/api/care/about/places/<int:place_id>/delete"], type="http", auth="user", website=True,
                methods=["POST"], csrf=False)
    def api_care_about_place_delete(self, place_id, **kw):
        refused = _not_json()
        if refused:
            return refused
        place = request.env["faizy.customer.place"].sudo().search(
            [("id", "=", place_id), ("partner_id", "=", request.env.user.partner_id.id)], limit=1)
        if not place:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        place.unlink()
        return request.make_json_response({"ok": True})

    # ── Special occasions (dates to remember) ────────────────────────────
    # A birthday, an anniversary, the day a loved one passed away. Shared by
    # the family: every login of the family sees them, and each phone reminds
    # its own owner (the app schedules the reminder on the phone itself).

    @http.route(["/api/care/dates"], type="http", auth="user", website=True, methods=["GET"], csrf=False)
    def api_care_dates(self, **kw):
        me = request.env.user.partner_id.sudo()
        return request.make_json_response({
            "dates": [self._date_row(d, me) for d in me._faizy_family_dates()],
            "max": self._DATES_MAX,
        })

    @http.route(["/api/care/about/dates"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_about_date_add(self, **kw):
        env = request.env
        if not env["faizy.api.throttle"].sudo().allow("about_date", str(env.user.id), 20, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        me = env.user.partner_id.sudo()
        Dates = env["faizy.customer.date"].sudo()
        if len(me._faizy_family_dates()) >= self._DATES_MAX:
            return request.make_json_response({"ok": False, "error": "dates_full"}, status=400)
        name = (post.get("name") or "").strip()[:80]
        kind = post.get("kind") or "other"
        errors = {}
        member = env["faizy.family.member"].sudo()
        if post.get("family_member_id"):
            try:
                member_id = int(post["family_member_id"])
            except (TypeError, ValueError):
                member_id = 0
            member = member.search(
                [("id", "=", member_id), ("partner_id", "=", me._faizy_customer().id)], limit=1)
            if not member:
                errors["family_member_id"] = "invalid"
            elif not name:
                name = member.name
        if not name:
            errors["name"] = "required"
        if kind not in dict(Dates._fields["kind"].selection):
            errors["kind"] = "invalid"
        try:
            day = fields.Date.to_date(post.get("date"))
        except (TypeError, ValueError):
            day = None
        if not day:
            errors["date"] = "invalid"
        if errors:
            return request.make_json_response({"ok": False, "errors": errors}, status=400)
        record = Dates.create({
            "partner_id": me.id, "name": name, "kind": kind, "date": day, "family_member_id": member.id or False})
        return request.make_json_response({"ok": True, "id": record.id, "date": self._date_row(record, me)})

    @http.route(["/api/care/about/dates/<int:date_id>/delete"], type="http", auth="user", website=True,
                methods=["POST"], csrf=False)
    def api_care_about_date_delete(self, date_id, **kw):
        refused = _not_json()
        if refused:
            return refused
        me = request.env.user.partner_id.sudo()
        record = me._faizy_family_dates().filtered(lambda d: d.id == date_id)
        if record and record.partner_id != me and me.faizy_household_id:
            # A family login removes only what it added; the owner may remove any.
            return request.make_json_response({"ok": False, "error": "date_not_yours"}, status=403)
        if not record:
            return request.make_json_response({"ok": False, "error": "not_found"}, status=404)
        record.unlink()
        return request.make_json_response({"ok": True})

    # ── Account deletion ─────────────────────────────────────────────────
    #
    # Google Play requires in-app deletion. The password is asked again so a
    # phone left unlocked cannot delete the account. The login is archived at
    # once (sessions stop working); personal data is then deleted by the
    # operations team within 30 days as the privacy policy says, keeping only
    # what accounting law requires. An activity on the customer makes sure it
    # is not forgotten.

    @http.route(["/api/care/account/delete"], type="http", auth="user", website=True, methods=["POST"], csrf=False)
    def api_care_account_delete(self, **kw):
        env = request.env
        user = env.user
        if not env["faizy.api.throttle"].sudo().allow("account_delete", str(user.id), 5, 60):
            return request.make_json_response({"ok": False, "error": "too_many_attempts"}, status=429)
        if not user._is_portal():
            # Staff accounts are not closed from the customer app.
            return request.make_json_response({"ok": False, "error": "not_allowed"}, status=403)
        refused = _not_json()
        if refused:
            return refused
        password = (request.get_json_data() or {}).get("password") or ""
        try:
            user._check_credentials({"type": "password", "password": password}, {"interactive": True})
        except AccessDenied:
            return request.make_json_response({"ok": False, "errors": {"password": "wrong"}}, status=400)

        partner = user.partner_id.sudo()
        if partner.faizy_household_id:
            # A family login closes only itself. The family, plan and orders
            # belong to the account owner and stay.
            owner = partner.faizy_household_id
            env["faizy.family.member"].sudo().search(
                [("app_partner_id", "=", partner.id)]
            ).write({"app_partner_id": False, "app_invited_on": False, "email": False})
            owner.message_post(body=env._(
                "%s closed their family sign-in from the mobile app. The family account is unchanged.",
                partner.name,
            ))
            partner.write({"faizy_household_id": False})
            user.with_user(SUPERUSER_ID).sudo().write({"active": False})
            request.session.logout(keep_db=True)
            return request.make_json_response({"ok": True})
        partner.message_post(body=env._(
            "The customer deleted their account from the mobile app. Login archived. "
            "Delete personal and family data within 30 days; keep invoices and the wallet ledger."
        ))
        admin = env.ref("base.user_admin", raise_if_not_found=False)
        if admin:
            partner.activity_schedule(
                "mail.mail_activity_data_todo",
                date_deadline=fields.Date.add(fields.Date.today(), days=30),
                summary=env._("Delete customer data (app account deletion)"),
                user_id=admin.id,
            )
        # Odoo refuses to deactivate the user who is making the request, so the
        # superuser does it on their behalf.
        user.with_user(SUPERUSER_ID).sudo().write({"active": False})
        request.session.logout(keep_db=True)
        return request.make_json_response({"ok": True})

    # ── Family members ────────────────────────────────────────────────────
    #
    # A customer adds the people they care for themselves. The member is always
    # written on the caller's own partner (never an id from the body), with
    # sudo() because portal users have read-only access to members; the record
    # rule still limits what they can read back. Capped and rate limited so a
    # stolen session cannot flood the family list.

    # Where Faizy works today. System parameter `faizy.service_cities`, comma
    # separated; unset means Karachi only (Umer, 29 Nov 2026). The app shows
    # only these and the server refuses any other city, from the app or not.
    _CITIES_PARAM = "faizy.service_cities"

    def _service_cities(self):
        value = request.env["ir.config_parameter"].sudo().get_param(self._CITIES_PARAM) or "Karachi"
        return [c.strip() for c in value.split(",") if c.strip()] or ["Karachi"]

    def _cities_soon(self):
        """Cities announced but not served yet. Shown, never bookable."""
        value = request.env["ir.config_parameter"].sudo().get_param("faizy.coming_soon_cities")
        if value is None or value is False:
            value = "Lahore, Islamabad"
        served = {c.lower() for c in self._service_cities()}
        return [c.strip() for c in value.split(",") if c.strip() and c.strip().lower() not in served]

    def _service_city(self, city):
        """The canonical spelling of `city` if Faizy serves it, else None."""
        wanted = (city or "").strip().lower()
        return next((c for c in self._service_cities() if c.lower() == wanted), None)

    _FAMILY_MAX = 20
    _FAMILY_PER_HOUR = 15
    # Optional care needs asked when a member is added. Health information:
    # stored only in medical_notes (readable by Operations alone), never sent
    # back by any API route, and only with the customer's confirmation that
    # the member agreed to share it.
    _CARE_NEEDS = {
        "lives_alone": "Lives alone",
        "mobility": "Needs help walking",
        "medicines": "Takes regular medicines",
        "hospital_visits": "Regular hospital or doctor visits",
        "memory": "Memory problems",
        "companionship": "Needs company / social visits",
    }

    _FAMILY_RELATIONSHIPS = {
        "self", "mother", "father", "sibling", "child", "grandparent", "spouse", "other",
    }

    @http.route(
        ["/api/care/family"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_family_add(self, **kw):
        env = request.env
        partner = self._customer()
        if not env["faizy.api.throttle"].sudo().allow(
            "family_add", str(env.user.id), self._FAMILY_PER_HOUR, 60
        ):
            return request.make_json_response(
                {"ok": False, "error": "too_many_attempts"}, status=429
            )
        Member = env["faizy.family.member"].sudo()
        if Member.search_count([("partner_id", "=", partner.id)]) >= self._FAMILY_MAX:
            return request.make_json_response(
                {"ok": False, "error": "family_full"}, status=400
            )

        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}
        name = (post.get("name") or "").strip()[:80]
        relationship = (post.get("relationship") or "").strip()
        city = (post.get("city") or "").strip()[:60]
        phone_raw = (post.get("phone") or "").strip()

        errors = {}
        if not name:
            errors["name"] = "required"
        if relationship not in self._FAMILY_RELATIONSHIPS:
            errors["relationship"] = "required"
        if not city:
            errors["city"] = "required"
        elif not self._service_city(city):
            errors["city"] = "not_served"
        else:
            city = self._service_city(city)
        phone = False
        if phone_raw:
            phone = normalize_phone(phone_raw, default_dial="92")
            if not phone:
                errors["phone"] = "invalid"
            elif not env["res.partner"]._faizy_phone_free(phone, partner):
                errors["phone"] = "taken"
        values = {}
        needs = post.get("care_needs") or []
        notes = (post.get("care_notes") or "").strip()[:500]
        if not isinstance(needs, list) or any(n not in self._CARE_NEEDS for n in needs):
            errors["care_needs"] = "invalid"
        elif needs or notes:
            if post.get("care_consent") is not True:
                errors["care_consent"] = "required"
            else:
                lines = [self._CARE_NEEDS[n] for n in needs]
                if notes:
                    lines.append(notes)
                values["medical_notes"] = "From the customer (app): " + "; ".join(lines)
        lat, lng = post.get("latitude"), post.get("longitude")
        if lat is not None or lng is not None:
            try:
                lat, lng = float(lat), float(lng)
            except (TypeError, ValueError):
                errors["location"] = "invalid"
            else:
                if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
                    errors["location"] = "invalid"
                else:
                    values.update(latitude=lat, longitude=lng)
        if errors:
            return request.make_json_response(
                {"ok": False, "errors": errors}, status=400
            )

        member = Member.create(dict(
            values,
            partner_id=partner.id,
            name=name,
            relationship=relationship,
            city=city,
            phone=phone,
        ))
        member.message_post(body=env._("Added by the customer from the mobile app."))
        invited = None
        invite_email = (post.get("email") or "").strip().lower()
        if invite_email and env.user.partner_id == partner and self._valid_email(invite_email):
            # Optional: give this person their own sign-in. The member is saved
            # either way; `invited` tells the app whether the invitation went.
            invited = self._invite_family_member(member, invite_email) is None
        return request.make_json_response(
            {"ok": True, "member": _family_member(member.with_env(env)), "invited": invited}
        )

    @http.route(
        ["/api/care/request/options"],
        type="http", auth="user", website=True, csrf=False,
    )
    def api_care_request_options(self, **kw):
        partner = self._customer()
        family = request.env["faizy.family.member"].search(
            [("partner_id", "=", partner.id)]
        )
        return request.make_json_response({
            "needs_plan": self._needs_plan(partner),
            "categories": _catalog(),
            "family": [_family_member(m) for m in family],
            "cities": self._service_cities(),
            "cities_soon": self._cities_soon(),
            "wa_new_task": whatsapp_url(WA_NEW_TASK),
            "delivery": request.env["faizy.order"]._faizy_delivery_options(),
        })

    @http.route(["/api/care/schedules"], type="http", auth="user", website=True, methods=["GET"], csrf=False)
    def api_care_schedules(self, **kw):
        """The customer's repeating care: what they asked to repeat and what
        operations have confirmed. A repeat only runs once confirmed."""
        partner = self._customer()
        orders = request.env["faizy.order"].search([
            ("partner_id", "=", partner.id), ("state", "!=", "cancelled"),
            ("parent_order_id", "=", False),
            "|", ("repeat_wish", "!=", False), ("is_recurring", "=", True),
        ], limit=100)
        return request.make_json_response({"schedules": [
            {
                "id": order.id,
                "title": order.title,
                "service": order.service_id.name or None,
                "family_member": order.family_member_id.name or None,
                "place": order.pickup_name or None,
                "repeat": (order.recurrence_type if order.is_recurring else order.repeat_wish) or None,
                "status": "active" if order.is_recurring and order.recurrence_next_date else "pending",
                "next_date": (
                    order.recurrence_next_date.isoformat()
                    if order.is_recurring and order.recurrence_next_date else None
                ),
            }
            for order in orders
        ]})

    @http.route(
        ["/api/care/places"],
        type="http", auth="user", website=True, methods=["GET"], csrf=False,
    )
    def api_care_places(self, **kw):
        """Places a customer can ask Faizy to buy from, grouped by service.

        Name, area and what the place is known for; a pin only where staff
        have set one. Nothing here is a price or a promise.
        """
        places = request.env["faizy.place"].sudo().search(
            [("published", "=", True), ("service_id.active", "=", True),
             ("city", "in", self._service_cities()), ("source", "=", "team")],
            order="sequence, name", limit=300,
        )
        groups = []
        for service in places.mapped("service_id").sorted(lambda s: (s.sequence, s.id)):
            groups.append({
                "service": {
                    "id": service.id,
                    "name": service.name,
                    "description": service.description or None,
                },
                "places": [
                    {
                        "id": place.id,
                        "name": place.name,
                        "area": place.area or None,
                        "city": place.city,
                        "speciality": place.speciality or None,
                        "occasions": place.collection_ids._shown_today().mapped("code"),
                        "opening_hours": place.opening_hours or None,
                        "image_url": "/api/care/places/%s/image" % place.id if place.image else None,
                        "latitude": place.latitude if place._has_pin() else None,
                        "longitude": place.longitude if place._has_pin() else None,
                    }
                    for place in places.filtered(lambda p: p.service_id == service)
                ],
            })
        occasions = request.env["faizy.place.collection"].sudo().search(
            [("place_ids", "in", places.ids)])._shown_today()
        return request.make_json_response({
            "groups": groups,
            "occasions": [
                {"code": o.code, "name": o.name, "icon": o.icon or None} for o in occasions
            ],
            "cities": self._service_cities(),
            "cities_soon": self._cities_soon(),
        })

    @http.route(
        ["/api/care/places/<int:place_id>/image"],
        type="http", auth="user", website=True, methods=["GET"],
    )
    def api_care_place_image(self, place_id, **kw):
        place = request.env["faizy.place"].sudo().search(
            [("id", "=", place_id), ("published", "=", True)], limit=1)
        if not place or not place.image:
            return request.not_found()
        return request.env["ir.binary"]._get_image_stream_from(place, "image").get_response()

    @http.route(
        ["/api/care/request"],
        type="http", auth="user", website=True, methods=["POST"], csrf=False,
    )
    def api_care_request_submit(self, **kw):
        """Create an order from a JSON body.

        Body shape mirrors the web form's POST fields exactly — service_id,
        family_member_id, city, street, scheduled_date (YYYY-MM-DD),
        description, urgent, privacy_mode — because `_create_care_request`
        is the same function the web form calls and expects the same keys.
        """
        partner = self._customer()
        refused = _not_json()
        if refused:
            return refused
        post = request.get_json_data() or {}

        if self._needs_plan(partner):
            return request.make_json_response(
                {"ok": False, "needs_plan": True}, status=402
            )

        city = self._service_city(post.get("city"))
        if not city:
            return request.make_json_response(
                {"ok": False, "errors": {"city": "not_served"}}, status=400
            )
        # Only an app that knows the delivery rule says so (decision §76).
        post = dict(post, city=city, _legacy_client=not post.get("delivery_aware"))
        order, errors = self._create_care_request(partner, post)
        if errors:
            return request.make_json_response(
                {"ok": False, "errors": errors}, status=400
            )

        return request.make_json_response({"ok": True, "order": _order_summary(order)})
