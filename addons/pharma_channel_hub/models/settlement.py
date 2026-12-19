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
    line_ids = fields.One2many("pharma.channel.settlement.line", "settlement_id", string="Orders on the Statement")
    line_count = fields.Integer(compute="_compute_lines")
    unmatched_line_count = fields.Integer(compute="_compute_lines", string="Lines Without an Order")
    lines_net = fields.Monetary(compute="_compute_lines", string="Net of the Order Lines")
    lines_difference = fields.Monetary(compute="_compute_lines", string="Statement Net less Order Lines",
                                       help="Expected net of the statement header minus the net of its order lines. "
                                            "Zero when the lines add up to the statement.")

    _name_channel_unique = models.Constraint(
        "UNIQUE(channel_id, name)", "This statement reference is already recorded for the channel.")

    @api.depends("gross_sales", "commission", "fees", "withholding", "received_net")
    def _compute_net(self):
        for rec in self:
            rec.expected_net = rec.gross_sales - rec.commission - rec.fees - rec.withholding
            rec.difference = rec.received_net - rec.expected_net

    @api.depends("line_ids.net", "line_ids.sale_order_id", "expected_net")
    def _compute_lines(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)
            rec.unmatched_line_count = len(rec.line_ids.filtered(lambda l: not l.sale_order_id))
            rec.lines_net = sum(rec.line_ids.mapped("net"))
            rec.lines_difference = rec.expected_net - rec.lines_net if rec.line_ids else 0.0

    def action_match_orders(self):
        """Link each statement line to the channel order with the same reference. Nothing is created or guessed."""
        Order = self.env["sale.order"].sudo()   # sudo: read-only lookup of the channel's own orders by reference
        for rec in self:
            for line in rec.line_ids.filtered(lambda l: not l.sale_order_id):
                order = Order.search([("channel_id", "=", rec.channel_id.id),
                                      ("channel_order_ref", "=", line.channel_order_ref)], limit=1)
                if order:
                    line.sale_order_id = order.id
        return True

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
            rec.action_match_orders()
            rounding = rec.currency_id.rounding
            problems = []
            if rec.unmatched_line_count:
                problems.append(_("%s statement line(s) have no matching order", rec.unmatched_line_count))
            if rec.line_ids and not float_is_zero(rec.lines_difference, precision_rounding=rounding):
                problems.append(_("the order lines do not add up to the statement (difference %s)",
                                  rec.lines_difference))
            if problems and not (rec.variance_note or "").strip():
                raise UserError(_("Explain before confirming: %s.", "; ".join(problems)))
            rec.state = "confirmed"

    def _fields_open_after_confirm(self):
        """Fields that may still change on a confirmed settlement. Extensions add their own system-set links."""
        return {"variance_note"}

    def write(self, vals):
        if any(rec.state == "confirmed" for rec in self) and set(vals) - self._fields_open_after_confirm():
            raise UserError(_("A confirmed settlement is locked."))
        return super().write(vals)

    def unlink(self):
        if any(rec.state == "confirmed" for rec in self):
            raise UserError(_("A confirmed settlement cannot be deleted."))
        return super().unlink()


class PharmaChannelSettlementLine(models.Model):
    """One order as the marketplace statement shows it: what was sold, what the channel kept, what it paid."""
    _name = "pharma.channel.settlement.line"
    _description = "Marketplace settlement: order line"
    _order = "settlement_id, id"

    settlement_id = fields.Many2one("pharma.channel.settlement", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one("res.company", related="settlement_id.company_id", store=True, index=True)
    currency_id = fields.Many2one("res.currency", related="settlement_id.currency_id", store=True)
    channel_id = fields.Many2one("pharma.channel", related="settlement_id.channel_id", store=True, index=True)
    settlement_state = fields.Selection(related="settlement_id.state", store=True, index=True)
    channel_order_ref = fields.Char(string="Channel Order Reference", required=True, index=True)
    sale_order_id = fields.Many2one("sale.order", string="Order", index=True, ondelete="restrict")
    gross = fields.Monetary()
    commission = fields.Monetary(help="As printed on the statement. Never calculated from an assumed rate.")
    fees = fields.Monetary()
    withholding = fields.Monetary(string="Tax Withheld")
    net = fields.Monetary(compute="_compute_net", store=True)

    _ref_unique = models.Constraint("UNIQUE(settlement_id, channel_order_ref)",
                                    "An order appears once on a statement.")

    @api.depends("gross", "commission", "fees", "withholding")
    def _compute_net(self):
        for line in self:
            line.net = line.gross - line.commission - line.fees - line.withholding

    def _check_open(self):
        if any(line.settlement_id.state == "confirmed" for line in self):
            raise UserError(_("A confirmed settlement is locked."))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_open()
        return lines

    def write(self, vals):
        self._check_open()
        return super().write(vals)

    def unlink(self):
        self._check_open()
        return super().unlink()
