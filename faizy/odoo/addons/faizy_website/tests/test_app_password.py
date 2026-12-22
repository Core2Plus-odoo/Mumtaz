import json
from unittest.mock import patch

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessDenied
from odoo.tests import tagged
from odoo.tests.common import HttpCase

ISSUE = "odoo.addons.faizy_website.models.signup_code.secrets.randbelow"


@tagged("post_install", "-at_install", "faizy")
class TestAppPasswordReset(HttpCase):
    """Forgotten password: a code to the sign-in email, customers only."""

    def setUp(self):
        super().setUp()
        self.cust = mail_new_test_user(
            self.env, login="reset.cust@example.com", email="reset.cust@example.com",
            name="SYNTHETIC Reset", groups="base.group_portal")
        self.staff = mail_new_test_user(
            self.env, login="reset.staff@example.com", email="reset.staff@example.com",
            name="SYNTHETIC Staff", groups="base.group_user")

    def _post(self, path, **body):
        response = self.url_open(path, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _codes(self, email):
        return self.env["faizy.signup.code"].sudo().search([("email", "=", "reset:" + email)])

    def _can_sign_in(self, user, password):
        try:
            user.with_user(user)._check_credentials({"type": "password", "password": password}, {"interactive": True})
            return True
        except AccessDenied:
            return False

    def test_customer_resets_with_the_emailed_code(self):
        with patch(ISSUE, return_value=123456):
            status, data = self._post("/api/care/password/code", email="Reset.Cust@example.com ")
        self.assertEqual((status, data), (200, {"ok": True}))
        self.assertEqual(len(self._codes("reset.cust@example.com")), 1)
        self.assertNotIn("123456", json.dumps(data))
        status, data = self._post("/api/care/password/reset", email="reset.cust@example.com",
                                  code="000000", password="new-synthetic-pass")
        self.assertEqual((status, data["errors"]), (400, {"code": "invalid"}))
        self.assertFalse(self._can_sign_in(self.cust, "new-synthetic-pass"))
        status, data = self._post("/api/care/password/reset", email="reset.cust@example.com",
                                  code="123456", password="new-synthetic-pass")
        self.assertEqual((status, data), (200, {"ok": True}))
        self.assertTrue(self._can_sign_in(self.cust, "new-synthetic-pass"))
        self.assertFalse(self._can_sign_in(self.cust, "reset.cust@example.com"), "old password no longer works")
        # A code works once.
        status, data = self._post("/api/care/password/reset", email="reset.cust@example.com",
                                  code="123456", password="another-synthetic-pass")
        self.assertEqual(status, 400)
        self.assertFalse(self._can_sign_in(self.cust, "another-synthetic-pass"))

    def test_staff_and_unknown_emails_get_the_same_answer_and_no_code(self):
        for email in ("reset.staff@example.com", "nobody@example.com"):
            status, data = self._post("/api/care/password/code", email=email)
            self.assertEqual((status, data), (200, {"ok": True}), email)
            self.assertFalse(self._codes(email), email)
        # Even with a code planted for a staff login, the reset is refused.
        self.env["faizy.signup.code"].sudo().create({
            "email": "reset:reset.staff@example.com",
            "code_hash": self.env["faizy.signup.code"].sudo()._hash("reset:reset.staff@example.com", "654321"),
            "expires_at": "2099-01-01 00:00:00",
        })
        status, data = self._post("/api/care/password/reset", email="reset.staff@example.com",
                                  code="654321", password="new-synthetic-pass")
        self.assertEqual((status, data["errors"]), (400, {"code": "invalid"}))
        self.assertFalse(self._can_sign_in(self.staff, "new-synthetic-pass"))

    def test_bad_input_and_wrong_content_type(self):
        status, data = self._post("/api/care/password/code", email="not-an-email")
        self.assertEqual((status, data["errors"]), (400, {"email": "invalid"}))
        status, data = self._post(
            "/api/care/password/reset", email="reset.cust@example.com", code="1", password="short")
        self.assertEqual((status, data["errors"]), (400, {"password": "too_short"}))
        response = self.url_open("/api/care/password/reset", data="{}", headers={"Content-Type": "text/plain"})
        self.assertEqual(response.status_code, 415)

    def test_five_wrong_codes_burn_the_code(self):
        with patch(ISSUE, return_value=111111):
            self._post("/api/care/password/code", email="reset.cust@example.com")
        self.env["faizy.api.throttle"].sudo().search([]).unlink()
        for n in range(5):
            self._post("/api/care/password/reset", email="reset.cust@example.com",
                       code="22222%s" % n, password="new-synthetic-pass")
            self.env["faizy.api.throttle"].sudo().search([]).unlink()
        status, data = self._post("/api/care/password/reset", email="reset.cust@example.com",
                                  code="111111", password="new-synthetic-pass")
        self.assertEqual(status, 400)
        self.assertFalse(self._can_sign_in(self.cust, "new-synthetic-pass"))

    def test_requests_are_rate_limited(self):
        for n in range(3):
            self.assertEqual(self._post("/api/care/password/code", email="reset.cust@example.com")[0], 200, n)
        status, data = self._post("/api/care/password/code", email="reset.cust@example.com")
        self.assertEqual((status, data["error"]), (429, "too_many_attempts"))
