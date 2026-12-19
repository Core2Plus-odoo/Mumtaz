from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

SKIP = {"skip_immediate": True, "skip_backorder": True}
ACCOUNTS = {
    "acc_clearing_account_id": ("E2EC01", "E2E COD clearing", "asset_current"),
    "acc_bank_account_id": ("E2EC02", "E2E bank receipts", "asset_current"),
    "acc_freight_account_id": ("E2EC03", "E2E freight", "expense"),
    "acc_cod_fee_account_id": ("E2EC04", "E2E COD fee", "expense"),
    "acc_wht_income_account_id": ("E2EC05", "E2E WHT income", "asset_current"),
    "acc_wht_sales_account_id": ("E2EC06", "E2E WHT sales", "asset_current"),
    "acc_other_account_id": ("E2EC07", "E2E other", "expense"),
    "acc_difference_account_id": ("E2EC08", "E2E difference", "expense"),
}


@tagged("post_install", "-at_install", "pharma", "pharma_e2e")
class TestMakeToRefund(TransactionCase):
    """Second chain. A material is received, a tablet is manufactured from it, sold cash-on-delivery, paid, then
    returned and refunded; the month is closed. Each step asserts the control the business relies on."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        def ref(x):
            return env.ref(x).id
        U = env["res.users"].with_context(no_reset_password=True)
        base = ref("base.group_user")

        def user(login, *groups):
            return U.create({"name": login, "login": login, "email": login + "@example.test",
                             "group_ids": [(6, 0, [base, *[ref(g) for g in groups]])]})
        cls.analyst = user("m2r_analyst", "stock.group_stock_user", "pharma_quality_release.group_pharma_quality_analyst")
        cls.approver = user("m2r_approver", "stock.group_stock_manager", "pharma_quality_release.group_pharma_quality_approver")
        cls.store = user("m2r_store", "stock.group_stock_manager")
        cls.maker = user("m2r_maker", "stock.group_stock_user", "mrp.group_mrp_user")
        cls.tax_maker = user("m2r_tax_maker", "pharma_core.group_pharma_admin", "product.group_product_manager")
        cls.tax_approver = user("m2r_tax_appr", "pharma_core.group_pharma_tax_approver", "product.group_product_manager")
        cls.fin = user("m2r_fin", "pharma_core.group_pharma_finance")
        cls.fin2 = user("m2r_fin2", "pharma_core.group_pharma_finance")
        cls.customer = env["res.partner"].create({"name": "M2R Customer"})
        P = env["product.product"]
        cls.material = P.create({"name": "M2R Active Material", "type": "consu", "is_storable": True,
                                 "tracking": "lot", "pharma_qc_required": True})
        cls.tablet = P.create({"name": "M2R Tablet", "type": "consu", "is_storable": True, "tracking": "lot",
                               "pharma_qc_required": True, "list_price": 100.0})
        cls.bom = env["mrp.bom"].create({
            "product_tmpl_id": cls.tablet.product_tmpl_id.id, "product_qty": 1.0, "type": "normal",
            "bom_line_ids": [(0, 0, {"product_id": cls.material.id, "product_qty": 2.0})]})
        cls.wh = env["stock.warehouse"].search([("company_id", "=", env.company.id)], limit=1)
        Account = env["account.account"]
        journal = env["account.journal"].search([("type", "=", "general"), ("company_id", "=", env.company.id)], limit=1)
        cls.courier = env["pharma.courier"].create({
            "name": "M2R Courier", "code": "M2R", "acc_journal_id": journal.id,
            **{f: Account.create({"code": c, "name": n, "account_type": t}).id for f, (c, n, t) in ACCOUNTS.items()}})
        env["ir.config_parameter"].sudo().set_param("pharma.cod_flow_mode", "advisory")

    def _release(self, lot):
        batch = self.env["pharma.qc.batch"].sudo().search([("lot_id", "=", lot.id)])
        self.assertEqual(batch.state, "quarantine")
        self.env["pharma.qc.test.line"].create({"batch_id": batch.id, "name": "Assay", "result": "pass"})
        batch.with_user(self.analyst).action_start_testing()
        batch.with_user(self.approver).action_release()
        return batch

    def test_make_sell_return_refund_close(self):
        env = self.env
        stock = self.wh.lot_stock_id

        # 1. Receive the material: it arrives in quarantine and cannot be used until Quality releases it
        supplier = env.ref("stock.stock_location_suppliers")
        receipt = env["stock.picking"].create({
            "picking_type_id": self.wh.in_type_id.id, "location_id": supplier.id, "location_dest_id": stock.id,
            "move_ids": [(0, 0, {"description_picking": "material", "product_id": self.material.id,
                                 "product_uom_qty": 20, "location_id": supplier.id, "location_dest_id": stock.id})]})
        receipt.action_confirm()
        receipt.move_line_ids.write({"lot_name": "M2R-RM-1", "quantity": 20, "picked": True})
        receipt.with_context(**SKIP).button_validate()
        rm_lot = env["stock.lot"].search([("name", "=", "M2R-RM-1"), ("product_id", "=", self.material.id)])

        # 2. Manufacture: refused with unreleased material, allowed after release; the tablet lot is quarantined
        mo = env["mrp.production"].create({"product_id": self.tablet.id, "product_qty": 5, "bom_id": self.bom.id})
        mo.action_confirm()
        fg_lot = env["stock.lot"].create({"name": "M2R-FG-1", "product_id": self.tablet.id,
                                          "company_id": env.company.id})
        mo.lot_producing_ids = fg_lot
        mo.qty_producing = 5
        mo.set_qty_producing()
        raw = mo.move_raw_ids
        raw.move_line_ids.unlink()
        env["stock.move.line"].create({"move_id": raw.id, "product_id": self.material.id, "lot_id": rm_lot.id,
                                       "quantity": 10, "location_id": raw.location_id.id,
                                       "location_dest_id": raw.location_dest_id.id})
        raw.picked = True
        with self.assertRaises(UserError):
            mo.with_user(self.maker).button_mark_done()
        self._release(rm_lot)
        mo.with_user(self.maker).button_mark_done()
        self.assertEqual(mo.state, "done")
        fg_batch = self._release(fg_lot)
        self.assertEqual(fg_batch.state, "released")

        # 3. Sell cash-on-delivery: tax gate, delivery, invoice
        tmpl = self.tablet.product_tmpl_id
        tmpl.with_user(self.tax_maker).write({"pharma_tax_class": "QA_TEST_CLASS_ONLY",
                                              "pharma_tax_evidence_ref": "M2R-EVIDENCE"})
        tmpl.with_user(self.tax_approver).action_pharma_approve_tax_class()
        order = env["sale.order"].create({"partner_id": self.customer.id, "order_line": [
            (0, 0, {"product_id": self.tablet.id, "product_uom_qty": 2, "price_unit": 100.0, "tax_ids": [(5, 0, 0)]})]})
        order.action_confirm()
        delivery = order.picking_ids
        self.assertEqual(delivery.move_line_ids.lot_id, fg_lot)
        delivery.move_ids.picked = True
        delivery.with_context(**SKIP).button_validate()
        self.assertEqual(delivery.state, "done")
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertAlmostEqual(invoice.amount_total, 200.0)

        # 4. Courier collects the cash; Finance books it and applies it to the invoice
        parcel = env["pharma.courier.shipment"].create({
            "courier_id": self.courier.id, "tracking_number": "M2R-TRK-1", "order_ref": order.name,
            "state": "delivered", "payment_mode": "cod", "cod_declared": 200.0, "cod_collected": 200.0,
            "date_delivered": fields.Date.today()})
        self.assertEqual(parcel.sale_order_id, order)
        parcel.with_user(self.fin).action_create_collection_entry()
        parcel.collection_move_id.sudo().action_post()
        parcel.with_user(self.fin).action_match_invoices()
        self.assertEqual(parcel.invoice_match_state, "matched")
        self.assertIn(invoice.payment_state, ("paid", "in_payment"))

        # 5. The parcel comes back: goods go to Returns Quarantine, not to sellable stock
        parcel.state = "returned"
        wizard = env["stock.return.picking"].with_context(
            active_id=delivery.id, active_ids=delivery.ids, active_model="stock.picking").create({})
        wizard.product_return_moves.write({"quantity": 2})
        back = env["stock.picking"].browse(wizard.action_create_returns()["res_id"])
        back.move_ids.picked = True
        back.with_context(**SKIP).button_validate()
        quarantine = env.ref("pharma_quality_release.stock_location_returns_quarantine")
        Quant = env["stock.quant"]
        self.assertEqual(Quant._get_available_quantity(self.tablet, quarantine, lot_id=fg_lot), 2)
        self.assertEqual(Quant._get_available_quantity(self.tablet, stock, lot_id=fg_lot), 3)

        # 6. Refund: draft credit note by Finance, posted and paid by the accountant
        parcel.invalidate_recordset(["return_refund_state", "refund_move_ids"])
        self.assertEqual(parcel.return_refund_state, "to_refund")
        parcel.with_user(self.fin).action_create_return_refund()
        note = parcel.refund_move_ids.sudo()
        self.assertEqual((note.state, note.move_type), ("draft", "out_refund"))
        note.action_post()
        env["account.payment.register"].with_context(
            active_model="account.move", active_ids=note.ids).create({}).action_create_payments()
        parcel.invalidate_recordset(["return_refund_state", "refund_move_ids"])
        self.assertEqual(parcel.return_refund_state, "refunded")

        # 7. Recall: the material lot leads to the tablet lot and to the customer who received it
        trace = env["pharma.lot.recall"].create({"lot_id": rm_lot.id})
        self.assertEqual(trace.used_in_lot_ids, fg_lot)
        self.assertEqual(trace.downstream_customer_count, 1)
        self.assertEqual(env["pharma.lot.recall"].create({"lot_id": fg_lot.id}).made_from_lot_ids, rm_lot)

        # 8. Returned goods go back on sale only through a QA Release Approver
        def back_to_stock(user):
            move = env["stock.move"].create({
                "product_id": self.tablet.id, "product_uom_qty": 2, "location_id": quarantine.id,
                "location_dest_id": stock.id, "description_picking": "returned goods"})
            move._action_confirm()
            move._action_assign()
            move.move_line_ids.write({"lot_id": fg_lot.id, "quantity": 2})
            move.picked = True
            move.with_user(user)._action_done()
            return move
        with self.assertRaises(UserError):
            back_to_stock(self.store)
        self.assertEqual(back_to_stock(self.approver).state, "done")
        self.assertEqual(Quant._get_available_quantity(self.tablet, stock, lot_id=fg_lot), 5)

        # 9. Month-end: Finance closes a month, the books lock; a second Finance Controller reopens with a reason
        month = env["pharma.period.close"].with_user(self.fin).create({"date_end": date(2020, 1, 31)})
        month.action_close()
        self.assertEqual((month.state, env.company.fiscalyear_lock_date), ("closed", date(2020, 1, 31)))
        month.write({"reopen_reason": "E2E check"})
        with self.assertRaises(UserError):
            month.with_user(self.fin).action_reopen()
        month.with_user(self.fin2).action_reopen()
        self.assertEqual(month.state, "open")
        self.assertLess(env.company.fiscalyear_lock_date, date(2020, 1, 31) - timedelta(days=1) + timedelta(days=1))
