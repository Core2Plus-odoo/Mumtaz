from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

# Fields a Faizy / Agent (customer care, without Operations) may still edit on
# an order: the description, the notes, and the proof / receipt photos (care
# often receives them on WhatsApp; faizy_pilot sends any new photo back to
# Operations for review, so uploading one cannot complete or bill anything).
# Everything that moves the job or its money is Operations' call (Faizy HQ05
# S1). The mail.thread bookkeeping field is included because posting an
# attachment in the chatter writes it.
AGENT_WRITABLE_ORDER_FIELDS = {
    "description",
    "completion_note",
    "receipt_note",
    "proof_image",
    "receipt_image",
    "message_main_attachment_id",
}


class FaizyOrder(models.Model):
    """A care task: groceries, a medicine run, a doctor visit, a document errand.

    Money is computed here, never entered. The customer says what was bought;
    the platform fee, the vendor commission and the total are derived from it.
    The rates live on the company so ops can change policy without a developer.
    """

    _name = "faizy.order"
    _description = "Faizy Care Order"
    _inherit = ["mail.thread", "mail.activity.mixin", "faizy.geo.mixin"]
    _order = "create_date desc"
    _rec_names_search = ["name", "title"]

    # Marks records created by the sample-data loader so they can all be
    # removed together without touching anything real.
    is_sample = fields.Boolean(default=False, copy=False, index=True)

    name = fields.Char(
        string="Order Reference",
        required=True,
        readonly=True,
        copy=False,
        index=True,
        default=lambda self: self.env["ir.sequence"].next_by_code("faizy.order") or "/",
    )
    title = fields.Char(required=True, tracking=True)
    description = fields.Text()

    # Sent by the request form (a hidden token) and by the mobile API. Submitting
    # the same id twice returns the first order instead of creating a second one,
    # so a double tap, a slow connection and a retry cannot file the same errand
    # twice. Empty for orders created in the back office.
    client_request_id = fields.Char(copy=False, index=True, readonly=True)
    _client_request_unique = models.Constraint(
        "UNIQUE(partner_id, client_request_id)",
        "This request was already submitted.",
    )

    partner_id = fields.Many2one(
        "res.partner", string="Customer", required=True, index=True, tracking=True
    )
    family_member_id = fields.Many2one(
        "faizy.family.member",
        string="For",
        index=True,
        domain="[('partner_id', '=', partner_id)]",
        help="Who the errand is for. Leave empty for the household generally.",
    )
    fmb_id = fields.Char(related="family_member_id.fmb_id", store=True, string="FMB ID")
    service_id = fields.Many2one("faizy.service", required=True, tracking=True)

    worker_id = fields.Many2one(
        "faizy.worker",
        string="Assigned Faizy",
        index=True,
        tracking=True,
        domain="[('state', '=', 'active')]",
    )
    city = fields.Char(required=True, index=True)
    street = fields.Char()

    # Where the Faizy collects from before going to the family (a shop the
    # customer named, a pharmacy, a relative's house). Optional; staff set it.
    # With it, the route planner makes the order two stops: pick up, deliver.
    pickup_name = fields.Char(string="Pick up from")
    pickup_latitude = fields.Float(digits=(10, 7))
    pickup_longitude = fields.Float(digits=(10, 7))
    pickup_map_url = fields.Char(string="Pickup map", compute="_compute_pickup_map_url")

    @api.depends("pickup_latitude", "pickup_longitude")
    def _compute_pickup_map_url(self):
        for order in self:
            order.pickup_map_url = (
                "https://www.google.com/maps?q=%.7f,%.7f" % (order.pickup_latitude, order.pickup_longitude)
                if (order.pickup_latitude or order.pickup_longitude) else False
            )

    @api.constrains("pickup_latitude", "pickup_longitude")
    def _check_pickup_pin(self):
        for order in self:
            if not (-90 <= order.pickup_latitude <= 90 and -180 <= order.pickup_longitude <= 180):
                raise ValidationError(self.env._("That pickup pin is not a real place."))

    state = fields.Selection(
        [
            ("pending", "Pending"),
            # The admin board has both: assigned to a Faizy, and booked for a
            # date. They are different states — a job can be scheduled before
            # anyone is free to take it.
            ("assigned", "Assigned"),
            ("scheduled", "Scheduled"),
            ("in_progress", "In Progress"),
            ("completed", "Completed"),
            ("cancelled", "Cancelled"),
        ],
        default="pending",
        required=True,
        tracking=True,
        index=True,
        group_expand="_group_expand_state",
    )
    priority = fields.Selection(
        [("0", "Normal"), ("1", "Urgent")], default="0", tracking=True
    )

    scheduled_date = fields.Datetime(tracking=True)

    # ── Recurring bookings ───────────────────────────────────────────────
    # Groceries every Friday, medicines on the 1st. Each occurrence is a real
    # order so it can be assigned, priced and rated independently; the template
    # only decides when the next one appears.
    is_recurring = fields.Boolean(
        string="Repeats",
        help="Generate a fresh order automatically on a schedule.",
    )
    recurrence_type = fields.Selection(
        [("weekly", "Weekly"), ("monthly", "Monthly")],
        default="weekly",
    )
    recurrence_interval = fields.Integer(
        string="Every",
        default=1,
        help="1 = every week/month, 2 = every other, and so on.",
    )
    recurrence_next_date = fields.Date(
        string="Next Occurrence",
        index=True,
        help="When the next order will be created. Cleared to stop repeating.",
    )
    recurrence_end_date = fields.Date(string="Repeat Until")
    parent_order_id = fields.Many2one(
        "faizy.order", string="Repeats From", index=True, ondelete="set null"
    )
    child_order_ids = fields.One2many("faizy.order", "parent_order_id")
    occurrence_count = fields.Integer(compute="_compute_occurrence_count")

    date_assigned = fields.Datetime(readonly=True, copy=False)
    date_started = fields.Datetime(readonly=True, copy=False)
    date_completed = fields.Datetime(readonly=True, copy=False)
    cancellation_reason = fields.Text()

    # Hides the member's identity and notes from the assigned Faizy.
    # What the customer sent with the request from the app: photos, one voice
    # note, one file. Stored as ordinary attachments on the order (so they also
    # show under the paperclip); `description` carries the marker and the kind.
    REQUEST_ATTACHMENT_MARK = "faizy-request:"
    request_attachment_ids = fields.Many2many(
        "ir.attachment", string="From the customer", compute="_compute_request_attachments",
        help="Photos, voice note and file the customer added to this request in the app.")
    request_attachment_count = fields.Integer(compute="_compute_request_attachments")

    def _request_attachments(self):
        return self.env["ir.attachment"].sudo().search([
            ("res_model", "=", "faizy.order"), ("res_id", "in", self.ids),
            ("description", "=like", self.REQUEST_ATTACHMENT_MARK + "%"),
        ], order="id")

    def _compute_request_attachments(self):
        found = self._request_attachments()
        for order in self:
            mine = found.filtered(lambda a, order=order: a.res_id == order.id)
            order.request_attachment_ids = mine
            order.request_attachment_count = len(mine)

    privacy_mode = fields.Boolean(
        string="Private",
        help="The Faizy sees the task and address but not the member's name, "
        "phone or notes.",
    )

    # ── Money ────────────────────────────────────────────────────────────
    currency_id = fields.Many2one(
        "res.currency", default=lambda self: self.env.company.currency_id, required=True
    )
    purchase_value = fields.Monetary(
        currency_field="currency_id",
        tracking=True,
        help="What the customer's money bought — groceries, medicine, and so on.",
    )
    service_fee = fields.Monetary(
        currency_field="currency_id",
        help="Charge for running the errand.",
    )
    platform_fee = fields.Monetary(
        compute="_compute_amounts", store=True, currency_field="currency_id"
    )
    vendor_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        # Approved vendors only. The domain filters the dropdown; the
        # constraint below is what actually enforces it, because a domain is
        # advisory — it does nothing against an import, an automation or a
        # write from code.
        domain=[("is_faizy_vendor", "=", True), ("faizy_vendor_state", "=", "active")],
        help="Set when a third party fulfils the order. Triggers commission. "
        "Only approved vendors can be assigned.",
    )

    @api.constrains("vendor_id")
    def _check_vendor_approved(self):
        """A customer's purchase value may only flow through an approved vendor.

        Vendors arrive as prospects — a bulk import can create twenty of them
        from a research list in one click. Without this, any of those could be
        attached to a live order and start earning commission on a relationship
        nobody had agreed to.
        """
        for order in self:
            vendor = order.vendor_id
            if vendor and vendor.faizy_vendor_state != "active":
                raise ValidationError(
                    self.env._(
                        "%(vendor)s has not been approved as a Faizy vendor yet "
                        "(currently %(state)s). Approve them under Network → "
                        "Vendors before routing an order through them.",
                        vendor=vendor.display_name,
                        state=dict(
                            vendor._fields["faizy_vendor_state"].selection
                        ).get(vendor.faizy_vendor_state, vendor.faizy_vendor_state),
                    )
                )
    vendor_commission = fields.Monetary(
        compute="_compute_amounts",
        # Faizy's margin from the vendor: staff only. Customers can read their
        # own orders through Odoo's RPC, and this is not theirs to see.
        groups="faizy_core.group_faizy_user",
        store=True,
        currency_field="currency_id",
        help="Retained from the vendor. Revenue to Faizy — NOT charged to the "
        "customer, so it is excluded from the total below.",
    )
    amount_total = fields.Monetary(
        string="Customer Total",
        compute="_compute_amounts",
        store=True,
        currency_field="currency_id",
    )

    consumed_activity = fields.Boolean(readonly=True, copy=False)
    activity_source = fields.Selection(
        [("free", "Free Grant"), ("included", "Plan Allowance"), ("overage", "Overage")],
        readonly=True,
        copy=False,
    )

    # ── Delivery & feedback ──────────────────────────────────────────────
    proof_image = fields.Image(
        string="Proof of Delivery",
        max_width=1920,
        max_height=1920,
        help="Photo captured by the Faizy on completion.",
    )
    # The evidence behind purchase_value. The customer is charged what the
    # shop charged plus a platform fee, so "we spent PKR 4,200 on her
    # medicines" is a number they are entitled to see the paper for. Separate
    # from proof_image: one shows the task was done, the other what it cost.
    receipt_image = fields.Image(
        string="Receipt",
        max_width=1920,
        max_height=1920,
        help="Photo of the shop receipt or bill behind the purchase value.",
    )
    receipt_note = fields.Char(
        string="Receipt Note",
        help="What the receipt covers, when a task has more than one purchase.",
    )
    completion_note = fields.Text()
    rating = fields.Selection(
        [("1", "1"), ("2", "2"), ("3", "3"), ("4", "4"), ("5", "5")],
        tracking=True,
    )
    rating_comment = fields.Text()

    @api.model
    def _group_expand_state(self, states, domain):
        """Keep every kanban column visible even when empty — an ops board that
        hides 'Pending' the moment it clears is disorienting."""
        return [key for key, _label in self._fields["state"].selection]

    @api.depends("purchase_value", "service_fee", "vendor_id", "company_id")
    def _compute_amounts(self):
        for order in self:
            company = order.company_id or self.env.company
            platform_rate = company.faizy_platform_fee_rate

            # A vendor may be on a negotiated rate — a partner clinic we take
            # nothing from, a pharmacy that gives us more. The rate itself is
            # deliberately NOT in @api.depends: changing a vendor's terms must
            # not silently rewrite the commission on orders already delivered
            # and reconciled. New orders pick up the new rate; old ones keep
            # the figure they were actually computed with.
            vendor = order.vendor_id
            commission_rate = (
                vendor.faizy_vendor_commission_rate
                if vendor.faizy_vendor_custom_commission
                else company.faizy_vendor_commission_rate
            )

            order.platform_fee = order.currency_id.round(
                order.purchase_value * platform_rate
            )
            order.vendor_commission = (
                order.currency_id.round(order.purchase_value * commission_rate)
                if order.vendor_id
                else 0.0
            )
            # The customer pays for goods + platform fee + service. Vendor
            # commission is retained on the vendor side and deliberately absent.
            order.amount_total = (
                order.purchase_value + order.platform_fee + order.service_fee
            )

    company_id = fields.Many2one(
        "res.company", default=lambda self: self.env.company, required=True
    )

    # ── Access guards (Faizy HQ05 S1/S2) ─────────────────────────────────

    def _faizy_is_ops(self):
        """Operations (and Manager, which implies it), or a superuser call.

        sudo() calls are trusted on purpose: approved AI drafts, crons and the
        portal booking flow run as superuser after their own checks.
        """
        return self.env.su or self.env.user.has_group("faizy_core.group_faizy_ops")

    def _check_order_action_rights(self):
        if not self._faizy_is_ops():
            raise AccessError(
                self.env._(
                    "Only Faizy Operations can move an order along (confirm, "
                    "assign, start, complete, cancel or reset). Ask Operations, "
                    "or note what is needed in the order's description."
                )
            )

    def write(self, vals):
        if not self._faizy_is_ops():
            blocked = set(vals) - AGENT_WRITABLE_ORDER_FIELDS
            if blocked:
                raise AccessError(
                    self.env._(
                        "You can only edit the description and notes of an order. "
                        "These fields are for Operations: %(fields)s",
                        fields=", ".join(sorted(blocked)),
                    )
                )
        return super().write(vals)

    # ── Workflow ─────────────────────────────────────────────────────────

    def action_assign(self):
        """Assign to a Faizy and notify both sides."""
        self._check_order_action_rights()
        for order in self:
            if not order.worker_id:
                raise UserError(
                    self.env._("Pick a Faizy before assigning %(ref)s.", ref=order.name)
                )
            order.write(
                {"state": "assigned", "date_assigned": fields.Datetime.now()}
            )
            order._notify_whatsapp("faizy_assigned")

    def action_start(self):
        self._check_order_action_rights()
        self.write({"state": "in_progress", "date_started": fields.Datetime.now()})
        self._notify_whatsapp("status_update")

    def action_complete(self):
        # Evidence is checked by faizy_pilot's override, which runs before
        # this one (HQ05 S2 is delivered there, see docs/00-decisions.md §16).
        self._check_order_action_rights()
        for order in self:
            order.write(
                {"state": "completed", "date_completed": fields.Datetime.now()}
            )
            order._notify_whatsapp("status_update")
            order._notify_whatsapp("receipt")

    def action_cancel(self):
        self._check_order_action_rights()
        self.write({"state": "cancelled"})
        self._notify_whatsapp("status_update")

    def _customer_can_cancel(self):
        """A customer may cancel only before anyone has been given the job."""
        self.ensure_one()
        return self.state == "pending" and not self.worker_id

    def action_customer_cancel(self, reason=""):
        """Cancel on the customer's own word, from the app. Called with sudo by
        the app route after it has checked the order is theirs.

        A Care Credit already used for this request is not moved by code: the
        operations team is asked to return it, so the count never changes
        without a person seeing it.
        """
        self.ensure_one()
        if not self._customer_can_cancel():
            raise UserError(self.env._("This request can no longer be cancelled from the app."))
        note = self.env._("Cancelled by the customer in the app.")
        if reason:
            note = "%s %s" % (note, reason)
        values = {"state": "cancelled", "cancellation_reason": note}
        if self.is_recurring:
            values["recurrence_next_date"] = False  # a cancelled schedule stops repeating
        self.write(values)
        self.message_post(body=note)
        if self.consumed_activity:
            # Everyone who is Operations, directly or through a higher role.
            ops = self.env.ref("faizy_core.group_faizy_ops").sudo().all_user_ids.filtered(
                lambda u: u.active and not u.share)[:1]
            if ops:
                self.activity_schedule(
                    "mail.mail_activity_data_todo", user_id=ops.id,
                    summary=self.env._("Return the Care Credit: customer cancelled before assignment"))
        self._notify_whatsapp("status_update")
        return bool(self.consumed_activity)

    def action_reset_to_pending(self):
        self._check_order_action_rights()
        self.write({"state": "pending", "worker_id": False, "date_assigned": False})

    def action_confirm(self):
        """Accept the booking: meter the activity, then notify the customer.

        This is the paywall. If the customer has no free Care Credits left and no
        live subscription, the booking is refused here rather than silently
        delivered for nothing.
        """
        self._check_order_action_rights()
        for order in self:
            if order.consumed_activity or not order.service_id.consumes_activity:
                order._notify_whatsapp("booking_confirmation")
                continue

            subscription = order.partner_id.faizy_subscription_id
            # A service that needs delivery uses two Care Credits (decision §59).
            credits = order.service_id.credits_used or 1
            if order.partner_id.faizy_free_activities < credits and not subscription:
                raise UserError(
                    self.env._(
                        "%(customer)s has used their free Care Credits and has no "
                        "active subscription. Start a plan before booking.",
                        customer=order.partner_id.display_name,
                    )
                )

            for _credit in range(credits):
                source = (
                    subscription.consume_activity(order=order)
                    if subscription
                    else order._consume_free_activity()
                )
            order.write({"consumed_activity": True, "activity_source": source})
            order._notify_whatsapp("booking_confirmation")

    def _consume_free_activity(self):
        """Spend one of the signup grant when there is no subscription yet."""
        self.ensure_one()
        self.partner_id.sudo().faizy_free_activities -= 1
        self.env["faizy.activity.log"].sudo().create(
            {
                "partner_id": self.partner_id.id,
                "order_id": self.id,
                "source": "free",
                "amount": 0.0,
                "currency_id": self.currency_id.id,
            }
        )
        return "free"

    # ── Notifications ────────────────────────────────────────────────────

    def _notify_whatsapp(self, message_type):
        """Queue the outbound WhatsApp message(s) for this transition.

        Queued as records first, sent by cron — a failed send stays visible and
        retryable instead of disappearing.
        """
        Queue = self.env["faizy.whatsapp.message"].sudo()
        for order in self:
            # res.partner.mobile does not exist in Odoo 19.
            if order.partner_id.phone:
                Queue.queue_message(
                    partner=order.partner_id,
                    message_type=message_type,
                    order=order,
                )
            # The worker's assignment message. This is also the WhatsApp-only
            # path for Faizies who never install the portal.
            if message_type == "faizy_assigned" and order.worker_id.phone:
                Queue.queue_message(
                    worker=order.worker_id,
                    message_type="worker_assignment",
                    order=order,
                )

    @api.depends("child_order_ids")
    def _compute_occurrence_count(self):
        for order in self:
            order.occurrence_count = len(order.child_order_ids)

    def action_view_occurrences(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Occurrences"),
            "res_model": "faizy.order",
            "view_mode": "list,form",
            "domain": [("parent_order_id", "=", self.id)],
        }

    @api.model
    def _cron_generate_recurring(self):
        """Create the next occurrence of each due recurring order.

        Copies the request, not the outcome: the new order starts pending and
        unassigned, with no proof, rating or money carried over. Only the
        template advances its own next date, so a chain cannot fork.
        """
        today = fields.Date.context_today(self)
        due = self.search(
            [
                ("is_recurring", "=", True),
                ("recurrence_next_date", "!=", False),
                ("recurrence_next_date", "<=", today),
                ("parent_order_id", "=", False),
            ]
        )

        for template in due:
            if template.recurrence_end_date and template.recurrence_next_date > template.recurrence_end_date:
                template.recurrence_next_date = False
                continue

            self.create(
                {
                    "title": template.title,
                    "description": template.description,
                    "partner_id": template.partner_id.id,
                    "family_member_id": template.family_member_id.id,
                    "service_id": template.service_id.id,
                    "city": template.city,
                    "street": template.street,
                    "latitude": template.latitude,
                    "longitude": template.longitude,
                    "privacy_mode": template.privacy_mode,
                    "service_fee": template.service_fee,
                    "currency_id": template.currency_id.id,
                    # A repeating delivery keeps the window the customer chose.
                    "scheduled_date": (
                        self._faizy_delivery_datetime(template.recurrence_next_date, template.delivery_window)
                        if template.delivery_window else template.recurrence_next_date
                    ),
                    "delivery_window": template.delivery_window,
                    "parent_order_id": template.id,
                }
            )

            step = template.recurrence_interval or 1
            delta = (
                relativedelta(weeks=step)
                if template.recurrence_type == "weekly"
                else relativedelta(months=step)
            )
            template.recurrence_next_date = template.recurrence_next_date + delta

        return True

    @api.onchange("family_member_id")
    def _onchange_family_member_id(self):
        if self.family_member_id:
            self.city = self.family_member_id.city
            self.street = self.family_member_id.street
            self.latitude = self.family_member_id.latitude
            self.longitude = self.family_member_id.longitude

    @api.depends("name", "title")
    def _compute_display_name(self):
        for order in self:
            order.display_name = f"{order.name} — {order.title or ''}".strip(" —")
