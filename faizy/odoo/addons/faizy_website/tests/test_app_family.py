import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase

from ..controllers.api import normalize_phone


@tagged("post_install", "-at_install", "faizy")
class TestAppFamily(HttpCase):
    """Customers add family members from the app: own account only, Karachi only."""

    def setUp(self):
        super().setUp()
        self.cust = mail_new_test_user(self.env, login="fam_cust", name="SYNTHETIC Family", groups="base.group_portal")
        self.other = mail_new_test_user(self.env, login="fam_other", name="SYNTHETIC Other", groups="base.group_portal")
        self.env["ir.config_parameter"].sudo().set_param("faizy.service_cities", False)
        self.authenticate("fam_cust", "fam_cust")

    def _post(self, url="/api/care/family", **body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def test_adds_a_member_to_the_callers_own_account(self):
        status, data = self._post(name="SYNTHETIC Ammi", relationship="mother", city="karachi",
                                  phone="0300 1234567", partner_id=self.other.partner_id.id,
                                  latitude=24.86, longitude=67.0)
        self.assertEqual(status, 200, data)
        member = self.env["faizy.family.member"].browse(data["member"]["id"])
        self.assertEqual(member.partner_id, self.cust.partner_id, "partner_id in the body is ignored")
        self.assertEqual(member.city, "Karachi")
        self.assertEqual(member.phone, "+923001234567")
        self.assertAlmostEqual(member.latitude, 24.86)
        self.assertTrue(data["member"]["fmb_id"])

    def test_only_karachi(self):
        status, data = self._post(name="SYNTHETIC Abbu", relationship="father", city="Lahore")
        self.assertEqual(status, 400)
        self.assertEqual(data["errors"]["city"], "not_served")
        self.assertFalse(self.env["faizy.family.member"].search([("partner_id", "=", self.cust.partner_id.id)]))

    def test_cities_come_from_the_setting(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.service_cities", "Karachi, Lahore")
        status, data = self._post(name="SYNTHETIC Abbu", relationship="father", city="lahore")
        self.assertEqual(status, 200, data)
        response = self.url_open("/api/care/request/options")
        self.assertEqual(json.loads(response.text)["cities"], ["Karachi", "Lahore"])

    def test_refuses_bad_input(self):
        status, data = self._post(name=" ", relationship="boss", city="", phone="12", latitude=0, longitude=0)
        self.assertEqual(status, 400)
        self.assertEqual(set(data["errors"]), {"name", "relationship", "city", "phone", "location"})

    def test_capped_per_account(self):
        Member = self.env["faizy.family.member"]
        for i in range(20):
            Member.create({"partner_id": self.cust.partner_id.id, "name": "SYNTHETIC %s" % i,
                           "relationship": "other", "city": "Karachi"})
        status, data = self._post(name="SYNTHETIC 21", relationship="other", city="Karachi")
        self.assertEqual((status, data.get("error")), (400, "family_full"))

    def test_needs_a_login(self):
        self.logout()
        response = self.url_open("/api/care/family", data="{}", headers={"Content-Type": "application/json"},
                                 allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))

    def test_request_city_must_be_served(self):
        self.cust.partner_id.faizy_free_activities = 3
        member = self.env["faizy.family.member"].create(
            {"partner_id": self.cust.partner_id.id, "name": "SYNTHETIC Nani",
             "relationship": "grandparent", "city": "Karachi"})
        service = self.env["faizy.service"].search([("active", "=", True)], limit=1)
        status, data = self._post("/api/care/request", service_id=service.id, city="Islamabad", description="SYNTHETIC",
                                  family_member_id=member.id, client_request_id="fam-1")
        self.assertEqual((status, data["errors"].get("city")), (400, "not_served"))


class TestPhoneFormat(HttpCase):
    def test_normalize(self):
        self.assertEqual(normalize_phone("+971 50 123 4567"), "+971501234567")
        self.assertEqual(normalize_phone("00971501234567"), "+971501234567")
        self.assertIsNone(normalize_phone("0501234567"), "a local number without country code is refused")
        self.assertEqual(normalize_phone("0345-2855048", default_dial="92"), "+923452855048")
        self.assertIsNone(normalize_phone("+12"))


@tagged("post_install", "-at_install", "faizy")
class TestAppFamilyCare(HttpCase):
    def setUp(self):
        super().setUp()
        mail_new_test_user(self.env, login="care_cust", name="SYNTHETIC Care", groups="base.group_portal")
        self.authenticate("care_cust", "care_cust")

    def _post(self, **body):
        body = dict({"name": "SYNTHETIC Nana", "relationship": "grandparent", "city": "Karachi"}, **body)
        response = self.url_open(
            "/api/care/family", data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def test_care_needs_need_consent(self):
        status, data = self._post(care_needs=["mobility"])
        self.assertEqual((status, data["errors"].get("care_consent")), (400, "required"))

    def test_care_needs_stored_privately_and_not_echoed(self):
        status, data = self._post(
            care_needs=["lives_alone", "medicines"], care_notes="SYNTHETIC BP tablets", care_consent=True)
        self.assertEqual(status, 200, data)
        self.assertNotIn("SYNTHETIC BP", json.dumps(data))
        member = self.env["faizy.family.member"].browse(data["member"]["id"])
        self.assertIn("Lives alone; Takes regular medicines; SYNTHETIC BP tablets", member.sudo().medical_notes)
        home = self.url_open("/api/care/home").text
        self.assertNotIn("SYNTHETIC BP", home)

    def test_unknown_need_refused(self):
        status, data = self._post(care_needs=["anything"], care_consent=True)
        self.assertEqual((status, data["errors"].get("care_needs")), (400, "invalid"))


@tagged("post_install", "-at_install", "faizy")
class TestAppProfile(HttpCase):
    def setUp(self):
        super().setUp()
        self.user = mail_new_test_user(
            self.env, login="prof_cust", name="SYNTHETIC Profile", groups="base.group_portal")
        self.authenticate("prof_cust", "prof_cust")

    def test_profile_hides_prices_until_approved(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.show_plan_prices", False)
        data = json.loads(self.url_open("/api/care/profile").text)
        self.assertEqual(data["email"], "prof_cust")
        self.assertFalse(data["prices_public"])
        self.assertTrue(all(p["prices"] is None for p in data["plans"]))

    def test_update_name_and_phone_only(self):
        body = {"name": "SYNTHETIC New", "phone": "+44 7700 900123", "email": "x@example.com"}
        response = self.url_open(
            "/api/care/profile", data=json.dumps(body), headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.user.partner_id.name, "SYNTHETIC New")
        self.assertEqual(self.user.partner_id.phone, "+447700900123")
        self.assertEqual(self.user.login, "prof_cust", "email/login is not changed from the app")


@tagged("post_install", "-at_install", "faizy")
class TestAppWallet(HttpCase):
    def test_own_wallet_only(self):
        me = mail_new_test_user(self.env, login="wal_cust", name="SYNTHETIC Wallet", groups="base.group_portal")
        other = mail_new_test_user(self.env, login="wal_other", name="SYNTHETIC Other W", groups="base.group_portal")
        Txn = self.env["faizy.wallet.transaction"].sudo()
        Txn.create({"partner_id": me.partner_id.id, "txn_type": "topup", "amount": 100})
        Txn.create({"partner_id": me.partner_id.id, "txn_type": "debit", "amount": -30})
        Txn.create({"partner_id": other.partner_id.id, "txn_type": "topup", "amount": 999})
        self.authenticate("wal_cust", "wal_cust")
        wallet = json.loads(self.url_open("/api/care/profile").text)["wallet"]
        self.assertEqual(wallet["balance"], 70)
        self.assertEqual(len(wallet["lines"]), 2)
        self.assertNotIn(999, [line["amount"] for line in wallet["lines"]])


@tagged("post_install", "-at_install", "faizy")
class TestAppAccountDelete(HttpCase):
    def setUp(self):
        super().setUp()
        self.user = mail_new_test_user(
            self.env, login="del_cust", name="SYNTHETIC Delete", groups="base.group_portal")
        self.authenticate("del_cust", "del_cust")

    def _post(self, password):
        response = self.url_open(
            "/api/care/account/delete", data=json.dumps({"password": password}),
            headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def test_wrong_password_keeps_the_account(self):
        status, data = self._post("not-it")
        self.assertEqual((status, data["errors"]["password"]), (400, "wrong"))
        self.assertTrue(self.user.active)

    def test_delete_archives_login_and_leaves_a_task(self):
        status, data = self._post("del_cust")
        self.assertEqual((status, data), (200, {"ok": True}))
        self.assertFalse(self.user.active)
        self.assertTrue(self.user.partner_id.activity_ids)
        after = self.url_open("/api/care/home", allow_redirects=False)
        self.assertIn(after.status_code, (302, 303), "the session no longer works")

    def test_public_page(self):
        self.logout()
        page = self.url_open("/delete-account")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Delete my account", page.text)
        self.assertIn("The FAIZY app", self.url_open("/privacy").text)


@tagged("post_install", "-at_install", "faizy")
class TestAppSecurity(HttpCase):
    def setUp(self):
        super().setUp()
        self.user = mail_new_test_user(
            self.env, login="sec_cust", name="SYNTHETIC Security", groups="base.group_portal")
        self.authenticate("sec_cust", "sec_cust")

    def test_cross_site_form_post_is_refused(self):
        # A text/plain form from another website carrying a JSON body.
        body = json.dumps({"name": "SYNTHETIC CSRF", "relationship": "other", "city": "Karachi"})
        for url in ("/api/care/family", "/api/care/profile", "/api/care/request", "/api/care/account/delete"):
            response = self.url_open(url, data=body, headers={"Content-Type": "text/plain"})
            self.assertEqual(response.status_code, 415, url)
        self.assertFalse(self.env["faizy.family.member"].search([("name", "=", "SYNTHETIC CSRF")]))
        self.assertTrue(self.user.active)

    def test_customer_cannot_read_vendor_commission(self):
        from odoo.exceptions import AccessError
        order = self.env["faizy.order"].create({
            "partner_id": self.user.partner_id.id,
            "service_id": self.env["faizy.service"].search([], limit=1).id,
            "city": "Karachi", "description": "SYNTHETIC", "title": "SYNTHETIC order",
        })
        as_customer = order.with_user(self.user)
        as_customer.read(["name"])
        with self.assertRaises(AccessError):
            as_customer.read(["vendor_commission"])
