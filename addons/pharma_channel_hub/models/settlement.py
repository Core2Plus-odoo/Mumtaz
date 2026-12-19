from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_is_zero


class PharmaChannelSettlement(models.Model):
    _name = "pharma.channel.settlement"
    _description = "Marketplace settlement statement"
    _inherit = ["mail.thread"]
    _order = "date_to desc, id desc"

    name = fields.Char(string="Statement reference", required=True)
    channel_id = fields.Many2one("pharma.channel", required=True, ondelete="restrict")
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    currency_id = fields.Many2one("res.currency", related="company_id.currency_id", store=True)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    gross_sales = fields.Monetary()
    commission = fields.Monetary(help="As printed on the statement. Never calculated from an assumed rate.")
    fees = fields.Monetary()
    withholding = fields.Monetary(string="Tax withheld")
    expected_net = fields.Monetary(compute="_compute_net", store=True)
    received_net = fields.Monetary(string="Net received in bank")
    difference = fields.Monetary(compute="_compute_net", store=True)
    variance_note = fields.Text()
    state = fields.Selection([("draft", "Draft"), ("confirmed", "Confirmed")], default="draft",
                             required=True, tracking=True)

    _name_channel_unique = models.Constraint(
        "UNIQUE(channel_id, name)", "This statement reference is already recorded for the channel.")

    @api.depends("gross_sales", "commission", "fees", "withholding", "received_net")
    def _compute_net(self):
        for rec in self:
            rec.expected_net = rec.gross_sales - rec.commission - rec.fees - rec.withholding
            rec.difference = rec.received_net - rec.expected_net

    @api.constrains("date_from", "date_to")
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError(_("The statement period ends before it starts."))

    def action_confirm(self):
        if not self.env.user.has_group("pharma_core.group_pharma_finance"):
            raise UserError(_("Only a Finance Controller can confirm a settlement."))
        for rec in self:
            if rec.state != "draft":
                continue
            if not float_is_zero(rec.difference, precision_rounding=rec.currency_id.rounding) \
                    and not (rec.variance_note or "").strip():
                raise UserError(_("The received amount differs from the expected net. Explain the variance first."))
            rec.state = "confirmed"

    def write(self, vals):
        if any(rec.state == "confirmed" for rec in self) and set(vals) - {"variance_note"}:
            raise UserError(_("A confirmed settlement is locked."))
        return super().write(vals)

    def unlink(self):
        if any(rec.state == "confirmed" for rec in self):
            raise UserError(_("A confirmed settlement cannot be deleted."))
        return super().unlink()
