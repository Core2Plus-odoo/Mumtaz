from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "pharma", "pharma_workspace")
class TestWorkspace(TransactionCase):
    """DEMO / fictional data only. Each department sees only its own queues; actions run as the user, through the
    business methods, so their checks (maker-checker, required facts) still hold."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env

        def user(login, *groups):
            return env["res.users"].with_context(no_reset_password=True).create({
                "name": login, "login": login, "email": login + "@example.test",
                "group_ids": [(6, 0, [env.ref("base.group_user").id, *[env.ref(g).id for g in groups]])]})
        cls.analyst = user("pw_analyst", "stock.group_stock_user", "pharma_core.group_pharma_dept_quality",
                           "pharma_quality_release.group_pharma_quality_analyst")
        cls.approver = user("pw_approver", "stock.group_stock_user", "pharma_core.group_pharma_dept_quality",
                            "pharma_quality_release.group_pharma_quality_approver")
        cls.fin = user("pw_fin", "pharma_core.group_pharma_finance")
        cls.product = env["product.product"].create({"name": "PW Material", "is_storable": True, "tracking": "lot"})
        cls.lot = env["stock.lot"].create({"name": "PW-LOT-1", "product_id": cls.product.id,
                                           "company_id": env.company.id})
        cls.batch = env["pharma.qc.batch"].with_user(cls.analyst).create(
            {"product_id": cls.product.id, "lot_id": cls.lot.id, "quantity": 10})
        cls.WS = env["pharma.workspace"]

    def test_each_department_sees_only_its_own_work(self):
        quality = self.WS.with_user(self.analyst).get_roles()
        self.assertEqual([r["key"] for r in quality["roles"]], ["quality"])
        self.assertFalse(quality["overview"])
        finance = self.WS.with_user(self.fin).get_roles()
        self.assertEqual([r["key"] for r in finance["roles"]], ["finance"])
        with self.assertRaises(AccessError):
            self.WS.with_user(self.fin).get_items("qc_quarantine")
        admin = self.WS.get_roles()
        self.assertTrue(admin["overview"])
        self.assertIn("quality", [r["key"] for r in admin["roles"]])

    def test_actions_offered_follow_the_role(self):
        analyst = self.WS.with_user(self.analyst).get_items("qc_quarantine")
        self.assertIn(self.batch.id, [i["id"] for i in analyst["items"]])
        self.assertEqual([a["method"] for a in analyst["actions"]], ["action_start_testing"])
        approver = self.WS.with_user(self.approver).get_items("qc_quarantine")
        self.assertIn("action_reject", [a["method"] for a in approver["actions"]])
        with self.assertRaises(AccessError):   # not offered to this user, so not runnable either
            self.WS.with_user(self.analyst).run_action("qc_quarantine", self.batch.id, "action_reject",
                                                       {"reject_reason": "x"})
        with self.assertRaises(AccessError):   # never an arbitrary method
            self.WS.with_user(self.analyst).run_action("qc_quarantine", self.batch.id, "unlink")

    def test_release_in_place_keeps_the_business_checks(self):
        WS = self.WS
        with self.assertRaises(UserError):     # no test line yet: the batch's own rule refuses
            WS.with_user(self.analyst).run_action("qc_quarantine", self.batch.id, "action_start_testing")
        self.env["pharma.qc.test.line"].create({"batch_id": self.batch.id, "name": "Assay", "result": "pass"})
        WS.with_user(self.analyst).run_action("qc_quarantine", self.batch.id, "action_start_testing")
        self.assertEqual(self.batch.state, "testing")
        with self.assertRaises(UserError):     # gone from that queue
            WS.with_user(self.analyst).run_action("qc_quarantine", self.batch.id, "action_start_testing")
        WS.with_user(self.approver).run_action("qc_testing", self.batch.id, "action_release")
        self.assertEqual((self.batch.state, self.batch.released_by_id), ("released", self.approver))

    def test_an_action_with_inputs_needs_them_and_writes_only_them(self):
        WS = self.WS.with_user(self.approver)
        with self.assertRaises(UserError):
            WS.run_action("qc_quarantine", self.batch.id, "action_reject", {"reject_reason": "  "})
        WS.run_action("qc_quarantine", self.batch.id, "action_reject",
                      {"reject_reason": "Out of specification", "quantity": 999})
        self.assertEqual((self.batch.state, self.batch.reject_reason, self.batch.quantity),
                         ("rejected", "Out of specification", 10))
