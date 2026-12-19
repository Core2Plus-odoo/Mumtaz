from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

SKIP = {"skip_immediate": True, "skip_backorder": True}


@tagged("post_install", "-at_install", "pharma", "pharma_e2e")
class TestEndToEnd(TransactionCase):
    """One product travels the whole chain. Each step asserts the control that business relies on."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        group_ids = [env.ref("base.group_user").id, env.ref("stock.group_stock_user").id]
        cls.analyst = env["res.users"].create({
            "name": "e2e_analyst", "login": "e2e_analyst", "email": "e2e_a@example.test",
            "group_ids": [(6, 0, group_ids + [env.ref("pharma_quality_release.group_pharma_quality_analyst").id])]})
        cls.approver = env["res.users"].create({
            "name": "e2e_approver", "login": "e2e_approver", "email": "e2e_b@example.test",
            "group_ids": [(6, 0, group_ids + [env.ref("pharma_quality_release.group_pharma_quality_approver").id])]})
        pm = env.ref("product.group_product_manager").id
        cls.tax_maker = env["res.users"].create({
            "name": "e2e_tax_maker", "login": "e2e_tax_maker", "email": "e2e_c@example.test",
            "group_ids": [(6, 0, [env.ref("base.group_user").id, env.ref("pharma_core.group_pharma_admin").id, pm])]})
        cls.tax_approver = env["res.users"].create({
            "name": "e2e_tax_approver", "login": "e2e_tax_approver", "email": "e2e_d@example.test",
            "group_ids": [(6, 0, [env.ref("base.group_user").id, env.ref("pharma_core.group_pharma_tax_approver").id, pm])]})
        cls.vendor = env["res.partner"].create({"name": "E2E Vendor"})
        cls.customer = env["res.partner"].create({"name": "E2E Customer"})
        cls.product = env["product.product"].create({
            "name": "E2E Syrup", "type": "consu", "is_storable": True, "tracking": "lot",
            "use_expiration_date": True, "pharma_qc_required": True,
            "list_price": 100.0, "standard_price": 40.0,
        })
        cls.channel = env["pharma.channel"].create({"name": "E2E Store", "code": "E2E", "channel_type": "store"})
        env["pharma.channel.listing"].create({
            "channel_id": cls.channel.id, "external_sku": "SYR-1", "product_id": cls.product.id})

    def test_full_chain(self):
        env = self.env
        # 1. Procure: order 10, receive 6 (partial) into quarantine
        po = env["purchase.order"].create({
            "partner_id": self.vendor.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_qty": 10, "price_unit": 40.0})],
        })
        po.button_confirm()
        receipt = po.picking_ids
        self.assertEqual(len(receipt), 1)
        receipt.move_line_ids.write({
            "lot_name": "E2E-LOT-1", "quantity": 6, "picked": True,
            "expiration_date": fields.Datetime.now() + timedelta(days=365)})
        receipt.with_context(**SKIP).button_validate()
        self.assertEqual(receipt.state, "done")
        lot = env["stock.lot"].search([("name", "=", "E2E-LOT-1"), ("product_id", "=", self.product.id)])
        batch = env["pharma.qc.batch"].search([("lot_id", "=", lot.id)])
        self.assertEqual((batch.state, batch.quantity), ("quarantine", 6.0), "receipt must open a quarantine batch")

        # 2. Pay: bill follows what was received, then payment settles it
        po.action_create_invoice()
        bill = po.invoice_ids
        self.assertEqual(sum(bill.invoice_line_ids.mapped("quantity")), 6.0, "bill must follow received quantity")
        bill.invoice_date = fields.Date.today()
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        env["account.payment.register"].with_context(
            active_model="account.move", active_ids=bill.ids).create({}).action_create_payments()
        self.assertIn(bill.payment_state, ("paid", "in_payment"))
        self.assertAlmostEqual(bill.amount_untaxed, 240.0)

        # 3. Sell: channel order arrives, stays a draft quotation, then is confirmed
        order = self.channel.ingest_order(
            "E2E-ORD-1", self.customer, [{"external_sku": "SYR-1", "qty": 4, "price_unit": 90.0}])
        self.assertEqual(order.state, "draft")
        # Tax gate: an unclassified SKU cannot be sold. A proposer classifies it, a different approver approves.
        with self.assertRaises(UserError):
            order.action_confirm()
        tmpl = self.product.product_tmpl_id
        tmpl.with_user(self.tax_maker).write({
            "pharma_tax_class": "QA_TEST_CLASS_ONLY", "pharma_tax_evidence_ref": "E2E-TEST-EVIDENCE"})
        with self.assertRaises(UserError):
            tmpl.with_user(self.tax_maker).action_pharma_approve_tax_class()
        tmpl.with_user(self.tax_approver).action_pharma_approve_tax_class()
        order.action_confirm()
        delivery = order.picking_ids
        self.assertEqual(delivery.move_line_ids.lot_id, lot)

        # 4. Quality gate: the Command Centre shows the batch, and delivery is refused until QA releases it
        def waiting():
            env["pharma.attention"].action_open_dashboard()
            line = env["pharma.attention"].search([("create_uid", "=", env.uid), ("key", "=", "qc_awaiting")])
            return sum(line.mapped("count"))
        before_release = waiting()
        self.assertGreaterEqual(before_release, 1)
        with self.assertRaises(UserError):
            delivery.with_context(**SKIP).button_validate()
        env["pharma.qc.test.line"].create({"batch_id": batch.id, "name": "Assay", "result": "pass"})
        batch.with_user(self.analyst).action_start_testing()
        batch.with_user(self.approver).action_release()
        self.assertEqual(batch.state, "released")
        # other batches may be waiting (demo data): this one must have left the count
        self.assertEqual(waiting(), before_release - 1)

        # 5. Deliver, then invoice what was sold
        delivery.with_context(**SKIP).button_validate()
        self.assertEqual(delivery.state, "done")
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertEqual(invoice.state, "posted")
        self.assertAlmostEqual(invoice.amount_untaxed, 360.0)

        # 6. Recall: the lot can be traced to its customer and the remaining stock
        trace = env["pharma.lot.recall"].create({"lot_id": lot.id})
        self.assertAlmostEqual(trace.shipped_qty, 4.0)
        self.assertEqual(trace.customer_count, 1)
        self.assertAlmostEqual(trace.on_hand_qty, 2.0)
        self.assertEqual(trace.qc_state, "Released")

        # 7. Replaying the same channel order changes nothing
        again = self.channel.ingest_order(
            "E2E-ORD-1", self.customer, [{"external_sku": "SYR-1", "qty": 4, "price_unit": 90.0}])
        self.assertEqual(again, order)
        self.assertEqual(env["sale.order"].search_count([("channel_order_ref", "=", "E2E-ORD-1")]), 1)
