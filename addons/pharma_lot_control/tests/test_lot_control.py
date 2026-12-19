from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "pharma", "pharma_lot")
class TestLotControl(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.wh = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        cls.stock = cls.wh.lot_stock_id
        cls.customers = cls.env.ref("stock.stock_location_customers")
        cls.product = cls.env["product.product"].create({
            "name": "Lot Control Item", "type": "consu", "is_storable": True,
            "tracking": "lot", "use_expiration_date": True,
        })
        cls.n = 0

    def _lot(self, days):
        type(self).n += 1
        return self.env["stock.lot"].create({
            "name": "LC%03d" % self.n, "product_id": self.product.id, "company_id": self.env.company.id,
            "expiration_date": fields.Datetime.now() + timedelta(days=days),
        })

    def _delivery(self, qty=1, partner=None):
        picking = self.env["stock.picking"].create({
            "picking_type_id": self.wh.out_type_id.id,
            "location_id": self.stock.id, "location_dest_id": self.customers.id,
            "partner_id": partner.id if partner else False,
            "move_ids": [(0, 0, {
                "description_picking": "Lot Control Item", "product_id": self.product.id, "product_uom_qty": qty,
                "location_id": self.stock.id, "location_dest_id": self.customers.id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        return picking

    def test_fefo_is_the_default_and_picks_earliest_expiry(self):
        self.assertEqual(self.env.ref("stock.stock_location_stock").removal_strategy_id,
                         self.env.ref("product_expiry.removal_fefo"))
        late, early = self._lot(300), self._lot(30)
        for lot in (late, early):
            self.env["stock.quant"]._update_available_quantity(self.product, self.stock, 5, lot_id=lot)
        picking = self._delivery(qty=2)
        self.assertEqual(picking.move_line_ids.lot_id, early)

    def test_expired_lot_is_not_reserved_and_cannot_be_forced_through(self):
        expired = self._lot(-1)
        self.env["stock.quant"]._update_available_quantity(self.product, self.stock, 5, lot_id=expired)
        picking = self._delivery()
        # Native FEFO already refuses to reserve an expired lot; someone can still pick it by hand.
        self.assertFalse(picking.move_line_ids.lot_id)
        self.env["stock.move.line"].create({
            "move_id": picking.move_ids.id, "picking_id": picking.id, "product_id": self.product.id,
            "lot_id": expired.id, "quantity": 1, "picked": True,
            "location_id": self.stock.id, "location_dest_id": self.customers.id,
        })
        with self.assertRaises(UserError):
            picking._check_qc_release()
        with self.assertRaises(UserError):
            picking.with_context(skip_expired=True, skip_immediate=True, skip_backorder=True).button_validate()

    def test_valid_lot_passes_the_gate(self):
        lot = self._lot(100)
        self.env["stock.quant"]._update_available_quantity(self.product, self.stock, 5, lot_id=lot)
        picking = self._delivery()
        picking._check_qc_release()

    def test_recall_trace_counts_shipments_customers_and_stock(self):
        lot = self._lot(200)
        self.env["stock.quant"]._update_available_quantity(self.product, self.stock, 10, lot_id=lot)
        for name, qty in (("Recall Buyer A", 2), ("Recall Buyer B", 3)):
            partner = self.env["res.partner"].create({"name": name})
            picking = self._delivery(qty=qty, partner=partner)
            picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
            self.assertEqual(picking.state, "done")
        trace = self.env["pharma.lot.recall"].create({"lot_id": lot.id})
        self.assertAlmostEqual(trace.shipped_qty, 5.0)
        self.assertEqual(trace.customer_count, 2)
        self.assertAlmostEqual(trace.on_hand_qty, 5.0)
        self.assertEqual(trace.qc_state, "No batch record")
        action = trace.action_shipments()
        self.assertEqual(len(self.env["stock.move.line"].search(action["domain"])), 2)

    def test_recall_trace_for_untouched_lot_is_zero(self):
        trace = self.env["pharma.lot.recall"].create({"lot_id": self._lot(50).id})
        self.assertEqual((trace.shipped_qty, trace.customer_count, trace.on_hand_qty), (0.0, 0, 0.0))
