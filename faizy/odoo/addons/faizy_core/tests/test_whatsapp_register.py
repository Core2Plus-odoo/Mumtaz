from unittest.mock import Mock, patch

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

SEND = "odoo.addons.faizy_core.models.faizy_whatsapp_transport.requests.post"


@tagged("post_install", "-at_install", "faizy")
class TestWhatsappRegister(TransactionCase):
    """The settings button registers the number with Meta once, and the PIN is not kept (decision §78)."""

    def setUp(self):
        super().setUp()
        self.company = self.env.company
        self.company.write({
            "faizy_whatsapp_provider": "meta",
            "faizy_whatsapp_meta_token": "SYNTHETIC-TOKEN",
            "faizy_whatsapp_meta_phone_id": "000111",
        })
        self.calls = []

    def _meta(self, status=200):
        def post(url, headers=None, json=None, timeout=None):
            self.calls.append({"url": url, "json": json})
            reply = Mock()
            reply.status_code = status
            reply.json.return_value = {"success": True} if status < 400 else {"error": {"message": "synthetic refusal"}}
            reply.text = ""
            return reply
        return patch(SEND, side_effect=post)

    def test_register_calls_meta_with_the_pin(self):
        with self._meta():
            self.assertTrue(self.company._faizy_whatsapp_register("123456"))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.calls[0]["url"].endswith("/000111/register"))
        self.assertEqual(self.calls[0]["json"], {"messaging_product": "whatsapp", "pin": "123456"})

    def test_bad_pin_or_missing_token_calls_nothing(self):
        with self._meta():
            for pin in ("", "12345", "1234567", "abcdef"):
                with self.assertRaises(UserError):
                    self.company._faizy_whatsapp_register(pin)
            self.company.faizy_whatsapp_meta_token = False
            with self.assertRaises(UserError):
                self.company._faizy_whatsapp_register("123456")
        self.assertFalse(self.calls)

    def test_meta_refusal_is_shown(self):
        with self._meta(status=400), self.assertRaisesRegex(UserError, "synthetic refusal"):
            self.company._faizy_whatsapp_register("123456")

    def test_button_is_for_administrators_and_forgets_the_pin(self):
        settings = self.env["res.config.settings"].create({"faizy_whatsapp_register_pin": "123456"})
        staff = mail_new_test_user(
            self.env, login="wa.staff@example.com", name="SYNTHETIC Staff",
            groups="base.group_user,faizy_core.group_faizy_ops")
        with self._meta():
            with self.assertRaises(AccessError):
                settings.with_user(staff).action_faizy_whatsapp_register()
            self.assertFalse(self.calls)
            settings.action_faizy_whatsapp_register()
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(settings.faizy_whatsapp_register_pin)

    def test_settings_write_the_switches(self):
        self.env["res.config.settings"].create({
            "faizy_whatsapp_otp": "on", "faizy_whatsapp_otp_template": "synthetic_login_code"}).execute()
        params = self.env["ir.config_parameter"].sudo()
        self.assertEqual(params.get_param("faizy.app_whatsapp_otp"), "on")
        self.assertEqual(params.get_param("faizy.whatsapp_otp_template"), "synthetic_login_code")
