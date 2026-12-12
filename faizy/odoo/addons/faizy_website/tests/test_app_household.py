import json
from unittest.mock import patch

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase

ISSUE = "odoo.addons.faizy_website.models.signup_code.secrets.randbelow"
WIFE = "synthetic.wife@example.com"


@tagged("post_install", "-at_install", "faizy")
class TestAppHousehold(HttpCase):
    """One family, several logins: invite, join at sign-up, shared family and requests."""

    def setUp(self):
        super().setUp()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("faizy.app_signup", "on")
        params.set_param("faizy.service_cities", False)
        self.owner = mail_new_test_user(
            self.env, login="house.owner@example.com", email="house.owner@example.com",
            name="SYNTHETIC Owner", groups="base.group_portal")
        self.owner.partner_id.is_faizy_customer = True
        self.stranger = mail_new_test_user(
            self.env, login="house.stranger@example.com", email="house.stranger@example.com",
            name="SYNTHETIC Stranger", groups="base.group_portal")
        self.stranger.partner_id.is_faizy_customer = True
        Member = self.env["faizy.family.member"]
        self.wife = Member.create({
            "partner_id": self.owner.partner_id.id, "name": "SYNTHETIC Wife",
            "relationship": "spouse", "city": "Karachi"})
        self.mother = Member.create({
            "partner_id": self.owner.partner_id.id, "name": "SYNTHETIC Ammi",
            "relationship": "mother", "city": "Karachi"})

    def _post(self, url, **body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _get(self, url):
        return json.loads(self.url_open(url).text)

    def _invite(self):
        self.authenticate("house.owner@example.com", "house.owner@example.com")
        status, data = self._post("/api/care/family/%s/invite" % self.wife.id, email=WIFE.upper())
        self.assertEqual(status, 200, data)
        self.authenticate(None, None)
        return data

    def _join(self, code="123456", **override):
        with patch(ISSUE, return_value=123456):
            status, data = self._post("/api/care/signup/code", email=WIFE)
        self.assertEqual((status, data), (200, {"ok": True}))
        body = dict(name="SYNTHETIC Wife", phone="+971500000077", email=WIFE,
                    password="synthetic-pass-9", code=code, **override)
        return self._post("/api/care/signup", **body)

    def _login_user(self):
        return self.env["res.users"].search([("login", "=", WIFE)])

    def test_invite_then_sign_up_joins_the_family(self):
        data = self._invite()
        self.assertEqual(data["member"]["app_access"], "invited")
        self.assertEqual(self.wife.email, WIFE)
        status, data = self._join()
        self.assertEqual(status, 200, data)
        self.assertTrue(data["joined_family"])
        user = self._login_user()
        self.assertEqual(len(user), 1)
        self.assertTrue(user._is_portal())
        self.assertEqual(user.partner_id.faizy_household_id, self.owner.partner_id)
        self.assertFalse(user.partner_id.is_faizy_customer, "a family login is not a second customer")
        self.assertEqual(self.wife.app_partner_id, user.partner_id)
        self.assertEqual(self.wife.app_access, "active")

    def test_join_needs_the_emailed_code_even_with_verification_off(self):
        self._invite()
        self.env["ir.config_parameter"].sudo().set_param("faizy.app_signup_verify", "off")
        status, data = self._join(code="000000")
        self.assertEqual((status, data["errors"]), (400, {"code": "invalid"}))
        self.assertFalse(self._login_user())

    def test_family_login_shares_family_plan_and_requests(self):
        self._invite()
        self._join()
        self.authenticate(WIFE, "synthetic-pass-9")
        home = self._get("/api/care/home")
        self.assertEqual(home["partner"]["first_name"], "SYNTHETIC")
        self.assertEqual(home["household"], {"is_owner": False, "owner_name": "SYNTHETIC Owner"})
        self.assertEqual({m["name"] for m in home["family"]}, {"SYNTHETIC Wife", "SYNTHETIC Ammi"})
        self.assertEqual(home["free_activities"], self.owner.partner_id.faizy_free_activities)
        service = self.env["faizy.service"].search([("active", "=", True), ("needs_delivery", "=", False)], limit=1)
        status, data = self._post(
            "/api/care/request", service_id=service.id, family_member_id=self.mother.id,
            city="Karachi", description="SYNTHETIC shared request", client_request_id="house-1")
        self.assertEqual(status, 200, data)
        order = self.env["faizy.order"].browse(data["order"]["id"])
        self.assertEqual(order.partner_id, self.owner.partner_id, "filed on the family account")
        self.assertEqual(order.requested_by_id, self._login_user().partner_id)
        self.assertEqual(self._get("/api/care/profile")["household"]["is_owner"], False)
        # The owner sees it too.
        self.authenticate("house.owner@example.com", "house.owner@example.com")
        self.assertIn(order.id, [o["id"] for o in self._get("/api/care/orders")["orders"]])
        self.assertTrue(self._get("/api/care/home")["household"]["is_owner"])

    def test_family_login_cannot_invite_and_strangers_see_nothing(self):
        self._invite()
        self._join()
        self.authenticate(WIFE, "synthetic-pass-9")
        status, data = self._post("/api/care/family/%s/invite" % self.mother.id, email="x@example.com")
        self.assertEqual((status, data["error"]), (403, "owner_only"))
        self.authenticate("house.stranger@example.com", "house.stranger@example.com")
        status, data = self._post("/api/care/family/%s/invite" % self.mother.id, email="x@example.com")
        self.assertEqual(status, 404)
        self.assertEqual(self._get("/api/care/home")["family"], [])

    def test_invite_refuses_an_email_already_in_use(self):
        self.authenticate("house.owner@example.com", "house.owner@example.com")
        status, data = self._post(
            "/api/care/family/%s/invite" % self.wife.id, email="house.stranger@example.com")
        self.assertEqual((status, data["errors"]), (400, {"email": "in_use"}))
        self.assertFalse(self.wife.email)

    def test_owner_takes_access_back(self):
        self._invite()
        self._join()
        user = self._login_user()
        self.authenticate("house.owner@example.com", "house.owner@example.com")
        status, data = self._post("/api/care/family/%s/revoke" % self.wife.id)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["member"]["app_access"], "none")
        self.assertFalse(user.active)
        self.assertFalse(user.partner_id.faizy_household_id)

    def test_family_login_deleting_itself_leaves_the_family(self):
        self._invite()
        self._join()
        user = self._login_user()
        self.authenticate(WIFE, "synthetic-pass-9")
        status, data = self._post("/api/care/account/delete", password="synthetic-pass-9")
        self.assertEqual(status, 200, data)
        self.assertFalse(user.active)
        self.assertTrue(self.owner.active)
        self.assertTrue(self.wife.exists() and self.mother.exists())
        self.assertEqual(self.wife.app_access, "none")
        self.assertFalse(self.env["mail.activity"].search([
            ("res_model", "=", "res.partner"), ("res_id", "=", self.owner.partner_id.id),
            ("summary", "ilike", "Delete customer data")]))

    def test_ordinary_sign_up_is_unchanged(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.app_signup_verify", "off")
        status, data = self._post(
            "/api/care/signup", name="SYNTHETIC Solo", phone="+971500000078",
            email="synthetic.solo@example.com", password="synthetic-pass-9")
        self.assertEqual(status, 200, data)
        self.assertFalse(data["joined_family"])
        user = self.env["res.users"].search([("login", "=", "synthetic.solo@example.com")])
        self.assertTrue(user.partner_id.is_faizy_customer)
        self.assertFalse(user.partner_id.faizy_household_id)

    def test_duplicate_sign_up_is_listed_for_staff(self):
        self.mother.phone = "+923001112223"
        self.stranger.partner_id.phone = "+923001112223"
        Member = self.env["faizy.family.member"]
        self.assertEqual(self.mother.matching_customer_id, self.stranger.partner_id)
        self.assertIn(self.mother, Member.search([("matching_customer_id", "!=", False)]))
        self.assertNotIn(self.wife, Member.search([("matching_customer_id", "!=", False)]))
