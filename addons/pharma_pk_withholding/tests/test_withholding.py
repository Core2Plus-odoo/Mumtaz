from datetime import date

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.pharma_courier_cod.tests.common import CourierCase


@tagged("post_install", "-at_install", "pharma", "pharma_pk_withholding")
class TestWithholding(CourierCase):
    """DEMO / fictional data and rates only. Tax withheld by couriers and marketplaces lands in the register as
    printed, is checked against an approved rule where one exists, and moves on only with evidence."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env

        def g(x):
            return env.ref(x).id
        U = env["res.users"].with_context(no_reset_password=True)
        base = g("base.group_user")
        cls.tax = U.create({"name": "WH Tax", "login": "wh_tax", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_dept_tax")])]})
        cls.tax_maker = U.create({"name": "WH Maker", "login": "wh_maker", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_admin")])]})
        cls.tax_approver = U.create({"name": "WH Approver", "login": "wh_appr", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_tax_approver")])]})
        cls.sales = U.create({"name": "WH Sales", "login": "wh_sales", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_dept_sales")])]})
        env["ir.config_parameter"].sudo().set_param("pharma.mode", "demo")
        cls.agent = env["res.partner"].create({"name": "DEMO Courier Legal Entity", "vat": "DEMO-NTN-1"})
        cls.courier.partner_id = cls.agent
        cls.Entry = env["pharma.wht.entry"]

    def _slip(self, slip, income=10.0, sales=20.0):
        parcel = self._ship(slip + "-P", declared=1000)
        return self._remit(slip, [(parcel, 1000.0, {"deduction_wht_income_tax": income,
                                                    "deduction_wht_sales_tax": sales})])

    def _rule(self, code, rate, status="any"):
        rule = self.env["pharma.tax.rule"].with_user(self.tax_maker).create({
            "name": code, "tax_type": "INCOME_TAX_153_2A", "tax_class": "DEMO_COD", "rate": rate,
            "taxpayer_status": status, "date_from": date(2020, 1, 1), "legal_ref": "DEMO legal ref",
            "evidence_ref": "DEMO opinion", "is_demo": True})
        rule.with_user(self.tax_approver).action_approve()
        return rule

    def _entries(self, rem):
        return self.Entry.search([("remittance_line_id", "in", rem.line_ids.ids)])

    def test_a_posted_slip_fills_the_register_as_printed(self):
        rem = self._slip("WH-1")
        entries = self._entries(rem)
        self.assertEqual(len(entries), 2)
        income = entries.filtered(lambda e: e.tax_type == "INCOME_TAX_153_2A")
        self.assertEqual((income.direction, income.authority, income.partner_id, income.state),
                         ("suffered", "fbr", self.agent, "open"))
        self.assertAlmostEqual(income.amount, 10.0)
        self.assertAlmostEqual(income.base, 1000.0)
        self.assertAlmostEqual(income.effective_rate, 1.0)
        self.assertFalse(income.rule_id)                      # no class key: nothing is compared, nothing invented
        self.assertAlmostEqual(sum(entries.mapped("amount")), 30.0)
        rem._pharma_wht_entries()                             # running again adds nothing
        self.assertEqual(len(self._entries(rem)), 2)

    def test_no_withholding_no_entry(self):
        self.assertFalse(self._entries(self._slip("WH-2", income=0.0, sales=0.0)))

    def test_checked_against_the_approved_rule_for_our_own_status(self):
        self.courier.wht_income_tax_class = "DEMO_COD"
        self._rule("DEMO-COD-ANY", 1.0)
        self._rule("DEMO-COD-NON", 2.0, status="non_atl")
        unchecked = self._entries(self._slip("WH-3")).filtered(lambda e: e.tax_type == "INCOME_TAX_153_2A")
        self.assertFalse(unchecked.rule_id)                   # our own ATL status was never checked
        self.assertIn("not checked", unchecked.rule_note)
        self.env.company.partner_id.write({"pharma_atl_status": "active", "pharma_atl_checked_on": fields.Date.today()})
        fine = self._entries(self._slip("WH-4")).filtered(lambda e: e.tax_type == "INCOME_TAX_153_2A")
        self.assertAlmostEqual(fine.expected_amount, 10.0)
        self.assertAlmostEqual(fine.variance, 0.0)
        over = self._entries(self._slip("WH-5", income=20.0)).filtered(lambda e: e.tax_type == "INCOME_TAX_153_2A")
        self.assertAlmostEqual(over.variance, 10.0)           # the courier withheld at the off-list rate

    def test_evidence_then_reported_and_locked(self):
        entry = self._entries(self._slip("WH-6")).filtered(lambda e: e.tax_type == "INCOME_TAX_153_2A")
        with self.assertRaises(UserError):
            entry.with_user(self.tax).action_record_evidence()        # no certificate number
        with self.assertRaises(UserError):
            entry.with_user(self.tax).action_mark_reported()          # no evidence
        entry.with_user(self.tax).write({"evidence_ref": "DEMO-CPR-1", "evidence_date": fields.Date.today()})
        with self.assertRaises(UserError):
            entry.with_user(self.sales).sudo(False).action_record_evidence()   # not Tax or Finance
        entry.with_user(self.tax).action_record_evidence()
        self.assertEqual(entry.state, "evidenced")
        with self.assertRaises(UserError):
            entry.with_user(self.tax).write({"evidence_ref": "OTHER"})
        with self.assertRaises(UserError):
            entry.with_user(self.tax).action_mark_reported()          # no period
        entry.with_user(self.tax).write({"period": "2026-11"})
        entry.with_user(self.tax).action_mark_reported()
        self.assertEqual(entry.state, "reported")
        with self.assertRaises(UserError):
            entry.with_user(self.tax).action_reopen()                 # needs a Tax Approver
        entry.with_user(self.tax_approver).action_reopen()
        self.assertEqual((entry.state, entry.period), ("open", False))

    def test_slip_amounts_cannot_be_changed_in_the_register(self):
        entry = self._entries(self._slip("WH-7"))[0]
        with self.assertRaises(UserError):
            entry.with_user(self.tax).write({"amount": 1.0})
        with self.assertRaises(UserError):
            entry.with_user(self.tax).write({"state": "reported"})
        with self.assertRaises(UserError):
            entry.with_user(self.tax).unlink()

    def test_cancelling_a_slip_cancels_open_entries_and_is_blocked_by_evidence(self):
        rem = self._slip("WH-8")
        rem.action_cancel()
        self.assertEqual(set(self._entries(rem).mapped("state")), {"cancelled"})
        held = self._slip("WH-9")
        entry = self._entries(held)[0]
        entry.with_user(self.tax).write({"evidence_ref": "DEMO-CPR-9", "evidence_date": fields.Date.today()})
        entry.with_user(self.tax).action_record_evidence()
        with self.assertRaises(UserError):
            held.action_cancel()

    def test_marketplace_withholding_is_unclassified_until_tax_says_what_it_is(self):
        channel = self.env["pharma.channel"].create({"name": "WH Market", "code": "WHM",
                                                     "channel_type": "marketplace_dropship"})
        statement = self.env["pharma.channel.settlement"].with_user(self.fin).create({
            "name": "WH-ST-1", "channel_id": channel.id, "date_from": "2026-01-01", "date_to": "2026-01-31",
            "gross_sales": 1000, "withholding": 15, "received_net": 985, "variance_note": "order not in the system",
            "line_ids": [(0, 0, {"channel_order_ref": "WH-O1", "gross": 1000, "withholding": 15})]})
        statement.action_confirm()
        entry = self.Entry.search([("settlement_line_id", "in", statement.line_ids.ids)])
        self.assertEqual(len(entry), 1)
        self.assertFalse(entry.tax_type)
        self.assertAlmostEqual(entry.amount, 15.0)
        entry.with_user(self.tax).write({"evidence_ref": "DEMO-CERT", "evidence_date": fields.Date.today(),
                                         "partner_id": self.agent.id})
        with self.assertRaises(UserError):
            entry.with_user(self.tax).action_record_evidence()        # type not classified
        entry.with_user(self.tax).write({"tax_type": "INCOME_TAX_153_2A"})
        entry.with_user(self.tax).action_record_evidence()
        self.assertEqual(entry.state, "evidenced")

    def test_tax_withheld_by_us_is_entered_by_hand_and_follows_the_same_steps(self):
        vendor = self.env["res.partner"].create({"name": "DEMO Vendor", "vat": "DEMO-NTN-2"})
        entry = self.Entry.with_user(self.tax).create({
            "direction": "deducted", "authority": "srb", "tax_type": "PROVINCIAL_SALES_TAX_WITHHOLDING",
            "partner_id": vendor.id, "base": 5000.0, "amount": 130.0, "due_date": fields.Date.today()})
        self.assertTrue(entry.name.startswith("WHT/"))
        entry.write({"evidence_ref": "DEMO-CPR-SRB", "evidence_date": fields.Date.today(), "period": "2026-11"})
        entry.action_record_evidence()
        entry.action_mark_reported()
        self.assertEqual(entry.state, "reported")
