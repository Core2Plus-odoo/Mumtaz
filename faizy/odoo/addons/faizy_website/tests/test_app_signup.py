import json
from unittest.mock import Mock, patch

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


@tagged("post_install", "-at_install", "faizy")
class TestAppSignupWhatsappCode(HttpCase):
    """With `faizy.app_whatsapp_otp` on, sign-up also needs a code sent to the WhatsApp number (decision §78)."""

    EMAIL = "synthetic.wa@example.com"
    PHONE = "+971500000088"
    BODY = {"name": "SYNTHETIC WhatsApp Customer", "phone": PHONE, "email": EMAIL, "password": "synthetic-pass-1"}
    SEND = "odoo.addons.faizy_core.models.faizy_whatsapp_transport.requests.post"

    def setUp(self):
        super().setUp()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param(PARAM, "on")
        params.set_param("faizy.app_whatsapp_otp", "on")
        params.set_param("faizy.whatsapp_otp_template", "synthetic_login_code")
        self.env.company.sudo().write({
            "faizy_whatsapp_provider": "meta",
            "faizy_whatsapp_meta_token": "SYNTHETIC-TOKEN",
            "faizy_whatsapp_meta_phone_id": "000000",
        })
        self.sent = []
        # These tests make more calls from one address than a real person may in an hour.
        limit = patch("odoo.addons.faizy_website.controllers.api.FaizyCareAPI._SIGNUP_PER_ADDRESS", 100)
        limit.start()
        self.addCleanup(limit.stop)

    def _meta(self, status=200):
        def post(url, headers=None, json=None, timeout=None):
            self.sent.append({"url": url, "json": json})
            reply = Mock()
            reply.status_code = status
            reply.json.return_value = {"messages": [{"id": "wamid.SYNTHETIC"}]} if status < 400 else {
                "error": {"message": "synthetic failure"}}
            reply.text = ""
            return reply
        return patch(self.SEND, side_effect=post)

    def _json(self, url, body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _ask_whatsapp(self, phone=None):
        return self._json("/api/care/signup/whatsapp-code", {"phone": phone or self.PHONE})

    def _email_code(self):
        self.assertEqual(self._json("/api/care/signup/code", {"email": self.EMAIL})[0], 200)
        mail = self.env["mail.mail"].sudo().search([("email_to", "=", self.EMAIL)], order="id desc", limit=1)
        return mail.subject.rsplit(" ", 1)[-1]

    def _wa_code(self):
        return self.sent[-1]["json"]["template"]["components"][0]["parameters"][0]["text"]

    def _users(self):
        return self.env["res.users"].with_context(active_test=False).search([("login", "=", self.EMAIL)])

    def test_switched_off_nothing_is_sent_and_sign_up_is_as_before(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.app_whatsapp_otp", "off")
        with self._meta():
            self.assertEqual(self._ask_whatsapp(), (200, {"ok": True, "required": False}))
        self.assertFalse(self.sent)
        status, _data = self._json("/api/care/signup", dict(self.BODY, code=self._email_code()))
        self.assertEqual(status, 200)
        self.assertTrue(self._users())

    def test_code_goes_to_the_number_through_the_authentication_template(self):
        with self._meta():
            self.assertEqual(self._ask_whatsapp(), (200, {"ok": True, "required": True}))
        self.assertEqual(len(self.sent), 1)
        body = self.sent[0]["json"]
        self.assertEqual(body["to"], "971500000088")
        self.assertEqual(body["template"]["name"], "synthetic_login_code")
        self.assertRegex(self._wa_code(), r"^\d{6}$")
        self.assertEqual(body["template"]["components"][1]["parameters"][0]["text"], self._wa_code())

    def test_code_is_kept_only_as_a_hash_and_staff_cannot_read_it(self):
        with self._meta():
            self._ask_whatsapp()
        code = self._wa_code()
        stored = self.env["faizy.signup.code"].sudo().search([("email", "=", "wa:" + self.PHONE)])
        self.assertEqual(len(stored), 1)
        self.assertNotIn(code, stored.code_hash)
        self.assertFalse(self.env["faizy.whatsapp.message"].sudo().search([("phone", "=", self.PHONE)]))
        self.assertFalse(self.env["mail.message"].sudo().search([("body", "ilike", code)]))

    def test_sign_up_needs_both_codes(self):
        with self._meta():
            self._ask_whatsapp()
        wa = self._wa_code()
        status, data = self._json("/api/care/signup", dict(self.BODY, code=self._email_code()))
        self.assertEqual((status, data["errors"]), (400, {"wa_code": "invalid"}))
        self.assertFalse(self._users())
        wrong = "%06d" % ((int(wa) + 1) % 1000000)
        status, data = self._json("/api/care/signup", dict(self.BODY, code=self._email_code(), wa_code=wrong))
        self.assertEqual((status, data["errors"]), (400, {"wa_code": "invalid"}))
        status, data = self._json("/api/care/signup", dict(self.BODY, code="000000", wa_code=wa))
        self.assertEqual((status, data["errors"]), (400, {"code": "invalid"}))
        self.assertFalse(self._users())
        status, _data = self._json("/api/care/signup", dict(self.BODY, code=self._email_code(), wa_code=wa))
        self.assertEqual(status, 200)
        self.assertEqual(self._users().partner_id.phone, self.PHONE)

    def test_a_code_works_once_and_only_for_its_own_number(self):
        with self._meta():
            self._ask_whatsapp()
            wa = self._wa_code()
            self._ask_whatsapp("+971500000099")
        other = dict(self.BODY, phone="+971500000099", email="synthetic.wa2@example.com")
        self._json("/api/care/signup/code", {"email": other["email"]})
        mail = self.env["mail.mail"].sudo().search([("email_to", "=", other["email"])], limit=1)
        status, data = self._json("/api/care/signup", dict(other, code=mail.subject.rsplit(" ", 1)[-1], wa_code=wa))
        self.assertEqual((status, data["errors"]), (400, {"wa_code": "invalid"}))
        status, _data = self._json("/api/care/signup", dict(self.BODY, code=self._email_code(), wa_code=wa))
        self.assertEqual(status, 200)
        self.assertFalse(self.env["faizy.signup.code"].sudo().search([("email", "=", "wa:" + self.PHONE)]))

    def test_one_number_gets_three_codes_an_hour(self):
        with self._meta():
            for _attempt in range(3):
                self.assertEqual(self._ask_whatsapp()[0], 200)
            status, data = self._ask_whatsapp()
        self.assertEqual((status, data["error"]), (429, "too_many_attempts"))
        self.assertEqual(len(self.sent), 3)

    def test_same_answer_for_a_number_already_on_record(self):
        self.env["res.partner"].sudo().create({"name": "SYNTHETIC Existing", "phone": self.PHONE, "is_faizy_customer": True})
        with self._meta():
            self.assertEqual(self._ask_whatsapp(), (200, {"ok": True, "required": True}))

    def test_bad_number_is_refused_before_anything_is_sent(self):
        with self._meta():
            status, data = self._ask_whatsapp("0300 1234567")
        self.assertEqual((status, data["errors"]), (400, {"phone": "needs_country_code"}))
        self.assertFalse(self.sent)

    def test_not_set_up_or_meta_refuses_says_unavailable_and_keeps_sign_up_closed(self):
        with self._meta(status=400):
            status, data = self._ask_whatsapp()
        self.assertEqual((status, data["error"]), (503, "whatsapp_unavailable"))
        self.env["ir.config_parameter"].sudo().set_param("faizy.whatsapp_otp_template", "")
        with self._meta():
            status, data = self._ask_whatsapp("+971500000077")
        self.assertEqual((status, data["error"]), (503, "whatsapp_unavailable"))
        status, data = self._json("/api/care/signup", dict(self.BODY, code=self._email_code()))
        self.assertEqual((status, data["errors"]), (400, {"wa_code": "invalid"}))
        self.assertFalse(self._users())

    def test_closed_sign_up_sends_nothing(self):
        self.env["ir.config_parameter"].sudo().set_param(PARAM, "off")
        with self._meta():
            status, data = self._ask_whatsapp()
        self.assertEqual((status, data["error"]), (403, "signup_closed"))
        self.assertFalse(self.sent)
