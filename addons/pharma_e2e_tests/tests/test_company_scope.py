from odoo.tests import tagged
from odoo.tests.common import TransactionCase

# stored amounts that are deliberately not money in the company currency
NOT_MONEY = {("pharma.courier", "variance_tolerance")}


@tagged("post_install", "-at_install", "pharma")
class TestCompanyScope(TransactionCase):
    """The tenant is one legal entity in one currency. Every business record carries its company, Odoo's company
    rule applies to it, and amounts are Monetary in the company currency."""

    def _business_models(self):
        return [m for name, m in self.env.registry.items()
                if name.startswith("pharma.") and not m._abstract and not m._transient
                and not name.endswith(".seed")]

    def test_every_business_model_has_a_company_and_a_company_rule(self):
        Rule = self.env["ir.rule"].sudo()
        for model in self._business_models():
            self.assertIn("company_id", model._fields, model._name)
            rule = Rule.search([("model_id.model", "=", model._name), ("global", "=", True),
                                ("domain_force", "like", "company_id")])
            self.assertTrue(rule, "no company rule on %s" % model._name)

    def test_amounts_are_monetary(self):
        for model in self._business_models():
            for name, field in model._fields.items():
                if field.type == "float" and field._digits == (16, 2) and (model._name, name) not in NOT_MONEY:
                    self.fail("%s.%s is a money amount stored as a plain number" % (model._name, name))

    def test_one_entity_one_currency(self):
        companies = self.env["res.company"].sudo().search([])
        for model in self._business_models():
            used = self.env[model._name].sudo().with_context(active_test=False).search([]).mapped("company_id")
            self.assertLessEqual(len(used), 1, "%s spans companies" % model._name)
        self.assertTrue(companies)

    def test_a_user_of_another_company_sees_no_pharma_record(self):
        other = self.env["res.company"].create({"name": "Unrelated Co"})
        courier = self.env["pharma.courier"].create({"name": "Scope Courier", "code": "SCP"})
        ship = self.env["pharma.courier.shipment"].create({"courier_id": courier.id, "tracking_number": "SCOPE-1"})
        self.assertEqual(ship.company_id, self.env.company)
        self.assertEqual(ship.currency_id, self.env.company.currency_id)
        outsider = self.env["res.users"].create({
            "name": "other co", "login": "other.co.fin", "email": "o@example.test",
            "company_id": other.id, "company_ids": [(6, 0, other.ids)],
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("pharma_core.group_pharma_finance").id])]})
        Ship = self.env["pharma.courier.shipment"].with_user(outsider)
        self.assertFalse(Ship.search([("id", "=", ship.id)]))
        insider = self.env["res.users"].create({
            "name": "same co", "login": "same.co.fin", "email": "s@example.test",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id,
                                  self.env.ref("pharma_core.group_pharma_finance").id])]})
        self.assertTrue(self.env["pharma.courier.shipment"].with_user(insider).search([("id", "=", ship.id)]))
