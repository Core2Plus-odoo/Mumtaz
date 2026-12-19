from psycopg2 import IntegrityError

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

ANALYST = "pharma_quality_release.group_pharma_quality_analyst"
APPROVER = "pharma_quality_release.group_pharma_quality_approver"


@tagged("post_install", "-at_install", "pharma", "pharma_quality")
class TestQualityRelease(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group_ids = [cls.env.ref("base.group_user").id]
        cls.analyst = cls._user("qc_test_analyst", group_ids + [cls.env.ref(ANALYST).id])
        cls.approver = cls._user("qc_test_approver", group_ids + [cls.env.ref(APPROVER).id])
        cls.plain = cls._user("qc_test_plain", group_ids + [cls.env.ref("pharma_core.group_pharma_dept_quality").id])
        cls.outsider = cls._user("qc_test_outsider", group_ids + [cls.env.ref("pharma_core.group_pharma_user").id])
        cls.product = cls.env["product.product"].create({
            "name": "QC Test Item", "type": "consu", "is_storable": True,
            "tracking": "lot", "pharma_qc_required": True,
        })
        cls.n = 0

    @classmethod
    def _user(cls, login, group_ids):
        return cls.env["res.users"].create({
            "name": login, "login": login, "email": login + "@example.test", "group_ids": [(6, 0, group_ids)],
        })

    def _lot(self):
        type(self).n += 1
        return self.env["stock.lot"].create({
            "name": "QCLOT%03d" % self.n, "product_id": self.product.id, "company_id": self.env.company.id,
        })

    def _batch(self, result="pass", user=None):
        lot = self._lot()
        batch = self.env["pharma.qc.batch"].with_user(user or self.analyst).create({
            "product_id": self.product.id, "lot_id": lot.id, "quantity": 10,
            "line_ids": [(0, 0, {"name": "Assay", "specification": "95-105%", "result": result})],
        })
        return batch

    def test_happy_path_release(self):
        batch = self._batch()
        self.assertEqual(batch.state, "quarantine")
        self.assertTrue(batch.name.startswith("QC/"))
        batch.with_user(self.analyst).action_start_testing()
        batch.with_user(self.approver).action_release()
        self.assertEqual(batch.state, "released")
        self.assertEqual(batch.released_by_id, self.approver)

    def test_maker_cannot_release_own_batch(self):
        batch = self._batch(user=self.approver)
        batch.with_user(self.approver).action_start_testing()
        with self.assertRaises(UserError):
            batch.with_user(self.approver).action_release()
        self.assertEqual(batch.state, "testing")

    def test_analyst_cannot_release(self):
        batch = self._batch()
        batch.with_user(self.analyst).action_start_testing()
        with self.assertRaises(UserError):
            batch.with_user(self.analyst).action_release()

    def test_failed_or_pending_test_blocks_release(self):
        for result in ("fail", "pending"):
            batch = self._batch(result=result)
            batch.with_user(self.analyst).action_start_testing()
            with self.assertRaises(UserError):
                batch.with_user(self.approver).action_release()
            self.assertEqual(batch.state, "testing")

    def test_cannot_start_without_tests(self):
        batch = self.env["pharma.qc.batch"].with_user(self.analyst).create({
            "product_id": self.product.id, "lot_id": self._lot().id})
        with self.assertRaises(UserError):
            batch.with_user(self.analyst).action_start_testing()

    def test_reject_needs_reason_and_locks_lines(self):
        batch = self._batch()
        with self.assertRaises(UserError):
            batch.with_user(self.approver).action_reject()
        batch.reject_reason = "Assay out of range"
        batch.with_user(self.approver).action_reject()
        self.assertEqual(batch.state, "rejected")
        with self.assertRaises(UserError):
            batch.line_ids.with_user(self.analyst).write({"result": "pass"})
        with self.assertRaises(UserError):
            self.env["pharma.qc.test.line"].with_user(self.analyst).create({"batch_id": batch.id, "name": "Late"})

    def test_plain_user_is_read_only(self):
        batch = self._batch()
        self.assertTrue(batch.with_user(self.plain).read(["name"]))
        with self.assertRaises(AccessError):
            batch.with_user(self.plain).write({"quantity": 99})

    def test_another_department_cannot_read_batches(self):
        batch = self._batch()
        with self.assertRaises(AccessError):
            batch.with_user(self.outsider).read(["name"])

    @mute_logger("odoo.sql_db")
    def test_one_batch_per_lot(self):
        batch = self._batch()
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env["pharma.qc.batch"].create({"product_id": self.product.id, "lot_id": batch.lot_id.id})

    def test_lot_must_match_product(self):
        other = self.env["product.product"].create({"name": "Other", "type": "consu", "is_storable": True,
                                                    "tracking": "lot"})
        lot = self.env["stock.lot"].create({"name": "OTHERLOT", "product_id": other.id,
                                            "company_id": self.env.company.id})
        with self.assertRaises(ValidationError):
            self.env["pharma.qc.batch"].create({"product_id": self.product.id, "lot_id": lot.id})

    def _delivery(self, lot):
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        stock = wh.lot_stock_id
        self.env["stock.quant"]._update_available_quantity(self.product, stock, 5, lot_id=lot)
        picking = self.env["stock.picking"].create({
            "picking_type_id": wh.out_type_id.id,
            "location_id": stock.id,
            "location_dest_id": self.env.ref("stock.stock_location_customers").id,
            "move_ids": [(0, 0, {
                "description_picking": "QC Test Item", "product_id": self.product.id, "product_uom_qty": 1,
                "location_id": stock.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
            })],
        })
        picking.action_confirm()
        picking.action_assign()
        return picking

    def test_delivery_blocked_until_released(self):
        batch = self._batch()
        picking = self._delivery(batch.lot_id)
        self.assertTrue(picking.move_line_ids.lot_id)
        with self.assertRaises(UserError):
            picking._check_qc_release()
        with self.assertRaises(UserError):
            picking.button_validate()
        batch.with_user(self.analyst).action_start_testing()
        with self.assertRaises(UserError):
            picking._check_qc_release()
        batch.with_user(self.approver).action_release()
        picking._check_qc_release()

    def test_warehouse_staff_outside_quality_get_the_gate_not_an_access_error(self):
        store = self._user("qc_test_store", [self.env.ref("base.group_user").id, self.env.ref("stock.group_stock_user").id])
        self.assertFalse(self.env["pharma.qc.batch"].with_user(store).has_access("read"))
        batch = self._batch()
        picking = self._delivery(batch.lot_id)
        with self.assertRaises(UserError):
            picking.with_user(store)._check_qc_release()
        batch.with_user(self.analyst).action_start_testing()
        batch.with_user(self.approver).action_release()
        picking.with_user(store)._check_qc_release()

    def test_delivery_blocked_when_lot_has_no_batch_record(self):
        picking = self._delivery(self._lot())
        with self.assertRaises(UserError):
            picking._check_qc_release()

    def _receive(self, lot_name, qty=5, user=None):
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        supplier = self.env.ref("stock.stock_location_suppliers")
        picking = self.env["stock.picking"].create({
            "picking_type_id": wh.in_type_id.id,
            "location_id": supplier.id,
            "location_dest_id": wh.lot_stock_id.id,
            "move_ids": [(0, 0, {
                "description_picking": "QC Test Item", "product_id": self.product.id, "product_uom_qty": qty,
                "location_id": supplier.id, "location_dest_id": wh.lot_stock_id.id,
            })],
        })
        picking.action_confirm()
        picking.move_line_ids.write({"lot_name": lot_name, "quantity": qty})
        picking = picking.with_user(user) if user else picking
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        return picking

    def test_receipt_opens_quarantine_batch_once(self):
        picking = self._receive("RCPT-LOT-1", qty=5)
        self.assertEqual(picking.state, "done")
        batch = self.env["pharma.qc.batch"].search([("lot_id.name", "=", "RCPT-LOT-1")])
        self.assertEqual(len(batch), 1)
        self.assertEqual((batch.state, batch.quantity), ("quarantine", 5.0))
        picking.move_ids._pharma_open_qc_batches()
        self.assertEqual(self.env["pharma.qc.batch"].search_count([("lot_id", "=", batch.lot_id.id)]), 1)

    def test_receiver_cannot_release_the_batch_their_receipt_opened(self):
        self.approver.write({"group_ids": [(4, self.env.ref("stock.group_stock_user").id)]})
        self._receive("RCPT-LOT-2", qty=3, user=self.approver)
        batch = self.env["pharma.qc.batch"].search([("lot_id.name", "=", "RCPT-LOT-2")])
        self.assertEqual(batch.create_uid, self.approver)
        self.env["pharma.qc.test.line"].create({"batch_id": batch.id, "name": "Assay", "result": "pass"})
        batch.with_user(self.analyst).action_start_testing()
        with self.assertRaises(UserError):
            batch.with_user(self.approver).action_release()

    def test_non_qc_product_receipt_opens_nothing(self):
        other = self.env["product.product"].create({"name": "Plain", "type": "consu", "is_storable": True, "tracking": "lot"})
        wh = self.env["stock.warehouse"].search([("company_id", "=", self.env.company.id)], limit=1)
        supplier = self.env.ref("stock.stock_location_suppliers")
        picking = self.env["stock.picking"].create({
            "picking_type_id": wh.in_type_id.id, "location_id": supplier.id, "location_dest_id": wh.lot_stock_id.id,
            "move_ids": [(0, 0, {"description_picking": "Plain", "product_id": other.id, "product_uom_qty": 2,
                                 "location_id": supplier.id, "location_dest_id": wh.lot_stock_id.id})],
        })
        picking.action_confirm()
        picking.move_line_ids.write({"lot_name": "PLAIN-1", "quantity": 2})
        picking.with_context(skip_immediate=True, skip_backorder=True).button_validate()
        self.assertFalse(self.env["pharma.qc.batch"].search([("lot_id.name", "=", "PLAIN-1")]))
