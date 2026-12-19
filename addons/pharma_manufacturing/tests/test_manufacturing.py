from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

ANALYST = "pharma_quality_release.group_pharma_quality_analyst"
APPROVER = "pharma_quality_release.group_pharma_quality_approver"


@tagged("post_install", "-at_install", "pharma", "pharma_manufacturing")
class TestManufacturing(TransactionCase):
    """DEMO / fictional data only. Material lot -> manufacturing order -> finished lot -> customer."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        base = [env.ref("base.group_user").id, env.ref("stock.group_stock_user").id]
        U = env["res.users"].with_context(no_reset_password=True)
        cls.analyst = U.create({"name": "mf analyst", "login": "mf_analyst", "group_ids": [(6, 0, base + [env.ref(ANALYST).id])]})
        cls.approver = U.create({"name": "mf approver", "login": "mf_approver", "group_ids": [(6, 0, base + [env.ref(APPROVER).id])]})
        cls.maker = U.create({"name": "mf production", "login": "mf_prod", "group_ids": [(6, 0, base + [env.ref("mrp.group_mrp_user").id])]})
        P = env["product.product"]
        cls.api = P.create({"name": "MF Active Material", "type": "consu", "is_storable": True, "tracking": "lot",
                            "pharma_qc_required": True})
        cls.fg = P.create({"name": "MF Tablet", "type": "consu", "is_storable": True, "tracking": "lot",
                           "pharma_qc_required": True})
        cls.bom = env["mrp.bom"].create({
            "product_tmpl_id": cls.fg.product_tmpl_id.id, "product_qty": 1.0, "type": "normal",
            "bom_line_ids": [(0, 0, {"product_id": cls.api.id, "product_qty": 2.0})]})
        cls.wh = env["stock.warehouse"].search([("company_id", "=", env.company.id)], limit=1)
        cls.stock = cls.wh.lot_stock_id
        cls.n = 0

    def _material(self, released=True, expired=False):
        type(self).n += 1
        vals = {"name": "MF-RM-%03d" % self.n, "product_id": self.api.id, "company_id": self.env.company.id}
        if expired:
            vals["expiration_date"] = fields.Datetime.now() - timedelta(days=1)
        lot = self.env["stock.lot"].create(vals)
        self.env["stock.quant"]._update_available_quantity(self.api, self.stock, 20, lot_id=lot)
        if released:
            self._release(lot, self.api, 20)
        return lot

    def _release(self, lot, product, qty):
        Batch = self.env["pharma.qc.batch"]
        batch = Batch.sudo().search([("lot_id", "=", lot.id)], limit=1) or Batch.with_user(self.analyst).create({
            "product_id": product.id, "lot_id": lot.id, "quantity": qty,
            "line_ids": [(0, 0, {"name": "Assay", "specification": "95-105%", "result": "pass"})]})
        if not batch.line_ids:
            batch.with_user(self.analyst).write({"line_ids": [(0, 0, {"name": "Assay", "specification": "95-105%",
                                                                      "result": "pass"})]})
        batch.with_user(self.analyst).action_start_testing()
        batch.with_user(self.approver).action_release()
        return batch

    def _order(self, material_lot, qty=5):
        type(self).n += 1
        mo = self.env["mrp.production"].create({"product_id": self.fg.id, "product_qty": qty, "bom_id": self.bom.id})
        mo.action_confirm()
        finished = self.env["stock.lot"].create({"name": "MF-FG-%03d" % self.n, "product_id": self.fg.id,
                                                 "company_id": self.env.company.id})
        mo.lot_producing_ids = finished
        mo.qty_producing = qty
        mo.set_qty_producing()
        raw = mo.move_raw_ids
        raw.move_line_ids.unlink()
        self.env["stock.move.line"].create({
            "move_id": raw.id, "product_id": self.api.id, "lot_id": material_lot.id, "quantity": qty * 2,
            "location_id": raw.location_id.id, "location_dest_id": raw.location_dest_id.id})
        raw.picked = True
        return mo, finished

    def test_unreleased_material_cannot_be_used(self):
        mo, _fg = self._order(self._material(released=False))
        with self.assertRaises(UserError):
            mo.with_user(self.maker).button_mark_done()
        self.assertNotEqual(mo.state, "done")

    def test_expired_material_cannot_be_used(self):
        mo, _fg = self._order(self._material(released=True, expired=True))
        with self.assertRaises(UserError):
            mo.with_user(self.maker).button_mark_done()

    def test_finished_lot_starts_in_quarantine_and_cannot_ship(self):
        mo, finished = self._order(self._material())
        mo.with_user(self.maker).button_mark_done()
        self.assertEqual(mo.state, "done")
        batch = self.env["pharma.qc.batch"].sudo().search([("lot_id", "=", finished.id)])
        self.assertEqual((len(batch), batch.state), (1, "quarantine"))
        picking = self._delivery(finished)
        with self.assertRaises(UserError):
            picking._check_qc_release()
        self._release(finished, self.fg, 5)
        picking._check_qc_release()

    def _delivery(self, lot, partner=None):
        customers = self.env.ref("stock.stock_location_customers")
        picking = self.env["stock.picking"].create({
            "picking_type_id": self.wh.out_type_id.id, "location_id": self.stock.id, "location_dest_id": customers.id,
            "partner_id": (partner or self.env["res.partner"].create({"name": "MF Customer"})).id,
            "move_ids": [(0, 0, {"description_picking": "MF Tablet", "product_id": self.fg.id, "product_uom_qty": 1,
                                 "location_id": self.stock.id, "location_dest_id": customers.id})]})
        picking.action_confirm()
        picking.action_assign()
        return picking

    def test_recall_follows_a_material_lot_into_finished_goods_and_customers(self):
        material = self._material()
        mo, finished = self._order(material)
        mo.with_user(self.maker).button_mark_done()
        self._release(finished, self.fg, 5)
        picking = self._delivery(finished)
        picking.move_ids.picked = True
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")
        Recall = self.env["pharma.lot.recall"]
        up = Recall.create({"lot_id": finished.id})
        self.assertEqual(up.made_from_lot_ids, material)
        self.assertEqual((up.shipped_qty, up.customer_count), (1, 1))
        down = Recall.create({"lot_id": material.id})
        self.assertEqual(down.used_in_lot_ids, finished)
        self.assertEqual((down.downstream_shipped_qty, down.downstream_customer_count), (1, 1))
        self.assertEqual(down.shipped_qty, 0)   # the material itself was never shipped
