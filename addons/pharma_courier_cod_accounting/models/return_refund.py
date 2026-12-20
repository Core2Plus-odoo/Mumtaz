from odoo import _, api, fields, models
from odoo.exceptions import UserError

REFUND_STATES = [
    ("to_refund", "Refund to raise"),
    ("draft", "Credit note drafted"),
    ("posted", "Credit note posted, refund not complete"),
    ("refunded", "Refunded"),
]


class PharmaCourierShipmentReturnRefund(models.Model):
    """A COD parcel that comes back after the cash was collected: the customer is refunded. Finance raises a DRAFT
    credit note against the parcel's invoice; an accountant posts it and pays the refund with Odoo's own Register
    Payment. When the credit note is posted, the order's tax events are reversed by new events, never edited."""
    _inherit = "pharma.courier.shipment"

    # compute_sudo: the state is read by Finance, who has no Accounting rights; the credit notes themselves are still
    # only shown to accountants (see the view).
    refund_move_ids = fields.Many2many("account.move", compute="_compute_return_refund", string="Credit Notes",
                                       compute_sudo=True)
    return_refund_state = fields.Selection(REFUND_STATES, compute="_compute_return_refund", string="Return Refund",
                                           compute_sudo=True)

    def _needs_return_refund(self):
        self.ensure_one()
        return self.state == "returned" and self.payment_mode == "cod" and self.cod_collected > 0

    def _return_credit_notes(self):
        self.ensure_one()
        # sudo: a Finance Controller has no Accounting rights; this only reads the parcel's own credit notes
        return self.env["account.move"].sudo().search([
            ("pharma_return_shipment_id", "=", self.id), ("state", "!=", "cancel")]) if self.id else \
            self.env["account.move"]

    @api.depends("state", "payment_mode", "cod_collected")
    def _compute_return_refund(self):
        for s in self:
            notes = s._return_credit_notes()
            s.refund_move_ids = notes
            if not notes:
                s.return_refund_state = "to_refund" if s._needs_return_refund() else False
            elif any(n.state == "draft" for n in notes):
                s.return_refund_state = "draft"
            else:
                # Refunded means the books show it: every credit note is settled AND the cash the courier collected
                # is no longer sitting on the customer's account. Without a posted collection entry the cash was
                # never booked, so the parcel cannot be shown as refunded.
                settled = all(n.payment_state in ("paid", "in_payment", "reversed") for n in notes)
                credit = s._collection_credit_line()
                cash_cleared = bool(credit) and all(credit.mapped("reconciled"))
                s.return_refund_state = "refunded" if settled and cash_cleared else "posted"

    def action_create_return_refund(self):
        """Draft one credit note per posted invoice of the parcel's order. Nothing is posted and no cash moves here."""
        if not self.env.su and not self.env.user.has_group("pharma_core.group_pharma_finance"):
            raise UserError(_("Only a Finance Controller can raise a return refund."))
        for s in self:
            if not s._needs_return_refund():
                raise UserError(_("%s is not a returned COD parcel with cash collected.", s.tracking_number))
            if s._return_credit_notes():
                raise UserError(_("%s already has a credit note for its return.", s.tracking_number))
            invoices = s._customer_invoices()
            if not invoices:
                raise UserError(_("%s: order %s has no posted customer invoice to credit.", s.tracking_number,
                                  s.sale_order_id.name or s.order_ref or ""))
            # sudo: creating a credit note needs Accounting rights. It is created as a DRAFT with Odoo's own
            # reversal; an accountant reviews and posts it. The real user stays on the audit trail.
            notes = invoices.sudo()._reverse_moves(default_values_list=[{
                "ref": _("Return of parcel %s", s.tracking_number),
                "invoice_date": fields.Date.context_today(s),
                "pharma_return_shipment_id": s.id,
            } for _inv in invoices], cancel=False)
            s.message_post(body=_("Return refund: credit note(s) drafted for %s. An accountant posts them and "
                                  "pays the refund.", ", ".join(invoices.mapped("name"))))
            notes.invalidate_recordset()
        self.invalidate_recordset(["refund_move_ids", "return_refund_state"])
        return True

    def action_open_return_refunds(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "name": _("Return credit notes"), "res_model": "account.move",
                "view_mode": "list,form", "domain": [("id", "in", self.refund_move_ids.ids)]}


class AccountMoveReturnRefund(models.Model):
    _inherit = "account.move"

    pharma_return_shipment_id = fields.Many2one(
        "pharma.courier.shipment", string="Returned Parcel", readonly=True, copy=False, index=True,
        help="Set on a credit note raised for a returned COD parcel.")

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        posted.filtered("pharma_return_shipment_id")._pharma_reverse_return_tax_events()
        return posted

    def _pharma_reverse_return_tax_events(self):
        """The sale no longer stands, so its tax events are reversed by new events. Each event is reversed once."""
        if "pharma.tax.event" not in self.env:
            return
        # sudo: tax events are written by the system only; the accountant posting the credit note is not in Tax
        Event = self.env["pharma.tax.event"].sudo()
        for move in self:
            shipment = move.pharma_return_shipment_id.sudo()
            refs = [r for r in {shipment.order_ref, shipment.sale_order_id.name,
                                shipment.sale_order_id.client_order_ref} if r]
            if not refs:
                continue
            originals = Event.search([("order_ref", "in", refs), ("kind", "=", "original")])
            already = Event.search([("reversal_of", "in", originals.ids)]).reversal_of
            todo = originals - already
            if todo:
                todo.action_reverse()
                shipment.message_post(body=_("%s tax event(s) reversed for the returned order.", len(todo)))
