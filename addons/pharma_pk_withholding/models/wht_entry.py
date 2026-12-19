from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from odoo.addons.pharma_pk_tax_core.models.pharma_tax_rule import AUTHORITIES, TAX_TYPES

WHT_TYPES = [t for t in TAX_TYPES if t[0] not in ("SALES_TAX_OUTPUT", "PROVINCIAL_SERVICE_TAX")]
DIRECTIONS = [
    ("suffered", "Withheld from us (a tax credit)"),
    ("deducted", "Withheld by us (payable to the authority)"),
]
STATES = [
    ("open", "No evidence yet"),
    ("evidenced", "Evidence recorded"),
    ("reported", "Reported in a return or statement"),
    ("cancelled", "Cancelled"),
]
TAX_GROUPS = ("pharma_core.group_pharma_dept_tax", "pharma_core.group_pharma_finance")


class PharmaWhtEntry(models.Model):
    """One withholding fact. For tax withheld FROM the business the evidence is the agent's certificate or payment
    receipt (CPR) and the entry ends when the credit is claimed in a return. For tax withheld BY the business the
    evidence is the deposit receipt and the entry ends when it is included in the withholding statement."""
    _name = "pharma.wht.entry"
    _description = "Withholding tax register entry"
    _inherit = ["mail.thread", "pharma.company.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(readonly=True, copy=False, default="/")
    direction = fields.Selection(DIRECTIONS, required=True, default="suffered", index=True, tracking=True)
    authority = fields.Selection(AUTHORITIES, required=True, default="fbr", index=True, tracking=True)
    tax_type = fields.Selection(WHT_TYPES, string="Withholding Type", index=True, tracking=True,
                                help="Empty means not classified yet. An entry cannot be evidenced until it is.")
    partner_id = fields.Many2one("res.partner", string="Withholding Agent / Vendor", index=True, tracking=True,
                                 help="Who withheld the tax from us, or the vendor we withheld it from.")
    partner_ntn = fields.Char(related="partner_id.vat", string="NTN")
    partner_atl_status = fields.Selection(related="partner_id.pharma_atl_status", string="ATL Status")
    date = fields.Date(required=True, default=fields.Date.context_today, index=True, tracking=True)
    base = fields.Monetary(string="Amount the Tax Was Taken On", tracking=True)
    amount = fields.Monetary(string="Tax Withheld", required=True, tracking=True)
    effective_rate = fields.Float(string="Works Out At %", compute="_compute_rate", digits=(8, 4))
    origin = fields.Char(string="Source", readonly=True, help="Courier slip, marketplace statement or bill reference.")
    remittance_line_id = fields.Many2one("pharma.courier.remittance.line", readonly=True, index=True,
                                         ondelete="restrict")
    settlement_line_id = fields.Many2one("pharma.channel.settlement.line", readonly=True, index=True,
                                         ondelete="restrict")
    move_id = fields.Many2one("account.move", string="Vendor Bill / Entry", index=True, ondelete="restrict")
    # what the law expects, when Tax has approved a rule for this case
    tax_class = fields.Char(string="Tax Class Key", readonly=True)
    rule_id = fields.Many2one("pharma.tax.rule", string="Approved Rule", readonly=True)
    expected_amount = fields.Monetary(string="Expected by the Approved Rule", readonly=True)
    variance = fields.Monetary(compute="_compute_variance", store=True, string="Withheld less Expected")
    rule_note = fields.Char(string="Rule Check", readonly=True)
    # evidence and reporting
    evidence_ref = fields.Char(string="Certificate / CPR No.", copy=False, tracking=True)
    evidence_date = fields.Date(string="Evidence Date", copy=False, tracking=True)
    period = fields.Char(string="Return / Statement Period", copy=False, tracking=True,
                         help="The return in which the credit was claimed, or the withholding statement that "
                              "included the deduction. For example 2026-11 or 2026-Q2.")
    due_date = fields.Date(string="Deposit Due", help="For tax withheld by us: the date the law requires the deposit "
                                                      "by. Entered by Tax; not calculated.")
    state = fields.Selection(STATES, default="open", required=True, index=True, tracking=True, copy=False)
    is_demo = fields.Boolean(string="DEMO")

    _remittance_type_unique = models.Constraint(
        "UNIQUE(remittance_line_id, tax_type)", "This courier deduction is already in the register.")
    _settlement_type_unique = models.Constraint(
        "UNIQUE(settlement_line_id, direction)", "This marketplace deduction is already in the register.")

    @api.depends("base", "amount")
    def _compute_rate(self):
        for e in self:
            e.effective_rate = e.amount / e.base * 100.0 if e.base else 0.0

    @api.depends("amount", "expected_amount", "rule_id")
    def _compute_variance(self):
        for e in self:
            e.variance = e.amount - e.expected_amount if e.rule_id else 0.0

    @api.constrains("amount", "base")
    def _check_amounts(self):
        for e in self:
            if e.amount < 0 or e.base < 0:
                raise ValidationError(_("Amounts in the withholding register cannot be negative."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].sudo().next_by_code("pharma.wht.entry") or "/"
        return super().create(vals_list)

    # ------------------------------------------------------------------ rule check
    def _check_against_rule(self, tax_class):
        """Fill what the approved rule expects. Without a class key, an ATL check or an approved rule nothing is
        filled and the reason is noted: the register never invents a rate."""
        Rule = self.env["pharma.tax.rule"]
        for e in self:
            vals = {"tax_class": tax_class or False, "rule_id": False, "expected_amount": 0.0}
            if not tax_class:
                vals["rule_note"] = _("No tax class key configured for this source.")
            elif not e.tax_type:
                vals["rule_note"] = _("Withholding type not classified.")
            else:
                # our own status decides the rate when tax is withheld from us; the vendor's when we withhold
                subject = e.company_id.partner_id if e.direction == "suffered" else e.partner_id
                status = subject._pharma_taxpayer_status() if subject else None
                if not status:
                    vals["rule_note"] = _("Active Taxpayers List status of %s not checked.",
                                          subject.display_name if subject else _("the taxpayer"))
                else:
                    res = Rule.resolve_class(tax_class, e.date, e.base, e.tax_type, e.authority, status)
                    if res["resolution"] == "resolved":
                        vals.update(rule_id=res["rule"].id, expected_amount=res["amount"],
                                    rule_note=_("Checked against rule %s.", res["rule"].name))
                    else:
                        vals["rule_note"] = res["reason"]
            e.with_context(pharma_wht_system=True).write(vals)

    # ------------------------------------------------------------------ lifecycle
    def _require_tax(self, what):
        if not self.env.su and not any(self.env.user.has_group(g) for g in TAX_GROUPS):
            raise UserError(_("Only the Tax department or a Finance Controller can %s.", what))

    def action_record_evidence(self):
        self._require_tax(_("record withholding evidence"))
        for e in self:
            if e.state != "open":
                raise UserError(_("%s is not waiting for evidence.", e.name))
            if not e.tax_type:
                raise UserError(_("%s: classify the withholding type first.", e.name))
            if not e.partner_id:
                raise UserError(_("%s: set the withholding agent or vendor first.", e.name))
            if not (e.evidence_ref or "").strip() or not e.evidence_date:
                raise UserError(_("%s: enter the certificate or CPR number and its date first.", e.name))
        self.with_context(pharma_wht_system=True).write({"state": "evidenced"})

    def action_mark_reported(self):
        self._require_tax(_("mark withholding as reported"))
        for e in self:
            if e.state != "evidenced":
                raise UserError(_("%s has no evidence recorded. Tax without evidence is not reported.", e.name))
            if not (e.period or "").strip():
                raise UserError(_("%s: enter the return or statement period first.", e.name))
        self.with_context(pharma_wht_system=True).write({"state": "reported"})

    def action_reopen(self):
        if not self.env.su and not self.env.user.has_group("pharma_core.group_pharma_tax_approver"):
            raise UserError(_("Only a Tax Approver can reopen a withholding entry."))
        for e in self:
            if e.state not in ("evidenced", "reported"):
                raise UserError(_("%s is not evidenced or reported.", e.name))
            e.message_post(body=_("Reopened by %s.", self.env.user.name))
        self.with_context(pharma_wht_system=True).write({"state": "open", "period": False})

    LOCKED = {"direction", "authority", "tax_type", "partner_id", "date", "base", "amount", "evidence_ref",
              "evidence_date", "move_id"}

    def write(self, vals):
        if not self.env.context.get("pharma_wht_system"):
            if "state" in vals:
                raise UserError(_("Use the buttons to move a withholding entry on."))
            touched = self.LOCKED & set(vals)
            if touched and any(e.state != "open" for e in self):
                raise UserError(_("An evidenced or reported withholding entry is locked. Reopen it to correct it."))
            if {"base", "amount"} & set(vals) and any(e.remittance_line_id or e.settlement_line_id for e in self):
                raise UserError(_("These amounts come from the courier slip or marketplace statement. Correct them "
                                  "there."))
        return super().write(vals)

    def unlink(self):
        if any(e.state != "open" or e.remittance_line_id or e.settlement_line_id for e in self):
            raise UserError(_("Only an open, manually entered withholding entry can be deleted."))
        return super().unlink()
