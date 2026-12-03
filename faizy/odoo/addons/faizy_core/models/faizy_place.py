from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class FaizyPlaceCollection(models.Model):
    """A reason to shop: Eid, winter, a wedding, a birthday. Places carry any
    number of these, and the app lets the customer browse by them."""

    _name = "faizy.place.collection"
    _description = "Faizy Shopping Occasion"
    _order = "sequence, name"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    icon = fields.Char(help="Ionicons name used by the app.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    place_ids = fields.Many2many("faizy.place", string="Places")
    # Seasonal occasions (Eid, winter) are switched on when the season comes,
    # or given dates so they appear and disappear on their own.
    published = fields.Boolean(string="Show in the app", default=True)
    show_from = fields.Date(help="Optional. First day the app shows this occasion.")
    show_until = fields.Date(help="Optional. Last day the app shows this occasion.")

    def _shown_today(self):
        today = fields.Date.context_today(self)
        return self.filtered(
            lambda c: c.active and c.published
            and (not c.show_from or c.show_from <= today)
            and (not c.show_until or c.show_until >= today)
        )

    _code_unique = models.Constraint("unique(code)", "Occasion codes must be unique.")


class FaizyPlace(models.Model):
    """A shop or market the customer can ask Faizy to buy from.

    A directory entry, not a partnership: Faizy buys there on the customer's
    behalf like any walk-in buyer. Only the name, the area and what the place
    is known for are kept. The pin is optional and set by staff; with it the
    route planner knows where the pick-up is.
    """

    _name = "faizy.place"
    _description = "Faizy Place to Order From"
    _inherit = ["faizy.geo.mixin"]
    _order = "sequence, name"

    name = fields.Char(required=True)
    service_id = fields.Many2one(
        "faizy.service", string="Shown under", required=True, index=True, ondelete="restrict",
        help="The service a customer books when ordering from this place.",
    )
    area = fields.Char(help="Neighbourhood, as people in the city say it.")
    city = fields.Char(required=True, default="Karachi", index=True)
    speciality = fields.Char(string="Known for")
    collection_ids = fields.Many2many("faizy.place.collection", string="Good for")
    # Shown in the app. Staff fill these in: an image Faizy has the right to
    # use (the shop's own logo or photo, with its agreement) and the hours the
    # shop confirmed. Empty means the app shows neither.
    image = fields.Image(max_width=512, max_height=512)
    opening_hours = fields.Char(help="As the shop told us, e.g. Daily 3 pm to midnight.")
    # For staff only; never sent to the app.
    phone = fields.Char(help="The number operations call to check stock or place the order.")
    contact_name = fields.Char(string="Ask for")
    vendor_id = fields.Many2one(
        "res.partner", string="Vendor record", domain=[("is_faizy_vendor", "=", True)],
        help="Set once this place is an approved Faizy vendor with agreed terms.",
    )
    sequence = fields.Integer(default=10)
    published = fields.Boolean(
        string="Show in the app", default=True,
        help="Off: staff can still pick it on an order, customers do not see it.",
    )
    active = fields.Boolean(default=True)
    order_count = fields.Integer(compute="_compute_order_count")

    _name_area_unique = models.Constraint(
        "unique(name, area, city)", "That place is already listed."
    )

    def _compute_order_count(self):
        counts = dict(self.env["faizy.order"]._read_group(
            [("place_id", "in", self.ids)], ["place_id"], ["__count"]))
        for place in self:
            place.order_count = counts.get(place, 0)

    @api.depends("name", "area")
    def _compute_display_name(self):
        for place in self:
            place.display_name = "%s, %s" % (place.name, place.area) if place.area else place.name

    def _pickup_values(self):
        """What an order copies from the place it is to be bought at."""
        self.ensure_one()
        return {
            "place_id": self.id,
            "pickup_name": self.display_name,
            "pickup_latitude": self.latitude,
            "pickup_longitude": self.longitude,
        }


class FaizyOrder(models.Model):
    _inherit = "faizy.order"

    place_id = fields.Many2one(
        "faizy.place", string="Order from", index=True, ondelete="set null", tracking=True,
    )

    # "Call me on video from the shop so I can choose." A wish recorded for
    # the team; the call itself is made by a person on WhatsApp.
    wants_video_call = fields.Boolean(string="Video call from the shop", tracking=True)

    contact_ids = fields.One2many("faizy.vendor.contact", "order_id", string="Vendor calls")

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        # An order from a named place starts with a call: is it open, do they
        # have it, what will it cost. Queue that call for operations.
        self.env["faizy.vendor.contact"].sudo().create([
            {"order_id": order.id, "place_id": order.place_id.id, "kind": "availability"}
            for order in orders if order.place_id
        ])
        return orders

    # "Every week" or "every month", as the customer asked in the app. A wish
    # for the team to confirm: it does not create repeat orders by itself.
    repeat_wish = fields.Selection(
        [("weekly", "Every week"), ("monthly", "Every month")], string="Customer asked to repeat", tracking=True)

    def action_confirm_repeat(self):
        """Operations agree to the repeat the customer asked for: from here the
        standard recurrence makes the next order on its date."""
        for order in self:
            if not order.repeat_wish:
                raise UserError(self.env._("The customer did not ask for this to repeat."))
            first = order.scheduled_date.date() if order.scheduled_date else fields.Date.context_today(order)
            delta = relativedelta(weeks=1) if order.repeat_wish == "weekly" else relativedelta(months=1)
            order.write({
                "is_recurring": True,
                "recurrence_type": order.repeat_wish,
                "recurrence_interval": 1,
                "recurrence_next_date": first + delta,
            })
        return True

    @api.onchange("place_id")
    def _onchange_place_id(self):
        if self.place_id:
            values = self.place_id._pickup_values()
            self.pickup_name = values["pickup_name"]
            self.pickup_latitude = values["pickup_latitude"]
            self.pickup_longitude = values["pickup_longitude"]


class FaizyVendorContact(models.Model):
    """One call operations owe a shop, vendor or service provider.

    The queue is worked top to bottom: urgent orders first, then oldest. A call
    ends in one of three ways: confirmed, not available, or no answer (which
    keeps it in the queue and counts the attempt).
    """

    _name = "faizy.vendor.contact"
    _description = "Faizy Vendor Contact Queue"
    _inherit = ["mail.thread"]
    _order = "priority desc, create_date, id"

    name = fields.Char(compute="_compute_name", store=True)
    order_id = fields.Many2one("faizy.order", index=True, ondelete="cascade", tracking=True)
    place_id = fields.Many2one("faizy.place", string="Place", index=True, ondelete="set null")
    partner_id = fields.Many2one(
        "res.partner", string="Vendor", index=True, ondelete="set null",
        domain=[("is_faizy_vendor", "=", True)],
    )
    vendor_type = fields.Selection(related="partner_id.faizy_vendor_type", store=True, string="Vendor type")
    service_id = fields.Many2one(
        "faizy.service", compute="_compute_service", store=True, string="Service")
    kind = fields.Selection(
        [
            ("availability", "Check availability and price"),
            ("order", "Place the order"),
            ("booking", "Book a visit or appointment"),
            ("follow_up", "Follow up"),
            ("onboarding", "Vendor onboarding"),
        ],
        required=True, default="availability", string="Why",
    )
    state = fields.Selection(
        [
            ("to_contact", "To contact"),
            ("no_answer", "No answer, try again"),
            ("confirmed", "Confirmed"),
            ("unavailable", "Not available"),
        ],
        required=True, default="to_contact", index=True, tracking=True,
    )
    priority = fields.Selection(related="order_id.priority", store=True)
    phone = fields.Char(compute="_compute_phone", store=True, readonly=False)
    contact_name = fields.Char(related="place_id.contact_name", string="Ask for")
    note = fields.Text(string="What they said")
    attempts = fields.Integer(readonly=True, copy=False)
    last_attempt = fields.Datetime(readonly=True, copy=False)
    user_id = fields.Many2one("res.users", string="Handled by", tracking=True)
    wants_video_call = fields.Boolean(related="order_id.wants_video_call")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, index=True)

    @api.depends("place_id.name", "partner_id.name", "order_id.name")
    def _compute_name(self):
        for contact in self:
            who = contact.place_id.display_name or contact.partner_id.display_name or ""
            contact.name = " · ".join(part for part in (who, contact.order_id.name) if part)

    @api.depends("order_id.service_id", "place_id.service_id")
    def _compute_service(self):
        for contact in self:
            contact.service_id = contact.order_id.service_id or contact.place_id.service_id

    @api.depends("place_id.phone", "partner_id.phone")
    def _compute_phone(self):
        for contact in self:
            contact.phone = contact.place_id.phone or contact.partner_id.phone or contact.phone

    def _stamp(self, state, count=True):
        for contact in self:
            contact.write({
                "state": state,
                "attempts": contact.attempts + (1 if count else 0),
                "last_attempt": fields.Datetime.now(),
                "user_id": contact.user_id.id or self.env.user.id,
            })

    def action_no_answer(self):
        self._stamp("no_answer")

    def action_confirmed(self):
        self._stamp("confirmed")

    def action_unavailable(self):
        self._stamp("unavailable")

    def action_reopen(self):
        self._stamp("to_contact", count=False)
