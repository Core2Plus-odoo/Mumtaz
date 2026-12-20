from odoo import _, api, fields, models
from odoo.exceptions import UserError

MATCH_STATES = [
    ("no_order", "No sale order"),
    ("no_invoice", "No posted invoice"),
    ("awaiting_entry", "Collection entry not posted"),
    ("unmatched", "Not matched"),
    ("partial", "Partly matched"),
    ("matched", "Matched"),
]


class PharmaCourierShipmentInvoiceMatch(models.Model):
    """Closes the COD lead-to-cash loop: the cash the courier collected is applied to the customer invoice(s) of the
    parcel's own order, with Odoo's native reconciliation, so the invoice shows paid by the courier clearing."""
    _inherit = "pharma.courier.shipment"

    # compute_sudo: Finance reads the match status without Accounting rights; the invoices stay accountant-only in views
    invoice_ids = fields.Many2many("account.move", compute="_compute_invoice_match", compute_sudo=True, string="Customer Invoices")
    invoice_count = fields.Integer(compute="_compute_invoice_match", compute_sudo=True)
    match_currency_id = fields.Many2one("res.currency", compute="_compute_invoice_match", compute_sudo=True)
    invoice_residual = fields.Monetary(compute="_compute_invoice_match", compute_sudo=True, currency_field="match_currency_id",
                                       string="Invoice Still Open")
    collection_matched_amount = fields.Monetary(compute="_compute_invoice_match", compute_sudo=True, currency_field="match_currency_id",
                                                string="Applied to Invoices")
    collection_unapplied = fields.Monetary(compute="_compute_invoice_match", compute_sudo=True, currency_field="match_currency_id",
                                           string="Collected, Not Applied",
                                           help="Cash collected beyond what the invoices asked for stays as a customer credit.")
    invoice_match_state = fields.Selection(MATCH_STATES, compute="_compute_invoice_match", compute_sudo=True, string="Invoice Match")

    # ------------------------------------------------------------------ lookups
    def _customer_invoices(self):
        self.ensure_one()
        # sudo: a Finance Controller has no Accounting rights; this only reads the parcel's own order invoices
        return self.sale_order_id.sudo().invoice_ids.filtered(
            lambda m: m.move_type == "out_invoice" and m.state == "posted")

    def _collection_credit_line(self):
        """The customer-receivable credit of a posted, still-standing collection entry; empty otherwise."""
        self.ensure_one()
        move = self.collection_move_id.sudo()
        if move.state != "posted" or not self.collection_move_open:
            return self.env["account.move.line"]
        return move.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable" and l.credit > 0)

    @api.depends("sale_order_id.invoice_ids.state", "sale_order_id.invoice_ids.amount_residual",
                 "collection_move_id.state", "collection_move_open",
                 "collection_move_id.line_ids.matched_debit_ids")
    def _compute_invoice_match(self):
        currency = self.env.company.currency_id
        for s in self:
            invoices = s._customer_invoices() if s.sale_order_id else self.env["account.move"]
            credit = s._collection_credit_line()
            matched = sum(credit.matched_debit_ids.mapped("amount"))
            s.invoice_ids = invoices
            s.invoice_count = len(invoices)
            s.match_currency_id = currency
            s.invoice_residual = sum(invoices.mapped("amount_residual"))
            s.collection_matched_amount = matched
            s.collection_unapplied = max(sum(credit.mapped("credit")) - matched, 0.0)
            if not s.sale_order_id:
                s.invoice_match_state = "no_order"
            elif not invoices:
                s.invoice_match_state = "no_invoice"
            elif not credit:
                s.invoice_match_state = "awaiting_entry"
            elif currency.is_zero(matched):
                s.invoice_match_state = "unmatched"
            elif currency.is_zero(s.invoice_residual):
                s.invoice_match_state = "matched"
            else:
                s.invoice_match_state = "partial"

    # ------------------------------------------------------------------ actions
    def _require_finance(self, what):
        if not self.env.su and not self.env.user.has_group("pharma_core.group_pharma_finance"):
            raise UserError(_("Only a Finance Controller can %s.", what))

    def action_match_invoices(self):
        """Apply the posted collection credit to the open receivable of the order's posted invoices. Native partial
        reconciliation: a short collection leaves the invoice partly open, an over-collection leaves a customer credit.
        Running it again changes nothing."""
        self._require_finance(_("match collections to invoices"))
        applied = 0
        for s in self:
            if s.collection_move_id.sudo().state != "posted" or not s.collection_move_open:
                raise UserError(_("%s: post the collection entry first.", s.tracking_number))
            invoices = s._customer_invoices()
            if not invoices:
                raise UserError(_("%s: order %s has no posted customer invoice to match.", s.tracking_number,
                                  s.sale_order_id.name))
            credit = s._collection_credit_line()
            partner = credit.partner_id.commercial_partner_id
            debits = invoices.line_ids.filtered(
                lambda l, credit=credit, partner=partner: l.account_id == credit.account_id and not l.reconciled
                and l.debit > 0 and l.partner_id.commercial_partner_id == partner)
            if credit.reconciled or not debits:
                continue
            # sudo: reconciliation needs Accounting rights. The user stays the real one, so the audit trail names
            # the Finance Controller; the entry itself was posted by an accountant, not by this action.
            (credit | debits).sudo().reconcile()
            s.message_post(body=_("Collection applied to invoice(s) %s.", ", ".join(invoices.mapped("name"))))
            applied += 1
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("Invoice match"), "type": "success", "sticky": False,
                           "message": _("%s parcel(s) matched to invoices.", applied)}}

    def action_unmatch_invoices(self):
        """Take the collection credit off the invoices again, for example before the entry is reversed."""
        self._require_finance(_("unmatch a collection from its invoices"))
        for s in self:
            credit = s._collection_credit_line()
            if not credit.matched_debit_ids:
                raise UserError(_("%s is not matched to any invoice.", s.tracking_number))
            credit.sudo().remove_move_reconcile()
            s.message_post(body=_("Collection removed from its invoice(s); they are open again."))

    def action_open_invoices(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "name": _("Customer invoices"), "res_model": "account.move",
                "view_mode": "list,form", "domain": [("id", "in", self.invoice_ids.ids)]}

    def _reverse_entry(self, reason, date):
        """A collection entry that is applied to the parcel's own invoices must be unmatched first, so no invoice
        stays paid by an entry that is being withdrawn. Any other reconciliation an accountant made by hand is left
        alone, as before: that stays the accountant's call."""
        self.ensure_one()
        matched = self._collection_credit_line().matched_debit_ids.debit_move_id.move_id
        if matched & self._customer_invoices():
            raise UserError(_("%s is applied to customer invoices. Unmatch it from them first, then reverse it.",
                              self.collection_move_id.sudo().name))
        return super()._reverse_entry(reason, date)
