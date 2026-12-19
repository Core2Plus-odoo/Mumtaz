from odoo import _, fields, models
from odoo.exceptions import UserError

FINANCE = "pharma_core.group_pharma_finance"


class PharmaCourierRemittanceBankMatch(models.Model):
    """The amount received at the bank is taken from the imported bank statement line that carries the courier's
    slip reference, instead of being typed. One bank line belongs to one remittance. Nothing is guessed: no line,
    or more than one, means no match."""
    _inherit = "pharma.courier.remittance"

    bank_line_id = fields.Many2one("account.bank.statement.line", string="Bank Statement Line", readonly=True,
                                   copy=False, index=True, tracking=True)
    bank_line_date = fields.Date(related="bank_line_id.date", string="Bank Date")

    _bank_line_uniq = models.Constraint("UNIQUE(bank_line_id)", "That bank statement line is already matched to "
                                                               "another remittance.")

    def _require_finance_bank(self):
        if not self.env.su and not self.env.user.has_group(FINANCE):
            raise UserError(_("Only a Finance Controller can match remittances to the bank."))

    def _bank_candidates(self):
        self.ensure_one()
        taken = self.sudo().search([("bank_line_id", "!=", False)]).bank_line_id
        # sudo: a Finance Controller has no Accounting rights; this reads incoming bank lines of the own company
        return self.env["account.bank.statement.line"].sudo().search([
            ("company_id", "=", self.company_id.id), ("amount", ">", 0),
            ("payment_ref", "ilike", self.slip_ref), ("id", "not in", taken.ids)])

    def action_match_bank(self):
        """Link each remittance to the one incoming bank line that quotes its slip reference and take the bank
        amount from it. The existing bank-variance check then compares it with the slip."""
        self._require_finance_bank()
        matched = unclear = missing = 0
        for r in self:
            if r.bank_line_id:
                continue
            if r.state != "posted" or r.run_id:
                raise UserError(_("%s must be posted and not yet reconciled to be matched to the bank.",
                                  r.display_name))
            lines = r._bank_candidates()
            if len(lines) == 1:
                r.with_context(pharma_bank_match=True).write({"bank_line_id": lines.id, "bank_amount": lines.amount})
                r.message_post(body=_("Matched to bank line of %(date)s, %(amount)s (%(ref)s).", date=lines.date,
                                      amount=lines.amount, ref=lines.payment_ref))
                matched += 1
            elif lines:
                r.message_post(body=_("%s bank lines quote slip %s. Not matched: pick the right one by hand.",
                                      len(lines), r.slip_ref))
                unclear += 1
            else:
                missing += 1
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("Bank matching"), "type": "success" if matched else "warning", "sticky": False,
                           "message": _("%(m)s matched, %(u)s with several candidates, %(n)s not found at the bank.",
                                        m=matched, u=unclear, n=missing)}}

    def action_unmatch_bank(self):
        self._require_finance_bank()
        for r in self:
            if not r.bank_line_id:
                raise UserError(_("%s is not matched to a bank line.", r.display_name))
            if r.run_id:
                raise UserError(_("%s is already reconciled. Reopen the reconciliation before unmatching the bank.",
                                  r.display_name))
            r.with_context(pharma_bank_match=True).write({"bank_line_id": False, "bank_amount": 0.0})
            r.message_post(body=_("Bank match removed."))

    def write(self, vals):
        if "bank_amount" in vals and not self.env.context.get("pharma_bank_match") \
                and any(r.bank_line_id for r in self):
            raise UserError(_("The bank amount comes from the matched bank statement line. Unmatch it to change it."))
        return super().write(vals)
