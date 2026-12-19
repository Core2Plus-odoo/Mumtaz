from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

AUDITOR = "pharma_auditor.group_pharma_auditor"


@tagged("post_install", "-at_install", "pharma", "pharma_auditor")
class TestAuditor(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.auditor = cls.env["res.users"].create({
            "name": "aud_test", "login": "aud_test", "email": "aud_test@example.test",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref(AUDITOR).id])],
        })

    def _business_models(self):
        return [m for name, m in self.env.registry.items()
                if name.startswith("pharma.") and not m._abstract and not m._transient]

    def test_auditor_reads_every_pharma_model_and_changes_none(self):
        models = self._business_models()
        self.assertGreaterEqual(len(models), 20)
        for cls_model in models:
            model = self.env[cls_model._name].with_user(self.auditor)
            model.check_access("read")
            for op in ("write", "create", "unlink"):
                with self.assertRaises(AccessError, msg="%s allows %s to the Auditor" % (model._name, op)):
                    model.check_access(op)

    def test_auditor_cannot_hold_an_acting_role(self):
        for xmlid in ("pharma_core.group_pharma_finance", "pharma_core.group_pharma_tax_approver",
                      "pharma_quality_release.group_pharma_quality_approver", "pharma_core.group_pharma_admin"):
            with self.assertRaises(ValidationError):
                self.auditor.write({"group_ids": [(4, self.env.ref(xmlid).id)]})
            self.auditor.invalidate_recordset()

    def test_acting_user_cannot_be_given_auditor(self):
        finance = self.env["res.users"].create({
            "name": "aud_fin", "login": "aud_fin", "email": "aud_fin@example.test",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref("pharma_core.group_pharma_finance").id])],
        })
        with self.assertRaises(ValidationError):
            finance.write({"group_ids": [(4, self.env.ref(AUDITOR).id)]})

    def test_auditor_sees_the_apps(self):
        menus = self.env["ir.ui.menu"].with_user(self.auditor).load_menus_root()
        names = {m["name"] for m in menus["children"]}
        for expected in ("Command Centre", "Quality", "Sales Channels", "Courier COD"):
            self.assertIn(expected, names)
