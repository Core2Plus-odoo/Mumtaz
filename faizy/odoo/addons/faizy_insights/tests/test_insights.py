from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "faizy")
class TestInsights(TransactionCase):
    """The management dashboard counts real records, leaves samples out and is manager-only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manager = mail_new_test_user(
            cls.env, login="insights.manager@example.com", name="SYNTHETIC Manager",
            groups="base.group_user,faizy_core.group_faizy_manager")
        cls.ops = mail_new_test_user(
            cls.env, login="insights.ops@example.com", name="SYNTHETIC Ops",
            groups="base.group_user,faizy_core.group_faizy_ops")
        Partner = cls.env["res.partner"]
        cls.ae = cls.env.ref("base.ae")
        cls.cust = Partner.create({
            "name": "SYNTHETIC Insight", "is_faizy_customer": True, "country_id": cls.ae.id,
            "faizy_profession": "business"})
        cls.sample = Partner.create({
            "name": "SYNTHETIC Sample", "is_faizy_customer": True, "is_sample": True, "country_id": cls.ae.id})
        cls.service = cls.env["faizy.service"].search([], limit=1)
        cls.order = cls.env["faizy.order"].create({
            "partner_id": cls.cust.id, "service_id": cls.service.id, "title": "SYNTHETIC request", "city": "Karachi"})
        cls.env["faizy.service.wish"].create({"partner_id": cls.cust.id, "name": "SYNTHETIC car wash"})

    def _data(self, days=30):
        return self.env["faizy.insights"].with_user(self.manager).get_data(days=days)

    def _kpi(self, data, key):
        return next(kpi for kpi in data["kpis"] if kpi["key"] == key)

    def test_only_managers_may_open_it(self):
        with self.assertRaises(AccessError):
            self.env["faizy.insights"].with_user(self.ops).get_data()

    def test_counts_match_the_records_behind_them(self):
        data = self._data()
        Partner = self.env["res.partner"]
        for key in ("customers", "new_customers", "requests", "open", "wishes"):
            kpi = self._kpi(data, key)
            self.assertEqual(kpi["value"], self.env[kpi["model"]].search_count(kpi["domain"]), key)
        customers = self._kpi(data, "customers")
        self.assertIn(self.cust, Partner.search(customers["domain"]))
        self.assertNotIn(self.sample, Partner.search(customers["domain"]))

    def test_country_service_and_city_are_broken_down(self):
        charts = self._data()["charts"]
        country = next(row for row in charts["customers_by_country"]["rows"] if row["label"] == self.ae.display_name)
        self.assertIn(self.cust, self.env["res.partner"].search(country["domain"]))
        services = {row["label"]: row["value"] for row in charts["requests_by_service"]["rows"]}
        self.assertGreaterEqual(services[self.service.display_name], 1)
        self.assertIn("Karachi", [row["label"] for row in charts["requests_by_city"]["rows"]])
        self.assertIn("Business owner", [row["label"] for row in charts["customers_by_profession"]["rows"]])
        self.assertEqual(len(charts["signups"]["rows"]), 12)
        self.assertGreaterEqual(charts["signups"]["rows"][-1]["value"], 1)

    def test_top_customers_wishes_and_unused_services(self):
        data = self._data()
        top = next(row for row in data["top_customers"] if row["id"] == self.cust.id)
        self.assertEqual((top["country"], top["requests"]), (self.ae.name, 1))
        self.assertIn("SYNTHETIC car wash", [wish["name"] for wish in data["wishes"]])
        self.assertNotIn(self.service.name, data["unused_services"])

    def test_an_unknown_period_falls_back_to_thirty_days(self):
        self.assertEqual(self._data(days=13)["days"], 30)
