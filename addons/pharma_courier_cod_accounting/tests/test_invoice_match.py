from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import AccountingCase


@tagged("post_install", "-at_install", "pharma")
class TestInvoiceMatch(AccountingCase):
    """DEMO / fictional data only. COD lead-to-cash: the cash the courier collected is applied to the parcel's invoice."""

    def _invoice(self, ship, amount=1000.0, post=True):
        product = self.env["product.product"].create({"name": "IM Service", "type": "service"})
        line = self.env["sale.order.line"].create({
            "order_id": ship.sale_order_id.id, "product_id": product.id, "product_uom_qty": 1, "price_unit": amount})
        invoice = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": self.partner.id, "invoice_date": fields.Date.today(),
            "invoice_line_ids": [(0, 0, {"name": "COD order", "quantity": 1, "price_unit": amount,
                                         "sale_line_ids": [(6, 0, [line.id])]})]})
        if post:
            invoice.action_post()
        return invoice

    def _collected(self, trk, declared=1000.0, collected=None, invoice=1000.0, post_entry=True):
        s = self._ship(trk, declared=declared, collected=collected)
        inv = self._invoice(s, amount=invoice) if invoice else None
        s.with_user(self.fin).action_create_collection_entry()
        if post_entry:
            s.collection_move_id.sudo().action_post()
        return s, inv

    def test_state_follows_the_process(self):
        s = self._ship("M0", declared=1000)
        self.assertEqual(s.invoice_match_state, "no_invoice")
        inv = self._invoice(s)
        s.with_user(self.fin).action_create_collection_entry()
        self.assertEqual(s.invoice_ids, inv)
        self.assertEqual(s.invoice_match_state, "awaiting_entry")
        s.collection_move_id.sudo().action_post()
        self.assertEqual(s.invoice_match_state, "unmatched")

    def test_full_collection_settles_the_invoice(self):
        s, inv = self._collected("M1")
        s.with_user(self.fin).action_match_invoices()
        self.assertEqual(s.invoice_match_state, "matched")
        self.assertAlmostEqual(inv.amount_residual, 0.0)
        self.assertIn(inv.payment_state, ("paid", "in_payment"))
        self.assertAlmostEqual(s.collection_matched_amount, 1000.0)
        self.assertAlmostEqual(s.collection_unapplied, 0.0)

    def test_short_collection_leaves_the_invoice_partly_open(self):
        s, inv = self._collected("M2", declared=1000.0, collected=900.0)
        s.with_user(self.fin).action_match_invoices()
        self.assertEqual(s.invoice_match_state, "partial")
        self.assertAlmostEqual(inv.amount_residual, 100.0)
        self.assertEqual(inv.payment_state, "partial")

    def test_over_collection_leaves_a_customer_credit(self):
        s, inv = self._collected("M3", declared=1100.0, collected=1100.0, invoice=1000.0)
        s.with_user(self.fin).action_match_invoices()
        self.assertEqual(s.invoice_match_state, "matched")
        self.assertAlmostEqual(s.collection_unapplied, 100.0)

    def test_matching_twice_changes_nothing(self):
        s, inv = self._collected("M4")
        s.with_user(self.fin).action_match_invoices()
        before = (inv.amount_residual, s.collection_matched_amount)
        s.with_user(self.fin).action_match_invoices()
        self.assertEqual((inv.amount_residual, s.collection_matched_amount), before)

    def test_guards(self):
        s, inv = self._collected("M5", post_entry=False)
        with self.assertRaises(UserError):
            s.with_user(self.fin).action_match_invoices()  # entry still a draft
        s.collection_move_id.sudo().action_post()
        with self.assertRaises(UserError):
            s.with_user(self.ops).action_match_invoices()  # not Finance
        nobody, _ = self._collected("M6", invoice=0, post_entry=True)
        with self.assertRaises(UserError):
            nobody.with_user(self.fin).action_match_invoices()  # no invoice

    def test_a_matched_entry_cannot_be_reversed_until_unmatched(self):
        s, inv = self._collected("M7")
        s.with_user(self.fin).action_match_invoices()
        with self.assertRaises(UserError):
            s.with_user(self.fin)._reverse_entry("wrong parcel", fields.Date.today())
        s.with_user(self.fin).action_unmatch_invoices()
        self.assertAlmostEqual(inv.amount_residual, 1000.0)
        self.assertEqual(s.invoice_match_state, "unmatched")
        reversal = s.with_user(self.fin)._reverse_entry("wrong parcel", fields.Date.today())
        self.assertEqual(reversal.state, "draft")

    def test_unmatch_needs_a_match_and_finance(self):
        s, inv = self._collected("M8")
        with self.assertRaises(UserError):
            s.with_user(self.fin).action_unmatch_invoices()
        s.with_user(self.fin).action_match_invoices()
        with self.assertRaises(UserError):
            s.with_user(self.ops).action_unmatch_invoices()
