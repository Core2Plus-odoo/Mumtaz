from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_is_zero

FINANCE = "pharma_core.group_pharma_finance"
ACCOUNT_FIELDS = {
    "acc_journal_id": "journal",
    "acc_receipt_account_id": "payout receipt account",
    "acc_commission_account_id": "commission account",
    "acc_fees_account_id": "fees account",
    "acc_withholding_account_id": "tax withheld account",
    "acc_difference_account_id": "settlement difference account",
}


class PharmaChannel(models.Model):
    _inherit = "pharma.channel"

    acc_journal_id = fields.Many2one("account.journal", string="Settlement Journal",
                                     domain="[('type', '=', 'general')]")
    acc_receipt_account_id = fields.Many2one("account.account", string="Payout Receipt Account",
                                             help="Where the channel's net payout lands: the bank suspense or a "
                                                  "clearing account that the bank statement then clears.")
    acc_commission_account_id = fields.Many2one("account.account", string="Commission Account")
    acc_fees_account_id = fields.Many2one("account.account", string="Fees Account")
    acc_withholding_account_id = fields.Many2one("account.account", string="Tax Withheld Account")
    acc_difference_account_id = fields.Many2one("account.account", string="Settlement Difference Account",
                                                help="Receives an explained difference between the expected net and "
                                                     "the amount received. Never used without an explanation.")


class PharmaChannelSettlement(models.Model):
    _inherit = "pharma.channel.settlement"

    move_id = fields.Many2one("account.move", string="Journal Entry", readonly=True, copy=False)
    move_state = fields.Selection(related="move_id.state", string="Entry Status")
    applied_amount = fields.Monetary(compute="_compute_applied", string="Applied to Invoices")
    apply_state = fields.Selection(
        [("no_entry", "No entry"), ("draft", "Entry not posted"), ("open", "Not applied"),
         ("partial", "Partly applied"), ("applied", "Applied")], compute="_compute_applied", string="Invoices")
    reversed_move_ids = fields.Many2many("account.move", "pharma_channel_settlement_reversed_move_rel",
                                         "settlement_id", "move_id", string="Reversed Entries", readonly=True,
                                         copy=False)
    entry_reversal_reason = fields.Text(string="Reason for Reversing the Entry", copy=False)
    bank_line_id = fields.Many2one("account.bank.statement.line", string="Bank Statement Line", readonly=True,
                                   copy=False, index=True)

    _bank_line_uniq = models.Constraint("UNIQUE(bank_line_id)", "That bank statement line is already matched to "
                                                               "another settlement.")

    def _fields_open_after_confirm(self):
        return super()._fields_open_after_confirm() | {"move_id", "bank_line_id", "reversed_move_ids",
                                                         "entry_reversal_reason"}

    def _require_finance(self, what):
        if not self.env.su and not self.env.user.has_group(FINANCE):
            raise UserError(_("Only a Finance Controller can %s.", what))

    # ------------------------------------------------------------------ journal entry
    def _receivable_credit_lines(self):
        self.ensure_one()
        move = self.move_id.sudo()
        if move.state != "posted":
            return self.env["account.move.line"]
        return move.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable" and l.credit > 0)

    @api.depends("move_id.state", "move_id.line_ids.matched_debit_ids", "move_id.line_ids.reconciled")
    def _compute_applied(self):
        for rec in self:
            credit = rec._receivable_credit_lines()
            rec.applied_amount = sum(credit.matched_debit_ids.mapped("amount"))
            if not rec.move_id:
                rec.apply_state = "no_entry"
            elif rec.move_id.sudo().state != "posted":
                rec.apply_state = "draft"
            elif credit and all(credit.mapped("reconciled")):
                rec.apply_state = "applied"
            elif rec.applied_amount:
                rec.apply_state = "partial"
            else:
                rec.apply_state = "open"

    def _entry_problem(self):
        self.ensure_one()
        rounding = self.currency_id.rounding
        if self.state != "confirmed":
            return _("the settlement is not confirmed")
        if self.move_id and self.move_id.sudo().state != "cancel":
            return _("it already has a journal entry")
        missing = [label for f, label in ACCOUNT_FIELDS.items() if not self.channel_id[f]]
        if missing:
            return _("channel %(channel)s has no %(what)s", channel=self.channel_id.name, what=", ".join(missing))
        if not self.line_ids:
            return _("it lists no orders, so the customers cannot be credited")
        if self.line_ids.filtered(lambda l: not l.sale_order_id):
            return _("some statement lines have no matching order")
        if float_compare(sum(self.line_ids.mapped("gross")), self.gross_sales, precision_rounding=rounding):
            return _("the order lines do not add up to the statement's gross sales")
        return False

    def _entry_lines(self):
        """Debits: payout received, commission, fees, tax withheld, and any explained difference.
        Credits: each order's customer, with the gross the statement shows for that order."""
        self.ensure_one()
        ch = self.channel_id
        ref = _("Settlement %(name)s (%(channel)s)", name=self.name, channel=ch.name)
        rows = []

        def add(account, amount, label, partner=False, statement_line=False):
            if float_is_zero(amount, precision_rounding=self.currency_id.rounding):
                return
            rows.append((0, 0, {"account_id": account.id, "name": "%s: %s" % (ref, label),
                                "partner_id": partner and partner.id,
                                "pharma_settlement_line_id": statement_line and statement_line.id,
                                "debit": amount if amount > 0 else 0.0, "credit": -amount if amount < 0 else 0.0}))
        add(ch.acc_receipt_account_id, self.received_net, _("net payout"))
        add(ch.acc_commission_account_id, self.commission, _("commission"))
        add(ch.acc_fees_account_id, self.fees, _("fees"))
        add(ch.acc_withholding_account_id, self.withholding, _("tax withheld"))
        add(ch.acc_difference_account_id, self.expected_net - self.received_net, _("difference"))
        for line in self.line_ids:
            partner = line.sale_order_id.sudo().partner_invoice_id.commercial_partner_id
            receivable = partner.with_company(self.company_id).sudo().property_account_receivable_id
            add(receivable, -line.gross, line.channel_order_ref, partner, line)
        return rows

    def action_create_entry(self):
        self._require_finance(_("create a settlement entry"))
        for rec in self:
            problem = rec._entry_problem()
            if problem:
                raise UserError(_("No entry for %(name)s: %(problem)s.", name=rec.name, problem=problem))
            # sudo: a Finance Controller has no Accounting rights. The entry is a DRAFT for an accountant to post.
            move = self.env["account.move"].sudo().create({
                "move_type": "entry", "journal_id": rec.channel_id.acc_journal_id.id, "date": rec.date_to,
                "ref": _("Settlement %s", rec.name), "company_id": rec.company_id.id, "line_ids": rec._entry_lines()})
            rec.move_id = move.id
            rec.message_post(body=_("Draft journal entry created. An accountant posts it."))
        return True

    def action_reverse_entry(self):
        """Undo a wrong settlement entry so a corrected one can be created. A draft is deleted; a posted entry is
        reversed by a new entry dated today, never edited. Needs a reason, and nothing applied to invoices."""
        self._require_finance(_("reverse a settlement entry"))
        for rec in self:
            move = rec.move_id.sudo()
            if not move or move.state == "cancel":
                raise UserError(_("%s has no journal entry to reverse.", rec.name))
            reason = (rec.entry_reversal_reason or "").strip()
            if not reason:
                raise UserError(_("%s: give the reason for reversing the entry first.", rec.name))
            if rec._receivable_credit_lines().filtered("matched_debit_ids"):
                raise UserError(_("%s is applied to invoices. Take it off the invoices first.", rec.name))
            if move.state == "draft":
                # sudo: a Finance Controller has no Accounting rights; only the draft this record created is deleted
                move.unlink()
                rec.message_post(body=_("Draft journal entry deleted. Reason: %s", reason))
            else:
                # sudo: as above. Odoo's own reversal posts the opposite entry and ties the two together.
                move._reverse_moves([{"date": fields.Date.context_today(rec),
                                      "ref": _("Reversal of settlement %s", rec.name)}], cancel=True)
                rec.sudo().reversed_move_ids = [(4, move.id)]   # sudo: link to an entry Finance cannot read
                rec.message_post(body=_("Journal entry %(entry)s reversed. Reason: %(reason)s",
                                        entry=move.name, reason=reason))
            rec.write({"move_id": False, "entry_reversal_reason": False})
        return True

    # ------------------------------------------------------------------ invoices
    def _order_invoice_debits(self, credit_line):
        order = credit_line.pharma_settlement_line_id.sale_order_id.sudo()
        invoices = order.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted")
        return invoices.line_ids.filtered(
            lambda l: l.account_id == credit_line.account_id and not l.reconciled and l.debit > 0
            and l.partner_id.commercial_partner_id == credit_line.partner_id.commercial_partner_id)

    def action_apply_to_invoices(self):
        """Apply each order's credit to that order's own posted invoices with Odoo's reconciliation."""
        self._require_finance(_("apply a settlement to invoices"))
        for rec in self:
            if rec.move_id.sudo().state != "posted":
                raise UserError(_("%s: post the journal entry first.", rec.name))
            applied = 0
            for credit in rec._receivable_credit_lines().filtered(lambda l: not l.reconciled):
                debits = rec._order_invoice_debits(credit)
                if debits:
                    # sudo: reconciliation needs Accounting rights; the entry was posted by an accountant
                    (credit | debits).sudo().reconcile()
                    applied += 1
            rec.message_post(body=_("Applied to the invoices of %s order(s).", applied))
        return True

    def action_unapply_from_invoices(self):
        self._require_finance(_("take a settlement off its invoices"))
        for rec in self:
            credit = rec._receivable_credit_lines().filtered("matched_debit_ids")
            if not credit:
                raise UserError(_("%s is not applied to any invoice.", rec.name))
            credit.sudo().remove_move_reconcile()
            rec.message_post(body=_("Removed from its invoices; they are open again."))

    def action_open_entry(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "account.move", "view_mode": "form",
                "res_id": self.move_id.id}

    # ------------------------------------------------------------------ bank
    def action_match_bank(self):
        """Tie the payout to the one incoming bank line that quotes the statement reference. On a draft the amount
        received is taken from the bank; on a confirmed settlement the bank must show the recorded amount."""
        self._require_finance(_("match a settlement to the bank"))
        Line = self.env["account.bank.statement.line"].sudo()   # sudo: read incoming bank lines of the own company
        for rec in self.filtered(lambda r: not r.bank_line_id):
            taken = self.sudo().search([("bank_line_id", "!=", False)]).bank_line_id
            lines = Line.search([("company_id", "=", rec.company_id.id), ("amount", ">", 0),
                                 ("payment_ref", "ilike", rec.name), ("id", "not in", taken.ids)])
            if len(lines) != 1:
                rec.message_post(body=_("%s bank line(s) quote %s. Not matched.", len(lines), rec.name))
                continue
            if rec.state == "confirmed":
                if float_compare(lines.amount, rec.received_net, precision_rounding=rec.currency_id.rounding):
                    raise UserError(_(
                        "%(name)s: the bank shows %(bank)s but the settlement was confirmed with %(recorded)s received.",
                        name=rec.name, bank=lines.amount, recorded=rec.received_net))
                rec.bank_line_id = lines.id
            else:
                rec.write({"bank_line_id": lines.id, "received_net": lines.amount})
            rec.message_post(body=_("Matched to bank line of %(date)s, %(amount)s.", date=lines.date,
                                    amount=lines.amount))
        return True


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    pharma_settlement_line_id = fields.Many2one(
        "pharma.channel.settlement.line", string="Channel Statement Line", readonly=True, copy=False, index=True,
        ondelete="set null", help="The order on a marketplace statement that this customer credit pays.")
