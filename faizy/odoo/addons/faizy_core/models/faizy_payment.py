from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

# Services where a rider has to go out. Two Care Credits each (decision §59).
# Set once when the field is added; operations change it on the service after that.
DELIVERY_SERVICE_CODES = (
    "med", "groc", "eid", "gift", "food_famous", "food_sweets", "food_bakery", "food_nimco",
    "shopping", "flowers", "pickup", "product_request",
)


class FaizyService(models.Model):
    _inherit = "faizy.service"

    needs_delivery = fields.Boolean(
        string="Needs delivery",
        help="A rider goes out for this service. It uses two Care Credits, not one.")
    credits_used = fields.Integer(string="Care Credits used", compute="_compute_credits_used")

    @api.depends("needs_delivery", "consumes_activity")
    def _compute_credits_used(self):
        for service in self:
            service.credits_used = 0 if not service.consumes_activity else 2 if service.needs_delivery else 1


class ResCompany(models.Model):
    _inherit = "res.company"

    faizy_easypaisa_number = fields.Char(string="Easypaisa number")
    faizy_easypaisa_title = fields.Char(string="Easypaisa account name")
    faizy_bank_name = fields.Char(string="Bank")
    faizy_bank_title = fields.Char(string="Bank account title")
    faizy_bank_iban = fields.Char(string="IBAN or account number")

    def _faizy_payment_details(self):
        """What a customer needs to pay Faizy, or nothing for a method not set up."""
        self.ensure_one()
        easypaisa = bank = None
        if self.faizy_easypaisa_number:
            easypaisa = {"number": self.faizy_easypaisa_number, "title": self.faizy_easypaisa_title or self.name}
        if self.faizy_bank_iban:
            bank = {"bank": self.faizy_bank_name or "", "title": self.faizy_bank_title or self.name,
                    "iban": self.faizy_bank_iban}
        return {"ready": bool(easypaisa or bank), "easypaisa": easypaisa, "bank": bank}


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    faizy_easypaisa_number = fields.Char(related="company_id.faizy_easypaisa_number", readonly=False)
    faizy_easypaisa_title = fields.Char(related="company_id.faizy_easypaisa_title", readonly=False)
    faizy_bank_name = fields.Char(related="company_id.faizy_bank_name", readonly=False)
    faizy_bank_title = fields.Char(related="company_id.faizy_bank_title", readonly=False)
    faizy_bank_iban = fields.Char(related="company_id.faizy_bank_iban", readonly=False)


class FaizyPayment(models.Model):
    """A payment a customer says they made by Easypaisa or bank transfer (decision §59).

    There is no payment gateway. The customer picks a plan in the app, pays
    from their own Easypaisa or bank app, and tells us the transaction ID.
    Nothing is given until a person on the Faizy team has seen the money in
    the statement and pressed Confirm; only then does the plan start.
    """

    _name = "faizy.payment"
    _description = "Faizy customer payment to verify"
    _inherit = ["mail.thread"]
    _order = "create_date desc, id desc"

    name = fields.Char(
        string="Reference", required=True, readonly=True, copy=False,
        default=lambda self: self.env["ir.sequence"].next_by_code("faizy.payment") or "/")
    partner_id = fields.Many2one("res.partner", string="Customer", required=True, index=True, ondelete="restrict")
    paid_by_id = fields.Many2one("res.partner", string="Sent by", help="The family login that sent it.")
    plan_id = fields.Many2one("faizy.plan", string="Plan", required=True, ondelete="restrict")
    currency_id = fields.Many2one("res.currency", required=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    method = fields.Selection([("easypaisa", "Easypaisa"), ("bank", "Bank transfer")])
    transaction_ref = fields.Char(string="Transaction ID", tracking=True)
    state = fields.Selection(
        [("awaiting", "Waiting for the customer to pay"), ("submitted", "To verify"),
         ("confirmed", "Confirmed"), ("rejected", "Rejected"), ("cancelled", "Cancelled")],
        default="awaiting", required=True, tracking=True, index=True)
    reject_reason = fields.Char(tracking=True)
    reviewed_by_id = fields.Many2one("res.users", string="Checked by", readonly=True)
    reviewed_on = fields.Datetime(string="Checked on", readonly=True)
    subscription_id = fields.Many2one("faizy.subscription", readonly=True)

    def _check_reviewer(self):
        if not self.env.user.has_group("faizy_core.group_faizy_ops"):
            raise UserError(self.env._("Only Faizy operations can confirm or reject a payment."))

    def action_confirm(self):
        """The money is in the statement: start or renew the plan."""
        self._check_reviewer()
        for payment in self:
            if payment.state != "submitted":
                raise UserError(self.env._("%s is not waiting to be verified.", payment.name))
            payment.subscription_id = payment._start_or_renew_plan()
            payment.write({
                "state": "confirmed", "reviewed_by_id": self.env.user.id, "reviewed_on": fields.Datetime.now()})
            payment._tell_customer(confirmed=True)

    def action_reject(self):
        self._check_reviewer()
        for payment in self:
            if payment.state != "submitted":
                raise UserError(self.env._("%s is not waiting to be verified.", payment.name))
            if not (payment.reject_reason or "").strip():
                raise UserError(self.env._("Write the reason first, so the customer knows what to fix."))
            payment.write({
                "state": "rejected", "reviewed_by_id": self.env.user.id, "reviewed_on": fields.Datetime.now()})
            payment._tell_customer(confirmed=False)

    def _start_or_renew_plan(self):
        """One paid month of the plan, starting now or when the current month ends.

        Plans bought this way are prepaid: the subscription is marked to end at
        the period end, so the nightly billing run never raises an invoice or
        hands out another month of Care Credits without a payment. Credits not
        yet used carry into the renewed month when the customer renews before
        the old month ends.
        """
        self.ensure_one()
        Subscription = self.env["faizy.subscription"].sudo()
        today = fields.Date.context_today(self)
        live = self.partner_id.sudo().faizy_subscription_id
        credits = self.plan_id.activities_included
        if live:
            carried = live.activities_remaining if live.period_end >= today else 0
            start = max(live.period_end, today)
            live.write({
                "plan_id": self.plan_id.id,
                "period_start": start,
                "period_end": start + relativedelta(months=1),
                "next_invoice_date": start + relativedelta(months=1),
                "activities_included": credits + carried,
                "activities_used": 0,
                "cancel_at_period_end": True,
                "state": "active",
            })
            live.message_post(body=self.env._(
                "Renewed by payment %(ref)s. %(carried)s unused Care Credits carried over.",
                ref=self.name, carried=carried))
            return live
        subscription = Subscription.create({
            "partner_id": self.partner_id.id,
            "plan_id": self.plan_id.id,
            "currency_id": self.currency_id.id,
            "cancel_at_period_end": True,
        })
        subscription.action_start()
        subscription.message_post(body=self.env._("Started by payment %s.", self.name))
        return subscription

    def _tell_customer(self, confirmed):
        """One short email. Nothing is promised beyond what just happened."""
        self.ensure_one()
        to = self.paid_by_id.email or self.partner_id.email
        if not to:
            return
        company = self.env.company.sudo()
        if confirmed:
            subject = self.env._("Faizy: your %s plan is active", self.plan_id.name)
            body = self.env._(
                "<p>We have received your payment (%(ref)s). Your %(plan)s plan is now active, "
                "and your Care Credits are in the app.</p>", ref=self.name, plan=self.plan_id.name)
        else:
            subject = self.env._("Faizy: we could not match your payment")
            body = self.env._(
                "<p>We could not match your payment (%(ref)s): %(reason)s</p>"
                "<p>Open the app, go to Profile and try again, or message us on WhatsApp.</p>",
                ref=self.name, reason=self.reject_reason)
        self.env["mail.mail"].sudo().create({
            "subject": subject, "email_to": to, "body_html": body, "auto_delete": True,
            "email_from": company.email_formatted or company.email or False,
        }).send(raise_exception=False)
