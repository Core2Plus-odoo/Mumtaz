import json
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .faizy_delivery import DELIVERY_WINDOWS

OFFER_HOURS = 24

# Where a job can still move. Everything else is the end of the road.
OPEN_STATES = ("draft", "offered", "quoted", "approved", "done")


class FaizyVendorJob(models.Model):
    """One piece of an order offered to one vendor (decision §77).

    The vendor portal reads this and nothing else. That is the whole privacy
    design: an order knows the customer, the family member, the phone number
    and the conversation, so the vendor is never shown an order. The office
    writes a brief for the vendor, and only that brief, the day, the window and
    the area leave the building. A street address goes only when someone ticks
    the box for this job.

    The price is the vendor's proposal until the office approves it. A changed
    price goes back to approval. Evidence of completion stays here until the
    office has checked it; it does not reach the customer by itself.
    """

    _name = "faizy.vendor.job"
    _description = "Faizy Vendor Job"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Job", readonly=True, copy=False, default="/")
    order_id = fields.Many2one(
        "faizy.order", string="Order", required=True, ondelete="restrict", index=True, tracking=True)
    vendor_id = fields.Many2one(
        "res.partner", string="Vendor", required=True, ondelete="restrict", index=True, tracking=True,
        domain=[("is_faizy_vendor", "=", True), ("faizy_vendor_state", "=", "active")])
    company_id = fields.Many2one(related="order_id.company_id", store=True)
    currency_id = fields.Many2one(related="order_id.currency_id", store=True)

    # ── What the vendor is shown ─────────────────────────────────────────
    brief = fields.Text(
        string="What the vendor is asked to do", required=True, tracking=True,
        help="Written for the vendor. Do not put the customer's name, phone number or family details here.")
    area = fields.Char(string="Area", help="The part of the city, not the address.")
    needed_date = fields.Date(string="Needed on", tracking=True)
    needed_window = fields.Selection(
        [(key, label) for key, label, _start, _end in DELIVERY_WINDOWS], string="Time window", tracking=True)
    share_address = fields.Boolean(
        string="Show the street address to the vendor", tracking=True,
        help="Off: the vendor sees the area only. Turn on only when the vendor delivers to the door.")
    address = fields.Char(string="Street address", help="Shown to the vendor only when the box above is ticked.")

    state = fields.Selection(
        [
            ("draft", "Not sent"),
            ("offered", "Offered"),
            ("quoted", "Price to approve"),
            ("approved", "Approved"),
            ("done", "Evidence to check"),
            ("verified", "Completed"),
            ("declined", "Declined by vendor"),
            ("expired", "Offer expired"),
            ("cancelled", "Cancelled"),
        ],
        default="draft", required=True, index=True, tracking=True, copy=False)
    expires_at = fields.Datetime(string="Offer open until", copy=False, tracking=True)

    # ── The vendor's side ────────────────────────────────────────────────
    quoted_price = fields.Monetary(string="Vendor's price", copy=False, tracking=True)
    availability = fields.Char(string="Vendor's availability", copy=False, tracking=True)
    vendor_note = fields.Text(string="Vendor's note", copy=False)
    quoted_on = fields.Datetime(readonly=True, copy=False)
    quoted_by = fields.Many2one("res.users", string="Priced by", readonly=True, copy=False)
    decline_reason = fields.Char(copy=False, tracking=True)

    # ── The office's side ────────────────────────────────────────────────
    approved_price = fields.Monetary(string="Approved price", readonly=True, copy=False, tracking=True)
    approved_by = fields.Many2one("res.users", readonly=True, copy=False)
    approved_on = fields.Datetime(readonly=True, copy=False)
    commission_rate = fields.Float(
        string="Commission rate", digits=(3, 4), readonly=True, copy=False,
        help="The vendor's rate on the day the price was approved.")
    commission = fields.Monetary(compute="_compute_money", store=True)
    net_payable = fields.Monetary(string="Payable to vendor", compute="_compute_money", store=True)

    # ── Completion ───────────────────────────────────────────────────────
    evidence_image = fields.Image(string="Evidence", max_width=1920, max_height=1920, copy=False)
    evidence_note = fields.Text(copy=False)
    done_on = fields.Datetime(readonly=True, copy=False)
    done_by = fields.Many2one("res.users", string="Completed by", readonly=True, copy=False)
    verified_by = fields.Many2one("res.users", readonly=True, copy=False)
    verified_on = fields.Datetime(readonly=True, copy=False, index=True)
    return_reason = fields.Char(string="Sent back because", copy=False, tracking=True)
    cancel_reason = fields.Char(copy=False, tracking=True)

    # ── Dispute ──────────────────────────────────────────────────────────
    disputed = fields.Boolean(copy=False, tracking=True, index=True)
    dispute_reason = fields.Text(copy=False, tracking=True)

    # ── Payment, read from the vendor bill when there is one ─────────────
    payment_status = fields.Selection(
        [("unpaid", "Not paid yet"), ("paid", "Paid")], compute="_compute_payment_status")

    @api.depends("approved_price", "commission_rate")
    def _compute_money(self):
        for job in self:
            job.commission = job.currency_id.round(job.approved_price * job.commission_rate) if job.currency_id else 0.0
            job.net_payable = job.approved_price - job.commission

    def _compute_payment_status(self):
        for job in self:
            bill = job.order_id.sudo().vendor_bill_id
            paid = bool(bill) and bill.partner_id.commercial_partner_id == job.vendor_id and bill.payment_state in (
                "paid", "in_payment")
            job.payment_status = "paid" if paid else "unpaid"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code("faizy.vendor.job") or "/"
        return super().create(vals_list)

    @api.onchange("order_id")
    def _onchange_order_id(self):
        """Start the brief from the order, for the office to edit before sending."""
        order = self.order_id
        if not order:
            return
        if not self.brief:
            self.brief = "\n".join(part for part in (order.title, order.description) if part)
        if not self.area:
            self.area = order.city
        if not self.address:
            self.address = order.street
        if order.delivery_window and not self.needed_window:
            self.needed_window = order.delivery_window
        if order.scheduled_date and not self.needed_date:
            self.needed_date = order._faizy_delivery_day()

    @api.constrains("vendor_id")
    def _check_vendor_active(self):
        for job in self:
            if job.state in OPEN_STATES and job.vendor_id.faizy_vendor_state != "active":
                raise ValidationError(self.env._(
                    "%(vendor)s is not an approved vendor, so a job cannot be offered to them.",
                    vendor=job.vendor_id.display_name))

    # ── Telling the vendor (decision §79) ────────────────────────────────

    # English and Urdu in one email: the office does not know which the
    # vendor reads. Nothing here but the job number and a link to sign in.
    _VENDOR_ALERTS = {
        "offer": ("New job offer", "A new job is waiting for your price.",
                  "ایک نیا کام آپ کی قیمت کا انتظار کر رہا ہے۔"),
        "approved": ("Price approved", "Your price is approved. You can go ahead.",
                     "آپ کی قیمت منظور ہو گئی ہے۔ کام شروع کریں۔"),
        "another_price": ("Another price needed", "The office has asked for another price.",
                          "دفتر نے دوسری قیمت مانگی ہے۔"),
        "returned": ("Evidence sent back", "The office sent the evidence back. Please open the job.",
                     "دفتر نے ثبوت واپس بھیجا ہے۔ براہ کرم کام کھولیں۔"),
        "cancelled": ("Job cancelled", "The office cancelled this job.", "دفتر نے یہ کام منسوخ کر دیا ہے۔"),
    }

    def _vendor_logins(self):
        """The people who sign in for this job's vendor."""
        self.ensure_one()
        return self.env["res.users"].sudo().search([
            ("partner_id", "child_of", self.vendor_id.id), ("share", "=", True), ("active", "=", True),
        ])

    def _notify_vendor(self, event):
        """Email everyone who signs in for the vendor. No customer detail, and no job detail either."""
        title, english, urdu = self._VENDOR_ALERTS[event]
        Mail = self.env["mail.mail"].sudo()
        for job in self:
            company = job.company_id.sudo() or self.env.company.sudo()
            link = "%s/vendor/job/%d" % (job.get_base_url().rstrip("/"), job.id)
            for user in job._vendor_logins():
                if not user.email:
                    continue
                Mail.create({
                    "subject": "Faizy Partner: %s (%s)" % (title, job.name),
                    "email_to": user.email,
                    "email_from": company.email_formatted or company.email or False,
                    "auto_delete": True,
                    "body_html": (
                        "<p>%s</p><p dir=\"rtl\">%s</p><p><a href=\"%s\">%s</a></p>"
                        % (english, urdu, link, link)
                    ),
                })
        self._push_vendor(event)

    def _push_vendor(self, event):
        """The same alert on the phone, for people who switched alerts on (decision §84)."""
        params = self.env["ir.config_parameter"].sudo()
        private_key = params.get_param("mail.web_push_vapid_private_key")
        public_key = params.get_param("mail.web_push_vapid_public_key")
        if not private_key or not public_key:
            return []
        title, english, urdu = self._VENDOR_ALERTS[event]
        Device = self.env["faizy.vendor.push.device"].sudo()
        sends = []
        for job in self:
            for device in Device.search([("user_id", "in", job._vendor_logins().ids)]):
                payload = json.dumps({
                    "title": "Faizy Partner: %s" % title,
                    "body": "%s · %s" % (job.name, urdu if device.lang == "ur" else english),
                    "url": "/vendor/job/%d" % job.id,
                    "tag": "fz-job-%d" % job.id,
                })
                sends.append((device.id, device.endpoint, device.keys, payload))
        if sends:
            base_url = self[:1].get_base_url()
            self.env.cr.postcommit.add(
                lambda: Device._send(base_url, private_key, public_key, sends))
        return sends

    # ── Office actions ───────────────────────────────────────────────────

    def action_send(self):
        for job in self:
            if job.state != "draft":
                raise UserError(self.env._("%(job)s has already been sent.", job=job.name))
            if job.vendor_id.faizy_vendor_state != "active":
                raise UserError(self.env._("Approve the vendor before offering them a job."))
            job.write({
                "state": "offered",
                "expires_at": job.expires_at or fields.Datetime.now() + timedelta(hours=OFFER_HOURS),
            })
            job._notify_vendor("offer")

    def action_approve_price(self):
        """The office agrees the vendor's price. Nothing proceeds before this."""
        for job in self:
            if job.state != "quoted":
                raise UserError(self.env._("%(job)s has no price waiting for approval.", job=job.name))
            if job.quoted_price <= 0:
                raise UserError(self.env._("The vendor's price must be more than zero."))
            vendor = job.vendor_id
            job.write({
                "state": "approved",
                "approved_price": job.quoted_price,
                "approved_by": self.env.user.id,
                "approved_on": fields.Datetime.now(),
                "commission_rate": vendor.faizy_vendor_effective_rate,
                "return_reason": False,
            })
            if not job.order_id.vendor_id:
                job.order_id.vendor_id = vendor
            job._notify_vendor("approved")
            # One vendor does one job: the same errand offered elsewhere closes.
            others = self.search([
                ("order_id", "=", job.order_id.id), ("id", "!=", job.id),
                ("brief", "=", job.brief), ("state", "in", ("draft", "offered", "quoted")),
            ])
            others.write({"state": "cancelled", "cancel_reason": "Given to another vendor"})

    def action_reject_price(self):
        """Ask the vendor for another price. The offer stays open one more day."""
        for job in self:
            if job.state != "quoted":
                raise UserError(self.env._("%(job)s has no price waiting for approval.", job=job.name))
            job.write({
                "state": "offered",
                "expires_at": fields.Datetime.now() + timedelta(hours=OFFER_HOURS),
                "return_reason": job.return_reason or "Please send another price",
            })
            job._notify_vendor("another_price")

    def action_verify(self):
        """The office has checked the evidence. Only now is the job payable."""
        for job in self:
            if job.state != "done":
                raise UserError(self.env._("%(job)s has no evidence waiting to be checked.", job=job.name))
            job.write({
                "state": "verified",
                "verified_by": self.env.user.id,
                "verified_on": fields.Datetime.now(),
                "return_reason": False,
            })

    def action_return(self):
        """The evidence is not good enough: back to the vendor."""
        for job in self:
            if job.state != "done":
                raise UserError(self.env._("%(job)s has no evidence waiting to be checked.", job=job.name))
            if not job.return_reason:
                raise UserError(self.env._("Write why it is being sent back, so the vendor knows what to fix."))
            job.write({"state": "approved", "done_on": False, "done_by": False})
            job._notify_vendor("returned")

    def action_cancel(self):
        for job in self:
            if job.state not in OPEN_STATES:
                raise UserError(self.env._("%(job)s is already closed.", job=job.name))
            if not job.cancel_reason:
                raise UserError(self.env._("Write why the job is being cancelled."))
            was_sent = job.state != "draft"
            job.state = "cancelled"
            if was_sent:
                job._notify_vendor("cancelled")

    def action_close_dispute(self):
        self.write({"disputed": False})

    @api.model
    def _cron_expire_offers(self):
        """An unanswered offer closes, and the office is told to place it elsewhere."""
        stale = self.search([("state", "=", "offered"), ("expires_at", "<", fields.Datetime.now())])
        for job in stale:
            job.state = "expired"
            job.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=self.env._("Vendor did not answer: offer this job to someone else"),
                user_id=job.create_uid.id or self.env.user.id,
            )
        return True

    # ── Vendor actions (the portal calls these, after its own checks) ────

    def _vendor_quote(self, price, availability, note, user):
        self.ensure_one()
        if self.state not in ("offered", "quoted", "approved"):
            raise UserError(self.env._("This job is not open for a price."))
        if self.state == "offered" and self.expires_at and self.expires_at < fields.Datetime.now():
            raise UserError(self.env._("This offer has expired."))
        if price <= 0:
            raise UserError(self.env._("Enter a price above zero."))
        if not (availability or "").strip():
            raise UserError(self.env._("Say when you can have it ready."))
        changed = self.state == "approved"
        self.write({
            "state": "quoted",
            "quoted_price": price,
            "availability": availability.strip()[:200],
            "vendor_note": (note or "").strip()[:1000] or False,
            "quoted_on": fields.Datetime.now(),
            "quoted_by": user.id,
        })
        if changed:
            self.message_post(body=self.env._("The vendor changed the price. It needs approval again."))

    def _vendor_decline(self, reason, user):
        self.ensure_one()
        if self.state not in ("offered", "quoted"):
            raise UserError(self.env._("This job can no longer be declined here. Use Report a problem."))
        self.write({"state": "declined", "decline_reason": (reason or "").strip()[:200] or "No reason given"})
        self.activity_schedule(
            "mail.mail_activity_data_todo",
            summary=self.env._("Vendor declined: offer this job to someone else"),
            user_id=self.create_uid.id or user.id,
        )

    def _vendor_complete(self, image, note, user):
        self.ensure_one()
        if self.state != "approved":
            raise UserError(self.env._("Only an approved job can be marked complete."))
        if not image:
            raise UserError(self.env._("Add a photo as evidence."))
        self.write({
            "state": "done",
            "evidence_image": image,
            "evidence_note": (note or "").strip()[:1000] or False,
            "done_on": fields.Datetime.now(),
            "done_by": user.id,
        })

    def _vendor_dispute(self, reason, user):
        self.ensure_one()
        if self.state not in ("approved", "done", "verified"):
            raise UserError(self.env._("A problem can be reported once a job is approved."))
        if not (reason or "").strip():
            raise UserError(self.env._("Describe the problem."))
        self.write({"disputed": True, "dispute_reason": reason.strip()[:2000]})
        self.activity_schedule(
            "mail.mail_activity_data_todo",
            summary=self.env._("Vendor reported a problem on this job"),
            user_id=self.create_uid.id or user.id,
        )

    # ── What the portal may show ─────────────────────────────────────────

    def _vendor_view(self):
        """Plain values for the vendor's screen. Nothing here names the customer."""
        self.ensure_one()
        windows = dict(self._fields["needed_window"].selection)
        states = dict(self._fields["state"].selection)
        return {
            "id": self.id,
            "ref": self.name,
            "brief": self.brief or "",
            "area": self.area or "",
            "address": (self.address or "") if self.share_address else "",
            "needed_date": self.needed_date,
            "needed_window": windows.get(self.needed_window, ""),
            "state": self.state,
            "state_label": states.get(self.state, ""),
            "expires_at": self.expires_at,
            "quoted_price": self.quoted_price,
            "availability": self.availability or "",
            "vendor_note": self.vendor_note or "",
            "approved_price": self.approved_price,
            "commission": self.commission,
            "net_payable": self.net_payable,
            "return_reason": self.return_reason or "",
            "cancel_reason": self.cancel_reason or "",
            "disputed": self.disputed,
            "dispute_reason": self.dispute_reason or "",
            "has_evidence": bool(self.evidence_image),
            "done_on": self.done_on,
            "verified_on": self.verified_on,
            "paid": self.payment_status == "paid",
            "currency": self.currency_id.name or "",
        }


class FaizyVendorPortalAccess(models.Model):
    """A vendor's sign-in, given only after approval and taken away at once."""

    _inherit = "res.partner"

    faizy_vendor_job_ids = fields.One2many("faizy.vendor.job", "vendor_id", string="Vendor Jobs")
    faizy_vendor_login_count = fields.Integer(string="Portal sign-ins", compute="_compute_faizy_vendor_login_count")

    def _compute_faizy_vendor_login_count(self):
        for partner in self:
            partner.faizy_vendor_login_count = self.env["res.users"].sudo().search_count([
                ("partner_id", "child_of", partner.id), ("share", "=", True), ("active", "=", True),
            ]) if partner.id else 0

    def _faizy_portal_vendor(self):
        """The approved vendor this contact signs in for, or an empty record.

        A person at a shop is a contact under the shop, with their own sign-in.
        Suspension is read here on every request, so it takes effect on the
        next tap, not at the next sign-in.
        """
        self.ensure_one()
        vendor = self.commercial_partner_id.sudo()
        if vendor.is_faizy_vendor and vendor.faizy_vendor_state == "active":
            return vendor
        return vendor.browse()

    def action_faizy_vendor_portal_grant(self):
        """Give this contact a portal sign-in for the vendor they belong to."""
        if not (self.env.su or self.env.user.has_group("faizy_core.group_faizy_ops")):
            raise AccessError(self.env._("Only Operations can give a vendor a sign-in."))
        Users = self.env["res.users"].sudo()
        portal = self.env.ref("base.group_portal")
        for partner in self:
            vendor = partner.commercial_partner_id
            if not vendor.is_faizy_vendor or vendor.faizy_vendor_state != "active":
                raise UserError(self.env._(
                    "Approve %(vendor)s as a vendor first. A sign-in is given only after approval.",
                    vendor=vendor.display_name))
            if not partner.email:
                raise UserError(self.env._("Add an email address for %(name)s first. It is their sign-in.",
                                           name=partner.display_name))
            if Users.with_context(active_test=False).search([("partner_id", "=", partner.id)], limit=1):
                raise UserError(self.env._("%(name)s already has a sign-in.", name=partner.display_name))
            login = partner.email.strip().lower()
            if Users.with_context(active_test=False).search([("login", "=", login)], limit=1):
                raise UserError(self.env._("Another account already uses %(email)s.", email=login))
            Users.with_context(no_reset_password=True).create({
                "name": partner.name,
                "login": login,
                "email": login,
                "partner_id": partner.id,
                "group_ids": [(6, 0, [portal.id])],
            })
            vendor.message_post(body=self.env._(
                "Portal sign-in created for %(name)s (%(email)s) by %(user)s. "
                "They set their password with \"Forgot password\" on the sign-in page.",
                name=partner.name, email=login, user=self.env.user.display_name))
        return True


class FaizyOrderVendorJobs(models.Model):
    _inherit = "faizy.order"

    vendor_job_ids = fields.One2many("faizy.vendor.job", "order_id", string="Vendor Jobs")
    vendor_job_count = fields.Integer(compute="_compute_vendor_job_count")

    def _compute_vendor_job_count(self):
        for order in self:
            order.vendor_job_count = len(order.vendor_job_ids)

    def action_offer_vendor(self):
        """Open a new vendor job for this order, with the brief started from it."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Offer to a Vendor"),
            "res_model": "faizy.vendor.job",
            "view_mode": "form",
            "context": {
                "default_order_id": self.id,
                "default_brief": "\n".join(part for part in (self.title, self.description) if part),
                "default_area": self.city,
                "default_address": self.street,
                "default_needed_window": self.delivery_window,
                "default_needed_date": self._faizy_delivery_day() if self.delivery_window else False,
            },
        }

    def action_view_vendor_jobs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Vendor Jobs"),
            "res_model": "faizy.vendor.job",
            "view_mode": "list,form",
            "domain": [("order_id", "=", self.id)],
            "context": {"default_order_id": self.id},
        }
