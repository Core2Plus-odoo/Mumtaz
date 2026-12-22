import json

from odoo.tests import tagged
from odoo.tests.common import HttpCase

PARAM = "faizy.app_signup"


@tagged("post_install", "-at_install", "faizy")
class TestAppSignup(HttpCase):
    """POST /api/care/signup: off by default, never attaches to an existing customer."""

    BODY = {
        "name": "SYNTHETIC App Customer",
        "phone": "+971500000001",
        "email": "synthetic.app@example.com",
        "password": "synthetic-pass-1",
        "country_code": "AE",
    }

    def _post(self, **override):
        body = dict(self.BODY, **override)
        response = self.url_open(
            "/api/care/signup", data=json.dumps(body), headers={"Content-Type": "application/json"}
        )
        return response.status_code, json.loads(response.text)

    def _on(self):
        params = self.env["ir.config_parameter"].sudo()
        params.set_param(PARAM, "on")
        params.set_param("faizy.app_signup_verify", "off")  # email proof is tested in TestAppSignupEmailCode

    def _users(self):
        return self.env["res.users"].with_context(active_test=False).search([("login", "=", self.BODY["email"])])

    def test_closed_unless_switched_on(self):
        status, data = self._post()
        self.assertEqual(status, 403)
        self.assertEqual(data["error"], "signup_closed")
        self.assertFalse(self._users())

    def test_creates_a_portal_customer_who_can_log_in(self):
        self._on()
        status, data = self._post()
        self.assertEqual(status, 200, data)
        user = self._users()
        self.assertEqual(len(user), 1)
        self.assertTrue(user.has_group("base.group_portal"))
        self.assertFalse(user.has_group("base.group_user"))
        self.assertTrue(user.partner_id.is_faizy_customer)
        self.assertEqual(user.partner_id.phone, self.BODY["phone"])
        self.assertEqual(user.partner_id.country_id.code, "AE")
        self.assertEqual(data["partner"]["id"], user.partner_id.id)
        self.authenticate(self.BODY["email"], self.BODY["password"])
        home = self.url_open("/api/care/home")
        self.assertEqual(home.status_code, 200, home.text)
        self.assertEqual(json.loads(home.text)["partner"]["id"], user.partner_id.id)

    def test_refuses_a_phone_already_on_file(self):
        self._on()
        existing = self.env["res.partner"].create(
            {"name": "SYNTHETIC Existing", "phone": self.BODY["phone"], "is_faizy_customer": True}
        )
        status, data = self._post()
        self.assertEqual(status, 409)
        self.assertEqual(data["error"], "already_registered")
        self.assertFalse(self._users())
        self.assertFalse(existing.user_ids)

    def test_refuses_an_email_already_on_file(self):
        self._on()
        self._post()
        status, data = self._post(phone="+971500000002")
        self.assertEqual(status, 409)
        self.assertEqual(len(self._users()), 1)

    def test_validates_the_body(self):
        self._on()
        status, data = self._post(name=" ", email="not-an-email", password="short", phone="")
        self.assertEqual(status, 400)
        self.assertEqual(set(data["errors"]), {"name", "phone", "email", "password"})
        self.assertFalse(self._users())

    def test_sixth_attempt_from_one_address_in_an_hour_is_refused(self):
        self._on()
        for n in range(5):
            status, data = self._post(email="not-an-email")
            self.assertEqual(status, 400, n)
        status, data = self._post()
        self.assertEqual(status, 429)
        self.assertEqual(data["error"], "too_many_attempts")
        self.assertFalse(self._users())

    def test_attempts_are_not_counted_while_sign_up_is_closed(self):
        for n in range(7):
            self._post()
        self.assertFalse(self.env["faizy.api.throttle"].sudo().search_count([]))

    def test_old_attempts_are_cleaned_up(self):
        Throttle = self.env["faizy.api.throttle"].sudo()
        row = Throttle.create({"scope": "signup", "key": "203.0.113.9"})
        self.env.cr.execute(
            "UPDATE faizy_api_throttle SET create_date = now() - interval '2 days' WHERE id = %s", [row.id]
        )
        Throttle.invalidate_model()
        Throttle._gc_attempts()
        self.assertFalse(row.exists())


@tagged("post_install", "-at_install", "faizy")
class TestAppApiCarriesNoPlanPrices(HttpCase):
    """The service catalogue the app shows before a request carries no price."""

    def test_request_options_have_no_price_fields(self):
        from odoo.addons.mail.tests.common import mail_new_test_user

        mail_new_test_user(self.env, login="noprice_cust", name="SYNTHETIC No Price", groups="base.group_portal")
        self.authenticate("noprice_cust", "noprice_cust")
        response = self.url_open("/api/care/request/options")
        self.assertEqual(response.status_code, 200, response.text)

        def keys(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    yield key
                    yield from keys(value)
            elif isinstance(node, list):
                for item in node:
                    yield from keys(item)

        for key in set(keys(json.loads(response.text))):
            for forbidden in ("price", "amount", "fee", "cost"):
                self.assertNotIn(forbidden, key.lower())


@tagged("post_install", "-at_install", "faizy")
class TestAppSignupEmailCode(HttpCase):
    """Sign-up needs the code that was emailed to the address."""

    EMAIL = "synthetic.code@example.com"
    BODY = {"name": "SYNTHETIC Code Customer", "phone": "+971500000077", "email": EMAIL, "password": "synthetic-pass-1"}

    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param(PARAM, "on")

    def _json(self, url, body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _ask(self, email=None):
        return self._json("/api/care/signup/code", {"email": email or self.EMAIL})

    def _mail(self):
        return self.env["mail.mail"].sudo().search([("email_to", "=", self.EMAIL)])

    def _code(self):
        mail = self._mail()
        self.assertEqual(len(mail), 1)
        return mail.subject.rsplit(" ", 1)[-1]

    def _users(self):
        return self.env["res.users"].with_context(active_test=False).search([("login", "=", self.EMAIL)])

    def test_sign_up_without_a_code_is_refused(self):
        status, data = self._json("/api/care/signup", self.BODY)
        self.assertEqual(status, 400)
        self.assertEqual(data["errors"], {"code": "invalid"})
        self.assertFalse(self._users())

    def test_the_emailed_code_works_once(self):
        self.assertEqual(self._ask(), (200, {"ok": True}))
        code = self._code()
        self.assertRegex(code, r"^\d{6}$")
        stored = self.env["faizy.signup.code"].sudo().search([("email", "=", self.EMAIL)])
        self.assertNotIn(code, stored.code_hash)
        status, data = self._json("/api/care/signup", dict(self.BODY, code=code))
        self.assertEqual(status, 200, data)
        self.assertEqual(len(self._users()), 1)
        self.assertFalse(stored.exists())

    def test_a_wrong_code_is_refused_and_five_wrong_tries_burn_it(self):
        self._ask()
        code = self._code()
        wrong = "000000" if code != "000000" else "111111"
        status, data = self._json("/api/care/signup", dict(self.BODY, code=wrong))
        self.assertEqual(status, 400)
        self.assertEqual(data["errors"], {"code": "invalid"})
        # The other wrong tries go straight to the model: the route's own
        # limit of five attempts an hour per address would stop them first.
        Code = self.env["faizy.signup.code"].sudo()
        for n in range(4):
            self.assertFalse(Code.check(self.EMAIL, wrong), n)
        status, data = self._json("/api/care/signup", dict(self.BODY, code=code))
        self.assertEqual(status, 400)
        self.assertFalse(self._users())

    def test_an_expired_code_is_refused(self):
        self._ask()
        code = self._code()
        self.env.cr.execute("UPDATE faizy_signup_code SET expires_at = now() - interval '1 minute'")
        self.env["faizy.signup.code"].invalidate_model()
        status, data = self._json("/api/care/signup", dict(self.BODY, code=code))
        self.assertEqual(status, 400)
        self.assertFalse(self._users())

    def test_a_code_for_one_email_does_not_work_for_another(self):
        self._ask()
        code = self._code()
        status, data = self._json("/api/care/signup", dict(self.BODY, email="synthetic.other@example.com", code=code))
        self.assertEqual(status, 400)

    def test_an_existing_customer_gets_the_same_answer(self):
        """Was "and no email" until decision §72: silence left people waiting for a code."""
        self.env["res.partner"].create({"name": "SYNTHETIC Known", "email": self.EMAIL})
        self.assertEqual(self._ask(), (200, {"ok": True}))
        self.assertEqual(len(self._mail()), 1, "a customer the team saved gets their code")

    def test_closed_and_invalid_email(self):
        self.assertEqual(self._ask("not-an-email")[0], 400)
        self.env["ir.config_parameter"].sudo().set_param(PARAM, "off")
        self.assertEqual(self._ask()[0], 403)
        self.assertFalse(self._mail())

    # ── an address Faizy already knows (decision §72) ────────────────────

    def test_an_address_with_a_login_gets_a_note_not_silence(self):
        self._ask()
        self._json("/api/care/signup", dict(self.BODY, code=self._code()))
        self._mail().unlink()
        self.assertEqual(self._ask(), (200, {"ok": True}), "the app is told the same thing")
        mail = self._mail()
        self.assertEqual(mail.subject, "You are already with Faizy")
        self.assertIn("Forgot password", mail.body_html)
        self.assertFalse(self.env["faizy.signup.code"].sudo().search([("email", "=", self.EMAIL)]))

    def test_a_customer_the_team_saved_gets_the_code_and_their_own_record(self):
        saved = self.env["res.partner"].create({
            "name": "SYNTHETIC Saved By Team", "email": self.EMAIL, "phone": self.BODY["phone"],
        })
        self.assertEqual(self._ask(), (200, {"ok": True}))
        status, data = self._json("/api/care/signup", dict(self.BODY, code=self._code()))
        self.assertEqual(status, 200, data)
        user = self._users()
        self.assertEqual(user.partner_id, saved, "the login is on the record the team had")
        self.assertEqual(saved.name, "SYNTHETIC Saved By Team", "their record keeps its name")
        self.assertTrue(saved.is_faizy_customer)
        self.assertTrue(user.has_group("base.group_portal"))
        self.assertEqual(
            self.env["res.partner"].with_context(active_test=False).search_count([("email", "=ilike", self.EMAIL)]), 1)

    def test_a_vendor_or_a_shared_address_is_not_claimed(self):
        vendor = self.env["res.partner"].create({
            "name": "SYNTHETIC Vendor", "email": self.EMAIL, "is_faizy_vendor": True,
        })
        self._ask()
        self.assertEqual(self._mail().subject, "You are already with Faizy")
        status, data = self._json("/api/care/signup", dict(self.BODY, code="000000"))
        self.assertIn(status, (400, 409))
        self.assertFalse(self._users())
        self.assertFalse(vendor.user_ids)
        vendor.is_faizy_vendor = False
        self.env["res.partner"].create({"name": "SYNTHETIC Twin", "email": self.EMAIL})
        self._mail().unlink()
        self._ask()
        self.assertEqual(self._mail().subject, "You are already with Faizy", "two records: left to the team")
