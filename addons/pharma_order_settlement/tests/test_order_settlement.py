from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import tagged

from odoo.addons.pharma_courier_cod_accounting.tests.common import AccountingCase


@tagged("post_install", "-at_install", "pharma", "pharma_order_settlement")
class TestOrderSettlement(AccountingCase):
    """DEMO / fictional data only. The board reads orders, parcels, remittances, channel statements and invoices
    and says where each order stands."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.item = cls.env["product.product"].create({"name": "OS Service", "type": "service"})
        cls.channel = cls.env["pharma.channel"].create({"name": "OS Market", "code": "OSM",
                                                        "channel_type": "marketplace_dropship"})
        cls.n = 0

    def _sale(self, amount=1000.0, channel=False):
        """A confirmed order. The state is set directly: order confirmation rules are tested in their own modules."""
        type(self).n += 1
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id, "channel_id": channel and channel.id,
            "channel_order_ref": "OS-CH-%s" % self.n if channel else False,
            "order_line": [(0, 0, {"product_id": self.item.id, "product_uom_qty": 1, "price_unit": amount,
                                   "tax_ids": [(5, 0, 0)]})]})
        order.state = "sale"
        return order

    def _invoice(self, order):
        line = order.order_line[0]
        invoice = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": self.partner.id, "invoice_date": fields.Date.today(),
            "invoice_line_ids": [(0, 0, {"name": "order", "quantity": 1, "price_unit": line.price_unit,
                                         "tax_ids": [(5, 0, 0)], "sale_line_ids": [(6, 0, line.ids)]})]})
        invoice.action_post()
        return invoice

    def _parcel(self, order, trk, **kw):
        ship = self._ship(trk, with_order=False, sale_order_id=order.id, order_ref=order.name, **kw)
        self.assertEqual(ship.sale_order_id, order)
        return ship

    def _row(self, order):
        self.env.flush_all()
        self.env["pharma.order.settlement"].invalidate_model()
        row = self.env["pharma.order.settlement"].search([("order_id", "=", order.id)])
        self.assertEqual(len(row), 1)
        return row

    def test_draft_orders_are_not_on_the_board(self):
        draft = self.env["sale.order"].create({"partner_id": self.partner.id})
        self.env.flush_all()
        self.assertFalse(self.env["pharma.order.settlement"].search([("order_id", "=", draft.id)]))

    def test_direct_order_from_not_invoiced_to_settled(self):
        order = self._sale()
        row = self._row(order)
        self.assertEqual((row.stage, row.route, row.logistics_state), ("not_invoiced", "direct", "none"))
        invoice = self._invoice(order)
        row = self._row(order)
        self.assertEqual(row.stage, "awaiting_payment")
        self.assertAlmostEqual(row.amount_residual, 1000.0)
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids).create({}).action_create_payments()
        if invoice.payment_state == "paid":            # some bank journals leave the invoice "in payment"
            self.assertEqual(self._row(order).stage, "settled")

    def test_cod_order_walks_through_every_stage(self):
        order = self._sale()
        self._invoice(order)
        parcel = self._parcel(order, "OS-COD-1", state="in_transit", collected=0.0, days_ago=None)
        row = self._row(order)
        self.assertEqual((row.route, row.stage, row.logistics_state), ("cod", "awaiting_delivery", "in_transit"))

        parcel.write({"state": "delivered", "cod_collected": 1000.0, "date_delivered": self.today})
        row = self._row(order)
        self.assertEqual((row.stage, row.logistics_state), ("with_courier", "delivered"))
        self.assertAlmostEqual(row.cod_outstanding, 1000.0)

        self._remit("OS-SLIP-1", [(parcel, 1000.0, {"deduction_freight": 100.0})])
        row = self._row(order)
        self.assertEqual(row.stage, "to_apply")        # the courier paid, the invoice is still open
        self.assertAlmostEqual(row.cod_net_received, 900.0)
        self.assertAlmostEqual(row.cod_outstanding, 0.0)

        parcel.with_user(self.fin).action_create_collection_entry()
        parcel.collection_move_id.sudo().action_post()
        parcel.with_user(self.fin).action_match_invoices()
        row = self._row(order)
        self.assertEqual(row.stage, "settled")
        self.assertAlmostEqual(row.amount_residual, 0.0)

    def test_returned_parcel_is_shown_as_returned(self):
        order = self._sale()
        self._invoice(order)
        self._parcel(order, "OS-COD-2", state="returned")
        row = self._row(order)
        self.assertEqual((row.stage, row.logistics_state), ("returned", "returned"))

    def test_channel_order_waits_for_a_confirmed_statement(self):
        order = self._sale(channel=self.channel)
        self._invoice(order)
        self.assertEqual(self._row(order).stage, "awaiting_channel")
        statement = self.env["pharma.channel.settlement"].with_user(self.fin).create({
            "name": "OS-ST-1", "channel_id": self.channel.id, "date_from": "2026-01-01", "date_to": "2026-01-31",
            "gross_sales": 1000, "commission": 100, "received_net": 900,
            "line_ids": [(0, 0, {"channel_order_ref": order.channel_order_ref, "gross": 1000, "commission": 100})]})
        statement.action_match_orders()
        row = self._row(order)
        self.assertEqual((row.route, row.stage), ("channel", "awaiting_channel"))   # a draft statement pays nothing
        self.assertAlmostEqual(row.channel_pending, 900.0)
        statement.action_confirm()
        row = self._row(order)
        self.assertEqual(row.stage, "to_apply")
        self.assertAlmostEqual(row.channel_settled, 900.0)
        self.assertAlmostEqual(row.channel_pending, 0.0)

    def test_board_is_read_only_and_for_finance_and_management(self):
        order = self._sale()
        row = self._row(order)
        self.assertTrue(self.env["pharma.order.settlement"].with_user(self.fin).search([("order_id", "=", order.id)]))
        with self.assertRaises(AccessError):
            self.env["pharma.order.settlement"].with_user(self.ops).search([])   # Logistics does not see finance
        with self.assertRaises(AccessError):
            row.with_user(self.fin).write({"stage": "settled"})

    def test_channel_performance_adds_up_per_channel(self):
        first, second = self._sale(1000.0, channel=self.channel), self._sale(500.0, channel=self.channel)
        self._invoice(first)
        self._invoice(second)
        direct = self._sale(300.0)
        self._invoice(direct)
        statement = self.env["pharma.channel.settlement"].with_user(self.fin).create({
            "name": "OS-ST-P", "channel_id": self.channel.id, "date_from": "2026-01-01", "date_to": "2026-01-31",
            "gross_sales": 1000, "commission": 100, "fees": 20, "received_net": 880,
            "line_ids": [(0, 0, {"channel_order_ref": first.channel_order_ref, "gross": 1000, "commission": 100,
                                 "fees": 20})]})
        statement.action_confirm()
        self.env.flush_all()
        Perf = self.env["pharma.channel.performance"]
        Perf.invalidate_model()
        row = Perf.search([("channel_id", "=", self.channel.id)])
        self.assertEqual(len(row), 1)
        self.assertEqual((row.order_count, row.returned_count, row.route), (2, 0, "channel"))
        self.assertAlmostEqual(row.amount_order, 1500.0)
        self.assertAlmostEqual(row.commission, 100.0)
        self.assertAlmostEqual(row.fees, 20.0)
        self.assertAlmostEqual(row.channel_settled, 880.0)
        self.assertAlmostEqual(row.amount_residual, 1500.0)   # nothing applied to invoices yet
        self.assertTrue(Perf.search([("channel_id", "=", False), ("route", "=", "direct")]))
