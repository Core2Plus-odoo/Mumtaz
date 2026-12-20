from odoo.exceptions import UserError
from odoo.tests import tagged

from . import test_invoice_match as im
from .common import AccountingCase


@tagged("post_install", "-at_install", "pharma")
class TestReturnRefund(AccountingCase):
    """DEMO / fictional data only. A COD parcel returned after the cash was collected: credit note, then refund."""
    _invoice = im.TestInvoiceMatch._invoice
    _collected = im.TestInvoiceMatch._collected

    def _returned(self, trk, invoice=1000.0):
        s = self._ship(trk, declared=1000, state="returned")
        inv = self._invoice(s, amount=invoice) if invoice else None
        return s, inv

    def _refresh(self, s):
        s.invalidate_recordset(["refund_move_ids", "return_refund_state"])

    def test_only_a_returned_cod_parcel_with_cash_needs_a_refund(self):
        s, _inv = self._returned("RR0")
        self.assertEqual(s.return_refund_state, "to_refund")
        delivered = self._ship("RR0-D", declared=1000)
        self.assertFalse(delivered.return_refund_state)
        with self.assertRaises(UserError):
            delivered.with_user(self.fin).action_create_return_refund()

    def test_finance_raises_a_draft_credit_note(self):
        s, inv = self._returned("RR1")
        s.with_user(self.fin).action_create_return_refund()
        note = s.refund_move_ids
        self.assertEqual(len(note), 1)
        self.assertEqual((note.move_type, note.state, note.reversed_entry_id), ("out_refund", "draft", inv))
        self.assertAlmostEqual(note.amount_total, 1000.0)
        self.assertEqual(s.return_refund_state, "draft")
        self.assertAlmostEqual(inv.amount_residual, 1000.0)  # nothing is posted or paid by this step

    def test_finance_can_read_the_refund_state_without_accounting_rights(self):
        s, _inv = self._returned("RR6")
        self.assertFalse(self.fin.has_group("account.group_account_invoice"))
        self.assertEqual(s.with_user(self.fin).return_refund_state, "to_refund")
        self.assertEqual(s.with_user(self.fin).invoice_match_state, "awaiting_entry")
        s.with_user(self.fin).action_create_return_refund()
        s.invalidate_recordset()
        self.assertEqual(s.with_user(self.fin).return_refund_state, "draft")

    def test_guards(self):
        s, _inv = self._returned("RR2")
        with self.assertRaises(UserError):
            s.with_user(self.ops).action_create_return_refund()  # not Finance
        s.with_user(self.fin).action_create_return_refund()
        with self.assertRaises(UserError):
            s.with_user(self.fin).action_create_return_refund()  # never a second credit note
        bare, _none = self._returned("RR3", invoice=0)
        with self.assertRaises(UserError):
            bare.with_user(self.fin).action_create_return_refund()  # nothing to credit

    def test_posting_the_credit_note_reverses_the_tax_event_once(self):
        if "pharma.tax.event" not in self.env:
            self.skipTest("pharma_pk_tax_core not installed")
        Event = self.env["pharma.tax.event"].sudo()
        s, _inv = self._returned("RR4")
        original = Event.create({"order_ref": "RR4", "channel": "odoo_website", "settlement_ref": "RR4-SET",
                                 "tax_type": "SALES_TAX_OUTPUT", "base": 1000.0, "amount": 100.0})
        other = Event.create({"order_ref": "RR-OTHER", "channel": "odoo_website", "settlement_ref": "X",
                              "tax_type": "SALES_TAX_OUTPUT", "base": 500.0, "amount": 50.0})
        s.with_user(self.fin).action_create_return_refund()
        self.assertFalse(Event.search([("reversal_of", "=", original.id)]))  # a draft reverses nothing
        s.refund_move_ids.sudo().action_post()
        reversal = Event.search([("reversal_of", "=", original.id)])
        self.assertEqual(len(reversal), 1)
        self.assertEqual((reversal.kind, reversal.base, reversal.amount), ("reversal", -1000.0, -100.0))
        self.assertEqual((original.base, original.amount), (1000.0, 100.0))  # the original is never edited
        self.assertFalse(Event.search([("reversal_of", "=", other.id)]))
        self._refresh(s)
        self.assertEqual(s.return_refund_state, "posted")
        s.refund_move_ids.sudo()._pharma_reverse_return_tax_events()  # running again adds nothing
        self.assertEqual(Event.search_count([("reversal_of", "=", original.id)]), 1)

    def test_refunded_only_when_the_books_show_the_cash_went_back(self):
        # delivered, cash collected and applied to the invoice ... then the parcel comes back
        s, inv = self._collected("RR5")
        s.with_user(self.fin).action_match_invoices()
        self.assertIn(inv.payment_state, ("paid", "in_payment"))
        s.state = "returned"
        self._refresh(s)
        self.assertEqual(s.return_refund_state, "to_refund")
        s.with_user(self.fin).action_create_return_refund()
        note = s.refund_move_ids.sudo()
        note.action_post()
        self._refresh(s)
        self.assertEqual(s.return_refund_state, "posted")     # credit note open: the customer is still owed cash
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=note.ids).create({}).action_create_payments()
        self._refresh(s)
        self.assertIn(note.payment_state, ("paid", "in_payment"))
        self.assertEqual(s.return_refund_state, "refunded")

    def test_cash_never_booked_is_never_shown_as_refunded(self):
        s, _inv = self._returned("RR6")                         # no collection entry was ever posted
        s.with_user(self.fin).action_create_return_refund()
        s.refund_move_ids.sudo().action_post()                  # Odoo offsets the credit note against the invoice
        self._refresh(s)
        self.assertEqual(s.return_refund_state, "posted")
