from odoo.tests import TransactionCase, tagged

HIDDEN = ["needs_assignment", "bridge_requests", "product_requests", "wallet", "whatsapp", "sample_data"]
DAILY = ["orders", "vendor_contacts", "routes"]


@tagged("post_install", "-at_install")
class TestMenuTidy(TransactionCase):
    def test_redundant_menus_are_hidden_not_deleted(self):
        for name in HIDDEN:
            menu = self.env.ref("faizy_core.menu_faizy_%s" % name)
            self.assertFalse(menu.active, name)

    def test_daily_screens_stay(self):
        for name in DAILY:
            self.assertTrue(self.env.ref("faizy_core.menu_faizy_%s" % name).active, name)
