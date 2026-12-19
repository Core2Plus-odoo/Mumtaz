from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

ACCOUNTS = {
    "acc_receipt_account_id": ("E2EM01", "E2E payout receipt", "asset_current"),
    "acc_commission_account_id": ("E2EM02", "E2E commission", "expense"),
    "acc_fees_account_id": ("E2EM03", "E2E fees", "expense"),
    "acc_withholding_account_id": ("E2EM04", "E2E tax withheld", "asset_current"),
    "acc_difference_account_id": ("E2EM05", "E2E difference", "expense"),
}


@tagged("post_install", "-at_install", "pharma", "pharma_e2e")
class TestChannelToCash(TransactionCase):
    """Third chain. A marketplace order is ingested, sold and invoiced; the marketplace statement arrives, is matched
    to the bank, confirmed, booked and applied; the board shows the order moving from waiting to settled."""

    def test_marketplace_order_to_settled(self):
        env = self.env

        def user(login, *groups):
            return env["res.users"].with_context(no_reset_password=True).create({
                "name": login, "login": login, "email": login + "@example.test",
                "group_ids": [(6, 0, [env.ref("base.group_user").id, *[env.ref(g).id for g in groups]])]})
        fin = user("c2c_fin", "pharma_core.group_pharma_finance")
        tax_maker = user("c2c_tax_maker", "pharma_core.group_pharma_admin", "product.group_product_manager")
        tax_approver = user("c2c_tax_appr", "pharma_core.group_pharma_tax_approver", "product.group_product_manager")
        journal = env["account.journal"].search([("type", "=", "general"), ("company_id", "=", env.company.id)], limit=1)
        bank = env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", env.company.id)], limit=1)
        Account = env["account.account"]
        channel = env["pharma.channel"].create({
            "name": "C2C Market", "code": "C2C", "channel_type": "marketplace_dropship", "acc_journal_id": journal.id,
            **{f: Account.create({"code": c, "name": n, "account_type": t}).id for f, (c, n, t) in ACCOUNTS.items()}})
        product = env["product.product"].create({"name": "C2C Item", "type": "service", "list_price": 1000.0})
        env["pharma.channel.listing"].create({"channel_id": channel.id, "external_sku": "C2C-SKU",
                                              "product_id": product.id})
        buyer = env["res.partner"].create({"name": "C2C Buyer"})
        Board = env["pharma.order.settlement"]

        def stage(order):
            env.flush_all()
            Board.invalidate_model()
            return Board.search([("order_id", "=", order.id)]).stage

        # 1. Intake: the order arrives from the marketplace as a quotation, once
        order = channel.ingest_order("C2C-1001", buyer, [{"external_sku": "C2C-SKU", "qty": 1, "price_unit": 1000.0}])
        self.assertEqual(channel.ingest_order("C2C-1001", buyer, [{"external_sku": "C2C-SKU", "qty": 1,
                                                                   "price_unit": 1000.0}]), order)
        order.order_line.tax_ids = [(5, 0, 0)]

        # 2. Tax classification by two people, then confirm and invoice
        tmpl = product.product_tmpl_id
        tmpl.with_user(tax_maker).write({"pharma_tax_class": "QA_TEST_CLASS_ONLY", "pharma_tax_evidence_ref": "C2C-EV"})
        tmpl.with_user(tax_approver).action_pharma_approve_tax_class()
        order.action_confirm()
        self.assertEqual(stage(order), "not_invoiced")
        invoice = order._create_invoices()
        invoice.action_post()
        self.assertEqual(stage(order), "awaiting_channel")

        # 3. The marketplace statement: the bank amount is taken from the bank line
        env["account.bank.statement.line"].create({"journal_id": bank.id, "payment_ref": "MARKET PAYOUT C2C-ST-1",
                                                   "amount": 870.0, "date": fields.Date.today()})
        statement = env["pharma.channel.settlement"].with_user(fin).create({
            "name": "C2C-ST-1", "channel_id": channel.id, "date_from": "2026-01-01", "date_to": "2026-01-31",
            "gross_sales": 1000.0, "commission": 100.0, "fees": 20.0, "withholding": 10.0,
            "line_ids": [(0, 0, {"channel_order_ref": "C2C-1001", "gross": 1000.0, "commission": 100.0, "fees": 20.0,
                                 "withholding": 10.0})]})
        statement.action_match_bank()
        self.assertAlmostEqual(statement.received_net, 870.0)
        self.assertAlmostEqual(statement.difference, 0.0)
        statement.action_confirm()
        self.assertEqual(statement.line_ids.sale_order_id, order)
        self.assertEqual(stage(order), "to_apply")

        # 4. Entry by Finance, posting by the accountant, then applied to the invoice
        statement.action_create_entry()
        statement.move_id.sudo().action_post()
        statement.action_apply_to_invoices()
        self.assertEqual(statement.apply_state, "applied")
        self.assertAlmostEqual(invoice.amount_residual, 0.0)
        self.assertEqual(stage(order), "settled")

        # 5. The channel shows up in the performance view with what the statement kept
        env["pharma.channel.performance"].invalidate_model()
        perf = env["pharma.channel.performance"].search([("channel_id", "=", channel.id)])
        self.assertEqual((perf.order_count, perf.settled_count), (1, 1))
        self.assertAlmostEqual(perf.commission + perf.fees + perf.withholding, 130.0)
