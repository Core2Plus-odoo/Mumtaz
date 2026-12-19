from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "pharma", "pharma_pk_chart")
class TestPkChart(TransactionCase):

    def _user(self, group):
        return self.env["res.users"].create({
            "name": "pk " + group, "login": "pk." + group, "email": "pk@example.test",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref("pharma_core." + group).id])]})

    def _fresh_company(self):
        company = self.env["res.company"].create({"name": "PK Fresh Co"})
        self.env.user.company_ids |= company
        return company

    def test_applies_to_a_company_without_entries(self):
        company = self._fresh_company()
        admin = self._user("group_pharma_admin")
        admin.write({"company_ids": [(4, company.id)], "company_id": company.id})
        wizard = self.env["pharma.pk.chart.setup"].with_user(admin).with_company(company).create({})
        self.assertTrue(wizard.can_apply)
        wizard.action_apply()
        self.assertEqual(company.chart_template, "pk")
        self.assertEqual(company.currency_id, self.env.ref("base.PKR"))
        self.assertEqual(company.account_fiscal_country_id, self.env.ref("base.pk"))
        self.assertTrue(self.env["account.account"].with_company(company).search_count(
            [("company_ids", "in", company.id)]))
        with self.assertRaises(UserError):   # a second run changes nothing
            self.env["pharma.pk.chart.setup"].with_user(admin).with_company(company).create({}).action_apply()

    def test_refused_for_a_non_administrator(self):
        company = self._fresh_company()
        with self.assertRaises(UserError):
            self.env["pharma.pk.chart.setup"].with_company(company).create({}).with_user(
                self._user("group_pharma_dept_management")).sudo(False).action_apply()

    def test_never_swapped_under_existing_books(self):
        company = self.env.company
        journal = self.env["account.journal"].search([("company_id", "=", company.id), ("type", "=", "general")], limit=1)
        if not journal:
            self.skipTest("no general journal on the test company")
        self.env["account.move"].create({"journal_id": journal.id, "move_type": "entry"})
        wizard = self.env["pharma.pk.chart.setup"].create({})
        self.assertFalse(wizard.can_apply)
        before = company.chart_template
        with self.assertRaises(UserError):
            wizard.action_apply()
        self.assertEqual(company.chart_template, before)
