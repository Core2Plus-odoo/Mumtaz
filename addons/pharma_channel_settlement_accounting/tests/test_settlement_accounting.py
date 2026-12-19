from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

ACCOUNTS = {
    "acc_receipt_account_id": ("CHS01", "CH payout receipt", "asset_current"),
    "acc_commission_account_id": ("CHS02", "CH commission", "expense"),
    "acc_fees_account_id": ("CHS03", "CH fees", "expense"),
    "acc_withholding_account_id": ("CHS04", "CH tax withheld", "asset_current"),
    "acc_difference_account_id": ("CHS05", "CH difference", "expense"),
}


@tagged("post_install", "-at_install", "pharma", "pharma_channel_settlement_accounting")
class TestSettlementAccounting(TransactionCase):
    """DEMO / fictional data only. Statement -> draft entry -> posted -> applied to the orders' invoices."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env

        def g(x):
            return env.ref(x).id
        U = env["res.users"].with_context(no_reset_password=True)
        cls.fin = U.create({"name": "CS Fin", "login": "cs_fin", "group_ids": [(6, 0, [g("base.group_user"), g("pharma_core.group_pharma_finance")])]})
        cls.sales = U.create({"name": "CS Sales", "login": "cs_sales", "group_ids": [(6, 0, [g("base.group_user"), g("pharma_core.group_pharma_dept_sales")])]})
        Account = env["account.account"]
        cls.journal = env["account.journal"].search([("type", "=", "general"), ("company_id", "=", env.company.id)], limit=1)
        cls.bank_journal = env["account.journal"].search([("type", "=", "bank"), ("company_id", "=", env.company.id)], limit=1)
        cls.channel = env["pharma.channel"].create({
            "name": "CS Market", "code": "CSM", "channel_type": "marketplace_dropship", "acc_journal_id": cls.journal.id,
            **{f: Account.create({"code": c, "name": n, "account_type": t}).id for f, (c, n, t) in ACCOUNTS.items()}})
        cls.item = env["product.product"].create({"name": "CS Service", "type": "service"})
        cls.buyer_a = env["res.partner"].create({"name": "CS Buyer A"})
        cls.buyer_b = env["res.partner"].create({"name": "CS Buyer B"})

    def _order(self, ref, partner, amount):
        order = self.env["sale.order"].create({
            "partner_id": partner.id, "channel_id": self.channel.id, "channel_order_ref": ref,
            "order_line": [(0, 0, {"product_id": self.item.id, "product_uom_qty": 1, "price_unit": amount,
                                   "tax_ids": [(5, 0, 0)]})]})
        order.state = "sale"   # confirmation rules are tested in their own modules
        line = order.order_line
        invoice = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": partner.id, "invoice_date": fields.Date.today(),
            "invoice_line_ids": [(0, 0, {"name": ref, "quantity": 1, "price_unit": amount, "tax_ids": [(5, 0, 0)],
                                         "sale_line_ids": [(6, 0, line.ids)]})]})
        invoice.action_post()
        return order, invoice

    def _statement(self, name="CS-ST-1", received=1320.0, confirm=True, **kw):
        vals = {"name": name, "channel_id": self.channel.id, "date_from": "2026-01-01", "date_to": "2026-01-31",
                "gross_sales": 1500.0, "commission": 150.0, "fees": 20.0, "withholding": 10.0, "received_net": received,
                "line_ids": [(0, 0, {"channel_order_ref": "CS-O1", "gross": 1000.0, "commission": 100.0, "fees": 20.0}),
                             (0, 0, {"channel_order_ref": "CS-O2", "gross": 500.0, "commission": 50.0,
                                     "withholding": 10.0})]}
        vals.update(kw)
        st = self.env["pharma.channel.settlement"].with_user(self.fin).create(vals)
        if confirm:
            st.action_confirm()
        return st

    def _by_account(self, move):
        return {l.account_id.code: l.debit - l.credit for l in move.line_ids if l.account_id.code.startswith("CHS")}

    def test_entry_is_a_balanced_draft_with_one_credit_per_order(self):
        self._order("CS-O1", self.buyer_a, 1000.0)
        self._order("CS-O2", self.buyer_b, 500.0)
        st = self._statement()
        self.assertEqual(st.apply_state, "no_entry")
        st.action_create_entry()
        move = st.move_id.sudo()
        self.assertEqual(move.state, "draft")
        self.assertEqual(self._by_account(move), {"CHS01": 1320.0, "CHS02": 150.0, "CHS03": 20.0, "CHS04": 10.0})
        credits = move.line_ids.filtered(lambda l: l.credit)
        self.assertEqual({(l.partner_id, l.credit) for l in credits}, {(self.buyer_a, 1000.0), (self.buyer_b, 500.0)})
        self.assertAlmostEqual(sum(move.line_ids.mapped("debit")), sum(move.line_ids.mapped("credit")))
        self.assertEqual(st.apply_state, "draft")

    def test_apply_settles_each_orders_invoice_and_can_be_taken_off(self):
        _o1, inv1 = self._order("CS-O1", self.buyer_a, 1000.0)
        _o2, inv2 = self._order("CS-O2", self.buyer_b, 500.0)
        st = self._statement()
        st.action_create_entry()
        with self.assertRaises(UserError):
            st.action_apply_to_invoices()              # the entry is still a draft
        st.move_id.sudo().action_post()
        self.assertEqual(st.apply_state, "open")
        st.action_apply_to_invoices()
        self.assertEqual(st.apply_state, "applied")
        self.assertAlmostEqual(st.applied_amount, 1500.0)
        self.assertAlmostEqual(inv1.amount_residual + inv2.amount_residual, 0.0)
        st.action_apply_to_invoices()                  # running it again changes nothing
        self.assertAlmostEqual(st.applied_amount, 1500.0)
        st.action_unapply_from_invoices()
        self.assertEqual(st.apply_state, "open")
        self.assertAlmostEqual(inv1.amount_residual, 1000.0)

    def test_a_wrong_entry_is_reversed_with_a_reason_and_can_be_recreated(self):
        _o1, inv1 = self._order("CS-O1", self.buyer_a, 1000.0)
        self._order("CS-O2", self.buyer_b, 500.0)
        st = self._statement()
        st.action_create_entry()
        draft = st.move_id.sudo()
        with self.assertRaises(UserError):
            st.action_reverse_entry()                  # no reason given
        st.entry_reversal_reason = "wrong statement period"
        with self.assertRaises(UserError):
            st.with_user(self.sales).action_reverse_entry()   # not Finance
        st.action_reverse_entry()                      # a draft is simply deleted
        self.assertFalse(draft.exists())
        self.assertEqual(st.apply_state, "no_entry")
        st.action_create_entry()
        posted = st.move_id.sudo()
        posted.action_post()
        st.action_apply_to_invoices()
        st.entry_reversal_reason = "commission misread"
        with self.assertRaises(UserError):
            st.action_reverse_entry()                  # still applied to invoices
        st.action_unapply_from_invoices()
        st.action_reverse_entry()
        self.assertEqual(posted.reversal_move_ids.state, "posted")
        self.assertEqual(posted.state, "posted")       # the original is never edited
        self.assertEqual(st.sudo().reversed_move_ids, posted)
        self.assertFalse(st.entry_reversal_reason)
        self.assertAlmostEqual(inv1.amount_residual, 1000.0)
        self.assertAlmostEqual(sum(self.env["account.move.line"].sudo().search(
            [("account_id.code", "=", "CHS01"), ("parent_state", "=", "posted")]).mapped("balance")), 0.0)
        st.action_create_entry()                       # a corrected entry can now be created
        self.assertEqual(st.apply_state, "draft")

    def test_an_explained_shortfall_goes_to_the_difference_account(self):
        self._order("CS-O1", self.buyer_a, 1000.0)
        self._order("CS-O2", self.buyer_b, 500.0)
        st = self._statement(name="CS-ST-2", received=1300.0, confirm=False)
        st.variance_note = "Channel deducted 20 for a penalty under dispute."
        st.action_confirm()
        st.action_create_entry()
        self.assertEqual(self._by_account(st.move_id.sudo())["CHS05"], 20.0)

    def test_no_entry_without_the_facts(self):
        self._order("CS-O1", self.buyer_a, 1000.0)
        draft = self._statement(name="CS-ST-3", confirm=False)
        with self.assertRaises(UserError):
            draft.action_create_entry()                # not confirmed
        self._order("CS-O2", self.buyer_b, 500.0)
        st = self._statement(name="CS-ST-4")
        with self.assertRaises(UserError):
            st.with_user(self.sales).action_create_entry()   # not Finance
        self.channel.acc_commission_account_id = False
        with self.assertRaises(UserError):
            st.action_create_entry()                   # channel accounts incomplete
        self.channel.acc_commission_account_id = self.env["account.account"].search([("code", "=", "CHS02")])
        st.action_create_entry()
        with self.assertRaises(UserError):
            st.action_create_entry()                   # never a second entry

    def test_bank_match_takes_the_amount_on_a_draft_and_checks_it_on_a_confirmed_one(self):
        self._order("CS-O1", self.buyer_a, 1000.0)
        self._order("CS-O2", self.buyer_b, 500.0)
        Bank = self.env["account.bank.statement.line"]
        Bank.create({"journal_id": self.bank_journal.id, "payment_ref": "PAYOUT CS-ST-5", "amount": 1320.0,
                     "date": fields.Date.today()})
        draft = self._statement(name="CS-ST-5", received=0.0, confirm=False)
        draft.action_match_bank()
        self.assertTrue(draft.bank_line_id)
        self.assertAlmostEqual(draft.received_net, 1320.0)
        Bank.create({"journal_id": self.bank_journal.id, "payment_ref": "PAYOUT CS-ST-6", "amount": 1300.0,
                     "date": fields.Date.today()})
        confirmed = self._statement(name="CS-ST-6")    # recorded 1320 received
        with self.assertRaises(UserError):
            confirmed.action_match_bank()              # the bank shows 1300
        self.assertFalse(confirmed.bank_line_id)
