from odoo.tests import tagged
from odoo.tests.common import TransactionCase

APPS = {
    "command": "pharma_command_centre.menu_pharma_command_centre",
    "quality": "pharma_quality_release.menu_pharma_quality_app",
    "channels": "pharma_channel_hub.menu_pharma_channel_app",
    "courier": "pharma_courier_cod.menu_pharma_courier_app",
    "recon": "pharma_reconciliation_hub.menu_pharma_recon_app",
    "partner": "pharma_reconciliation_hub.menu_pharma_partner_app",
    "tax": "pharma_pk_tax_core.menu_pharma_tax_app",
    "admin": "pharma_core.menu_pharma_admin_app",
}
EVERYTHING = set(APPS) - {"admin"}
# role group -> the pharma apps that person sees
EXPECTED = {
    "pharma_core.group_pharma_user": {"command"},
    "pharma_core.group_pharma_dept_quality": {"command", "quality"},
    "pharma_quality_release.group_pharma_quality_analyst": {"command", "quality"},
    "pharma_quality_release.group_pharma_quality_approver": {"command", "quality"},
    "pharma_core.group_pharma_dept_sales": {"command", "channels"},
    "pharma_core.group_pharma_dept_logistics": {"command", "courier"},
    "pharma_core.group_pharma_finance": {"command", "channels", "courier", "recon", "partner", "tax"},
    "pharma_core.group_pharma_dept_tax": {"command", "tax"},
    "pharma_core.group_pharma_tax_approver": {"command", "tax"},
    "pharma_core.group_pharma_dept_management": EVERYTHING,
    "pharma_core.group_pharma_admin": set(APPS),
}


@tagged("post_install", "-at_install", "pharma")
class TestDepartmentApps(TransactionCase):
    """Each department sees its own apps and no others. Visibility only: record rights are tested per module."""

    def _apps(self, group):
        user = self.env["res.users"].create({
            "name": group, "login": group, "email": "dept@example.test",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id, self.env.ref(group).id])]})
        visible = self.env["ir.ui.menu"].with_user(user)._visible_menu_ids()
        return {key for key, xmlid in APPS.items() if self.env.ref(xmlid).id in visible}

    def test_each_role_sees_its_own_apps(self):
        for group, expected in EXPECTED.items():
            self.assertEqual(self._apps(group), expected, group)

    def test_the_auditor_sees_every_app_but_admin(self):
        if not self.env.ref("pharma_auditor.group_pharma_auditor", raise_if_not_found=False):
            self.skipTest("pharma_auditor not installed")
        self.assertEqual(self._apps("pharma_auditor.group_pharma_auditor"), EVERYTHING)
