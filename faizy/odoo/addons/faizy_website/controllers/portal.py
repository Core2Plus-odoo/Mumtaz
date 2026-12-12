import uuid
from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import fields, http
from odoo.addons.portal.controllers.portal import CustomerPortal
from odoo.exceptions import AccessError, MissingError
from odoo.http import request

from .main import whatsapp_url

# WhatsApp openers, each naming the customer's intent so the first message is
# already a sentence. Account changes still leave for WhatsApp — the portal
# does not edit family or plans — but requesting care no longer does.
WA_ADD_MEMBER = "Assalam o Alaikum! I'd like to add a family member to my Faizy account."
WA_CHANGE_PLAN = "Assalam o Alaikum! I'd like to change my Faizy plan."
WA_NEW_TASK = "Assalam o Alaikum! I'd like to ask for help with something."

# A customer with this many unfinished orders is either in trouble or is a
# script. Refused with a message naming the number rather than silently
# dropped, and deliberately high enough that a real family never meets it.
MAX_OPEN_ORDERS = 15

# Why a delivery slot was refused, in the words the customer reads.
DELIVERY_ERRORS = {
    "delivery_date_required": "Choose a delivery day. Deliveries are scheduled from the next day.",
    "delivery_too_soon": "That day is too soon. Deliveries are scheduled from the next day, and orders after the cut-off go to the day after.",
    "delivery_too_far": "That day is too far ahead. Choose a nearer day.",
    "delivery_window_required": "Choose a delivery time: 10am to 3pm or 3pm to 9pm.",
}


class FaizyCustomerPortal(CustomerPortal):
    """The customer's own view of their account.

    Reads go through the normal portal machinery so the record rules in
    faizy_core apply — a customer sees their own family and orders and nothing
    else. Nothing here uses sudo() on customer data; that would bypass exactly
    the protection this needs.
    """

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        partner = self._customer()

        if "faizy_order_count" in counters:
            values["faizy_order_count"] = request.env["faizy.order"].search_count(
                [("partner_id", "=", partner.id)]
            )
        if "faizy_family_count" in counters:
            values["faizy_family_count"] = request.env[
                "faizy.family.member"
            ].search_count([("partner_id", "=", partner.id)])
        return values

    @http.route(["/care"], type="http", auth="user", website=True)
    def portal_care_home(self, **kw):
        """One screen answering "how is my family, and what have I got left?"."""
        partner = self._customer()
        subscription = partner.faizy_subscription_id

        orders = request.env["faizy.order"]
        family = request.env["faizy.family.member"].search(
            [("partner_id", "=", partner.id)]
        )
        return request.render(
            "faizy_website.portal_care_home",
            {
                "page_name": "faizy_care",
                "partner": partner,
                # Split here rather than in the template: QWeb expressions
                # should not be calling string methods, and a partner with a
                # one-word name still has to greet correctly.
                "first_name": (partner.name or "").split(" ")[0],
                "subscription": subscription,
                "family": family,
                "family_count": len(family),
                "recent_orders": orders.search(
                    [("partner_id", "=", partner.id)], limit=5
                ),
                "order_count": orders.search_count(
                    [("partner_id", "=", partner.id)]
                ),
                "open_count": orders.search_count(
                    [
                        ("partner_id", "=", partner.id),
                        ("state", "not in", ("completed", "cancelled")),
                    ]
                ),
                # None when the company phone is unset — every template that
                # uses these guards on t-if, so the link disappears rather
                # than rendering href="None".
                "wa_add_member": whatsapp_url(WA_ADD_MEMBER),
                "wa_change_plan": whatsapp_url(WA_CHANGE_PLAN),
                "wa_new_task": whatsapp_url(WA_NEW_TASK),
            },
        )

    @http.route(["/care/orders", "/care/orders/page/<int:page>"],
                type="http", auth="user", website=True)
    def portal_faizy_orders(self, page=1, **kw):
        partner = self._customer()
        Order = request.env["faizy.order"]
        domain = [("partner_id", "=", partner.id)]

        total = Order.search_count(domain)
        pager = request.website.pager(
            url="/care/orders",
            total=total,
            page=page,
            step=self._items_per_page,
        )
        orders = Order.search(
            domain, limit=self._items_per_page, offset=pager["offset"]
        )
        return request.render(
            "faizy_website.portal_orders",
            {
                "page_name": "faizy_orders",
                "orders": orders,
                "pager": pager,
                "order_count": total,
                "wa_new_task": whatsapp_url(WA_NEW_TASK),
            },
        )

    @http.route(["/care/orders/<int:order_id>"], type="http", auth="user", website=True)
    def portal_faizy_order_detail(self, order_id, **kw):
        try:
            order = request.env["faizy.order"].browse(order_id)
            # Forces the record rule to run — a foreign id raises rather than
            # rendering someone else's family details.
            order.check_access("read")
            order.read(["name"])
        except (AccessError, MissingError):
            return request.redirect("/care")

        return request.render(
            "faizy_website.portal_order_detail",
            {
                "page_name": "faizy_orders",
                "order": order,
                # The customer is entitled to know who is coming; they are not
                # entitled to the roster. faizy.worker carries cnic, phone,
                # email and base_rate, so there is no portal ACL on it — this
                # reads the single field the page needs, as superuser, rather
                # than opening the model. `order.worker_id` is a field on
                # faizy.order and costs no read of faizy.worker by itself.
                "worker_name": order.worker_id.sudo().name,
                # Set by the redirect after a request is filed, so the customer
                # lands on a page that confirms it rather than one that merely
                # happens to contain it.
                "just_created": bool(kw.get("new")),
                # The tab bar renders on this page too, and its WhatsApp tab
                # guards on this being present.
                "wa_new_task": whatsapp_url(WA_NEW_TASK),
            },
        )

    # ── Where a customer lands ───────────────────────────────────────────

    @http.route(["/my", "/my/home"], type="http", auth="user", website=True)
    def home(self, **kw):
        """Send customers to their own app, not Odoo's account console.

        `/my` is Odoo's: Your Invoices, Addresses, Connection & Security. It is
        the right page for a supplier logging into an ERP and the wrong first
        thing to show someone checking on their mother. Staff still get it —
        they are the ones who occasionally need it.
        """
        if request.env.user.has_group("base.group_portal"):
            return request.redirect("/care")
        return super().home(**kw)

    # Old links, bookmarks and anything already sent over WhatsApp.
    @http.route(["/my/care"], type="http", auth="user", website=True)
    def legacy_care(self, **kw):
        return request.redirect("/care")

    @http.route(["/my/care/request"], type="http", auth="user", website=True)
    def legacy_request(self, **kw):
        return request.redirect("/care/request")

    @http.route(["/my/orders"], type="http", auth="user", website=True)
    def legacy_orders(self, **kw):
        return request.redirect("/care/orders")

    @http.route(["/my/orders/<int:order_id>"], type="http", auth="user", website=True)
    def legacy_order_detail(self, order_id, **kw):
        return request.redirect("/care/orders/%s" % order_id)

    # ── Requesting care ──────────────────────────────────────────────────

    @staticmethod
    def _customer():
        """The customer the signed-in person acts for.

        A family login (decision §45) reads and files everything against the
        account owner's partner; everyone else is their own customer.
        """
        return request.env.user.partner_id._faizy_customer()

    @staticmethod
    def _needs_plan(partner):
        """True when this customer cannot have another booking confirmed.

        Mirrors `faizy.order.action_confirm`, which refuses to meter an
        activity for a customer with no free grant left and no live
        subscription. That refusal lands on ops in the backend; without this,
        the customer files a request that can never be confirmed and waits for
        an answer nobody can give. `faizy_subscription_id` already excludes
        draft, so an unstarted subscription correctly does not count.
        """
        return (
            partner.faizy_free_activities <= 0
            and not partner.faizy_subscription_id
        )

    def _member_rows(self, family):
        """Each family member with a one-line status derived from their orders.

        Derived, never stored: a status somebody has to remember to update is
        wrong the first week nobody updates it. Everything here comes from
        orders the customer can already see —

          * a repeating order with its next occurrence near → what is coming up
          * otherwise the last completed order → when we last helped

        Returns dicts rather than records so the template does no arithmetic.
        """
        Order = request.env["faizy.order"]
        today = fields.Date.context_today(request.env.user)
        rows = []

        for member in family:
            hint, tone = None, "quiet"

            upcoming = Order.search(
                [
                    ("family_member_id", "=", member.id),
                    ("is_recurring", "=", True),
                    ("recurrence_next_date", "!=", False),
                    ("state", "!=", "cancelled"),
                ],
                order="recurrence_next_date asc",
                limit=1,
            )
            if upcoming and upcoming.recurrence_next_date:
                days = (upcoming.recurrence_next_date - today).days
                if days <= 14:
                    when = (
                        "today" if days <= 0
                        else "tomorrow" if days == 1
                        else "in %s days" % days
                    )
                    hint = "%s %s" % (upcoming.service_id.name or "Care", when)
                    tone = "due" if days <= 2 else "soon"

            if not hint:
                last = Order.search(
                    [("family_member_id", "=", member.id),
                     ("state", "=", "completed")],
                    order="date_completed desc",
                    limit=1,
                )
                if last and last.date_completed:
                    days = (today - last.date_completed.date()).days
                    hint = (
                        "Helped today" if days <= 0
                        else "Helped yesterday" if days == 1
                        else "Helped %s days ago" % days
                    )

            rows.append({"member": member, "hint": hint, "tone": tone})
        return rows

    def _request_values(self, post=None, errors=None):
        partner = self._customer()
        post = post or {}
        family = request.env["faizy.family.member"].search(
            [("partner_id", "=", partner.id)]
        )
        return {
            "page_name": "faizy_request",
            "partner": partner,
            "categories": request.env["faizy.service.category"]
            .sudo()
            .search([], order="sequence"),
            "family": family,
            "member_rows": self._member_rows(family),
            "post": post,
            "errors": errors or {},
            "needs_plan": self._needs_plan(partner),
            "wa_new_task": whatsapp_url(WA_NEW_TASK),
            # One token per form view, kept across a re-render after an error,
            # so submitting twice files one request. See _find_duplicate_request.
            "client_request_id": post.get("client_request_id") or uuid.uuid4().hex,
        }

    @http.route(["/care/request"], type="http", auth="user", website=True)
    def portal_request_form(self, **kw):
        """The form a customer fills in to ask for something.

        Until now the only way to ask for care was to leave the site for
        WhatsApp. That is the right channel for a conversation and the wrong
        one for "collect Ammi's prescription from the usual pharmacy" — which
        is a form with four fields, and which nobody has to be awake to
        receive.
        """
        return request.render(
            "faizy_website.portal_request_form", self._request_values(kw)
        )

    def _create_care_request(self, partner, post):
        """Validate and create a care request. Returns (order_or_None, errors).

        Shared by the web form and the JSON API used by the mobile app, so the
        two can never come to validate a booking differently — MAX_OPEN_ORDERS,
        the field checks and the create call are one function, not a pair
        maintained by hand in parallel. `_needs_plan` is checked by each
        caller before this runs, not inside it: whether to show a gate instead
        of a form is a presentation choice the two callers make differently,
        not a validation error this shares.

        `sudo()` on the create, deliberately, and every field that decides who
        this belongs to is taken from `partner`/the session rather than the
        posted data:

          * `partner_id` is the caller's own partner, never posted.
          * `family_member_id` is re-read from that partner's own family, so
            posting somebody else's id selects nothing rather than filing an
            order against a stranger's mother.
          * `service_id` must be an active catalogue service.

        The alternative — granting `base.group_portal` create rights on
        faizy.order — would let a portal user set `purchase_value`,
        `service_fee` and `state` over RPC, which is the hole that was just
        closed on the write side. One audited function is a smaller surface
        than a permission.
        """
        errors = {}

        # Before any validation: a retry must get the order it already made, not
        # an "open tasks" error caused by that very order.
        request_id = (post.get("client_request_id") or "").strip()[:64]
        duplicate = self._find_duplicate_request(partner, post, request_id)
        if duplicate:
            return duplicate, {}

        service = (
            request.env["faizy.service"]
            .sudo()
            .search([("id", "=", int(post.get("service_id") or 0)),
                     ("active", "=", True)], limit=1)
        )
        if not service:
            errors["service_id"] = "Choose what you need help with."

        member = request.env["faizy.family.member"]
        if post.get("family_member_id"):
            member = member.search(
                [("id", "=", int(post["family_member_id"])),
                 ("partner_id", "=", partner.id)],
                limit=1,
            )
            if not member:
                errors["family_member_id"] = "Choose someone from your family."

        city = (post.get("city") or "").strip()
        if not city:
            errors["city"] = "Tell us which city, so we send someone close by."

        # "Order from this shop": only a place the app is allowed to show.
        place = request.env["faizy.place"]
        if post.get("place_id"):
            try:
                place_id = int(post["place_id"])
            except (TypeError, ValueError):
                place_id = 0
            place = place.sudo().search(
                [("id", "=", place_id), ("published", "=", True)], limit=1)
            if not place:
                errors["place_id"] = "That place is not available."

        # An optional map pin. Both numbers or neither; anything else is a
        # client bug, reported rather than silently dropped.
        pin = None
        lat, lng = post.get("latitude"), post.get("longitude")
        if lat not in (None, "") or lng not in (None, ""):
            try:
                pin = (float(lat), float(lng))
            except (TypeError, ValueError):
                pin = None
            if not pin or not (-90 <= pin[0] <= 90 and -180 <= pin[1] <= 180) or pin == (0.0, 0.0):
                errors["location"] = "That map pin is not a real place."
                pin = None
        if not pin and member and (member.latitude or member.longitude):
            pin = (member.latitude, member.longitude)

        # A date in the past is a typo, not a request. Anything unparseable is
        # dropped rather than guessed at.
        preferred = False
        raw_date = (post.get("scheduled_date") or "").strip()
        if raw_date:
            try:
                preferred = fields.Date.to_date(raw_date)
            except ValueError:
                errors["scheduled_date"] = "That date did not look right."
            else:
                if preferred < fields.Date.context_today(request.env.user):
                    errors["scheduled_date"] = "Choose today or a day after it."
                    preferred = False

        # Anything a rider goes out for is booked for a day and a window, from
        # the next day, so a day's stops can be planned as one route (decision
        # §76). Urgent delivery is only ever a request: a person accepts it.
        Order = request.env["faizy.order"]
        delivery = bool(service and service.needs_delivery)
        window = (post.get("delivery_window") or "").strip() or False
        urgent_delivery = delivery and bool(post.get("urgent_delivery") or post.get("urgent"))
        # An app installed before this rule sends no window and cannot be made
        # to. Its delivery is taken for the earliest day and the office agrees
        # the time with the customer, rather than refusing a paying customer.
        legacy_slot = False
        if delivery and not urgent_delivery and "scheduled_date" not in errors:
            slot_errors = Order._faizy_check_delivery_slot(preferred, window)
            if slot_errors and post.get("_legacy_client"):
                legacy_slot = True
                earliest = Order._faizy_earliest_delivery_date()
                if not preferred or preferred < earliest or preferred > Order._faizy_latest_delivery_date():
                    preferred = earliest
                window = window if window in dict(Order._fields["delivery_window"].selection) else False
            else:
                for key, reason in slot_errors.items():
                    errors[key] = DELIVERY_ERRORS[reason]

        open_orders = request.env["faizy.order"].search_count(
            [("partner_id", "=", partner.id),
             ("state", "not in", ("completed", "cancelled"))]
        )
        if open_orders >= MAX_OPEN_ORDERS:
            errors["__all__"] = (
                "You already have %s care tasks open. We will finish those "
                "first — message us on WhatsApp if something is urgent."
                % open_orders
            )

        if errors:
            return None, errors

        values = {
            "title": service.name,
            "description": (post.get("description") or "").strip(),
            "partner_id": partner.id,
            # Who in the family asked, when it was not the account owner.
            "requested_by_id": (
                request.env.user.partner_id.id
                if request.env.user.partner_id != partner else False
            ),
            "family_member_id": member.id or False,
            "service_id": service.id,
            "city": city,
            "street": (post.get("street") or "").strip(),
            "latitude": pin[0] if pin else 0.0,
            "longitude": pin[1] if pin else 0.0,
            "priority": "1" if post.get("urgent") else "0",
            # The member's name, phone and notes are withheld from the
            # assigned Faizy. Not the same thing as hiding the cost
            # from the family, which nothing implements yet.
            "privacy_mode": bool(post.get("privacy_mode")),
            # What the customer would like, not an agreed slot — the
            # order stays pending until ops confirms it.
            "scheduled_date": preferred or False,
            # Never trusted from the form: a customer cannot file an
            # order that is already assigned, already completed, or
            # carries a purchase value.
            "state": "pending",
            "client_request_id": request_id or False,
        }
        if urgent_delivery:
            values.update({"priority": "1", "urgent_delivery": "requested", "scheduled_date": False})
        elif delivery:
            values.update({
                "priority": "0",
                "delivery_window": window,
                "scheduled_date": Order._faizy_delivery_datetime(preferred, window),
            })
        if place:
            values.update(place._pickup_values())
        if post.get("video_call"):
            values["wants_video_call"] = True
        if post.get("repeat") in ("weekly", "monthly"):
            values["repeat_wish"] = post["repeat"]
        try:
            # A savepoint, so losing a race to the unique constraint rolls back
            # only this insert and the request can return the winner.
            with request.env.cr.savepoint():
                order = request.env["faizy.order"].sudo().create(values)
        except IntegrityError:
            order = self._find_duplicate_request(partner, post, request_id)
            if not order:
                raise
        if legacy_slot:
            order.message_post(body=(
                "Placed from an older app that cannot choose a delivery time. "
                "The day is the earliest one: agree the time window with the customer."
            ))
        # "Save this pin for Abbu": the member was re-read from the caller's
        # own family above, so this cannot move a stranger's pin.
        if pin and member and post.get("save_location"):
            member.sudo().write({"latitude": pin[0], "longitude": pin[1]})
        return order, {}

    def _find_duplicate_request(self, partner, post, request_id):
        """The order this submission already created, if any.

        With a request id the match is exact. Without one (a page loaded before
        this existed, or a client that does not send it) the same customer
        sending the same service, city and description within a minute is a
        double tap, not two errands.
        """
        Order = request.env["faizy.order"].sudo()
        if request_id:
            return Order.search(
                [("partner_id", "=", partner.id), ("client_request_id", "=", request_id)],
                limit=1,
            )
        try:
            service_id = int(post.get("service_id") or 0)
        except (TypeError, ValueError):
            return Order.browse()
        if not service_id:
            return Order.browse()
        since = fields.Datetime.now() - timedelta(seconds=60)
        return Order.search(
            [
                ("partner_id", "=", partner.id),
                ("service_id", "=", service_id),
                ("city", "=", (post.get("city") or "").strip()),
                ("description", "=", (post.get("description") or "").strip() or False),
                ("state", "=", "pending"),
                ("client_request_id", "=", False),
                ("create_date", ">=", since),
            ],
            limit=1,
        )

    @http.route(
        ["/care/request/submit"],
        type="http",
        auth="user",
        website=True,
        methods=["POST"],
    )
    def portal_request_submit(self, **post):
        """Create the order, or re-render the form saying what was wrong."""
        partner = self._customer()

        if self._needs_plan(partner):
            # Checked again here, not only on the GET: a form can be posted
            # without ever loading the page it came from.
            return request.render(
                "faizy_website.portal_request_form", self._request_values(post)
            )

        order, errors = self._create_care_request(partner, post)
        if errors:
            values = self._request_values(post, errors)
            return request.render("faizy_website.portal_request_form", values)

        return request.redirect("/care/orders/%s?new=1" % order.id)
