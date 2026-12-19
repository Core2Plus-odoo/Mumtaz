from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "pharma", "pharma_command")
class TestCommandCentre(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ops = cls.env["res.users"].create({
            "name": "cc_ops", "login": "cc_ops", "email": "cc_ops@example.test",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("pharma_core.group_pharma_dept_sales").id])],
        })
        cls.logi = cls.env["res.users"].create({
            "name": "cc_logi", "login": "cc_logi", "email": "cc_logi@example.test",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("pharma_core.group_pharma_dept_logistics").id])],
        })
        cls.boss = cls.env["res.users"].create({
            "name": "cc_boss", "login": "cc_boss", "email": "cc_boss@example.test",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id,
                                  cls.env.ref("pharma_core.group_pharma_dept_management").id])],
        })

    def _keys(self, user=None):
        Att = self.env["pharma.attention"].with_user(user) if user else self.env["pharma.attention"]
        Att.action_open_dashboard()
        return {a.key: a for a in Att.search([("create_uid", "=", (user or self.env.user).id)])}

    def test_empty_when_nothing_waits(self):
        self.env["pharma.channel.issue"].search([]).unlink()
        self.env["pharma.qc.batch"].search([]).unlink()
        keys = self._keys()
        self.assertNotIn("qc_awaiting", keys)
        self.assertNotIn("channel_issues", keys)

    def test_items_appear_with_exact_counts_and_drill(self):
        channel = self.env["pharma.channel"].create({"name": "CC Store", "code": "CCS", "channel_type": "store"})
        partner = self.env["res.partner"].create({"name": "CC Buyer"})
        channel.ingest_order("CC-1", partner, [{"external_sku": "NOPE", "qty": 1, "price_unit": 1.0}])
        channel.ingest_order("CC-2", partner, [{"external_sku": "NOPE2", "qty": 1, "price_unit": 1.0}])
        keys = self._keys(self.ops)
        item = keys["channel_issues"]
        self.assertEqual(item.severity, "high")
        action = item.with_user(self.ops).action_drill()
        shown = self.env[action["res_model"]].search(action["domain"])
        self.assertEqual(len(shown), item.count)
        self.assertEqual(item.count, self.env["pharma.channel.issue"].search_count([("state", "=", "open")]))

    def test_rebuild_is_not_cumulative(self):
        self._keys(self.ops)
        first = self.env["pharma.attention"].with_user(self.ops).search_count([("create_uid", "=", self.ops.id)])
        self._keys(self.ops)
        second = self.env["pharma.attention"].with_user(self.ops).search_count([("create_uid", "=", self.ops.id)])
        self.assertEqual(first, second)

    def test_a_line_shows_only_to_its_own_department(self):
        channel = self.env["pharma.channel"].create({"name": "CC Dept", "code": "CCD", "channel_type": "store"})
        partner = self.env["res.partner"].create({"name": "CC Dept Buyer"})
        channel.ingest_order("CCD-1", partner, [{"external_sku": "NOPE", "qty": 1, "price_unit": 1.0}])
        self.assertIn("channel_issues", self._keys(self.ops))    # Sales
        self.assertNotIn("channel_issues", self._keys(self.logi))  # Logistics
        self.assertIn("channel_issues", self._keys(self.boss))   # Management sees every department

