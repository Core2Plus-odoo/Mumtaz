import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase


@tagged("post_install", "-at_install", "faizy")
class TestAppContact(HttpCase):
    """One number, one family; several numbers per customer; service wishes (decision §53)."""

    def setUp(self):
        super().setUp()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("faizy.app_signup", "on")
        params.set_param("faizy.app_signup_verify", "off")
        params.set_param("faizy.service_cities", False)
        self.cust = mail_new_test_user(
            self.env, login="contact.cust@example.com", name="SYNTHETIC Contact", groups="base.group_portal")
        self.cust.partner_id.write({"is_faizy_customer": True, "phone": "+971500000101"})
        self.other = mail_new_test_user(
            self.env, login="contact.other@example.com", name="SYNTHETIC Other", groups="base.group_portal")
        self.other.partner_id.write({"is_faizy_customer": True, "phone": "+971500000202"})
        self.env["faizy.family.member"].create({
            "partner_id": self.other.partner_id.id, "name": "SYNTHETIC Abbu",
            "relationship": "father", "city": "Karachi", "phone": "+923000000303"})
        self.authenticate("contact.cust@example.com", "contact.cust@example.com")

    def _post(self, url, **body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _profile(self):
        return json.loads(self.url_open("/api/care/profile").text)

    def test_a_customer_can_hold_several_numbers(self):
        status, data = self._post("/api/care/profile/phones", phone="+44 7700 900111", label="UK SIM")
        self.assertEqual(status, 200, data)
        self.assertEqual(data["phone"]["phone"], "+447700900111")
        self.assertEqual(self._profile()["phones"], [data["phone"]])
        status, data = self._post("/api/care/profile/phones", phone="+447700900111")
        self.assertEqual((status, data["errors"]), (400, {"phone": "already_saved"}))
        status, data = self._post("/api/care/profile/phones", phone="0501234567")
        self.assertEqual(data["errors"], {"phone": "needs_country_code"})
        row = self.cust.partner_id.faizy_phone_ids
        status, data = self._post("/api/care/profile/phones/%d/delete" % row.id)
        self.assertEqual(status, 200, data)
        self.assertEqual(self._profile()["phones"], [])

    def test_another_familys_number_is_refused_everywhere(self):
        for taken in ("+971500000202", "+923000000303"):
            status, data = self._post("/api/care/profile/phones", phone=taken)
            self.assertEqual((status, data.get("errors")), (400, {"phone": "taken"}), taken)
            status, data = self._post("/api/care/profile", phone=taken)
            self.assertEqual((status, data.get("errors")), (400, {"phone": "taken"}), taken)
            status, data = self._post(
                "/api/care/family", name="SYNTHETIC Ammi", relationship="mother", city="Karachi", phone=taken)
            self.assertEqual((status, data.get("errors")), (400, {"phone": "taken"}), taken)
        self.assertEqual(self.cust.partner_id.phone, "+971500000101")

    def test_own_numbers_can_be_reused_inside_the_family(self):
        status, data = self._post("/api/care/profile/phones", phone="+923000000404")
        self.assertEqual(status, 200, data)
        status, data = self._post(
            "/api/care/family", name="SYNTHETIC Ammi", relationship="mother", city="Karachi", phone="+923000000404")
        self.assertEqual(status, 200, data)
        status, data = self._post("/api/care/profile", phone="+971500000101")
        self.assertEqual(status, 200, data)

    def test_someone_elses_phone_row_cannot_be_deleted(self):
        row = self.env["faizy.customer.phone"].create(
            {"partner_id": self.other.partner_id.id, "phone": "+971500000505"})
        status, _data = self._post("/api/care/profile/phones/%d/delete" % row.id)
        self.assertEqual(status, 404)
        self.assertTrue(row.exists())

    def test_sign_up_with_a_number_held_by_a_family_is_refused(self):
        self.env["faizy.customer.phone"].create(
            {"partner_id": self.other.partner_id.id, "phone": "+971500000606"})
        self.logout()
        for taken in ("+971500000606", "+923000000303"):
            status, data = self._post(
                "/api/care/signup", name="SYNTHETIC New", phone=taken,
                email="synthetic.new@example.com", password="synthetic-pass-9")
            self.assertEqual((status, data.get("error")), (409, "already_registered"), taken)
        status, data = self._post(
            "/api/care/signup", name="SYNTHETIC New", phone="+971500000707",
            email="synthetic.new@example.com", password="synthetic-pass-9")
        self.assertEqual(status, 200, data)

    def test_a_wish_is_noted_for_the_team_and_books_nothing(self):
        orders = self.env["faizy.order"].search_count([])
        status, data = self._post("/api/care/wish", wish="  Car   wash at home ", city="Karachi", source="assistant")
        self.assertEqual((status, data), (200, {"ok": True}))
        wish = self.env["faizy.service.wish"].search([("partner_id", "=", self.cust.partner_id.id)])
        self.assertEqual(
            (wish.name, wish.city, wish.source, wish.state), ("Car wash at home", "Karachi", "assistant", "new"))
        self.assertEqual(self.env["faizy.order"].search_count([]), orders)
        status, data = self._post("/api/care/wish", wish=" ")
        self.assertEqual(status, 400)

    def test_wishes_are_limited_per_day(self):
        for number in range(5):
            status, data = self._post("/api/care/wish", wish="SYNTHETIC wish %d" % number)
            self.assertEqual(status, 200, data)
        status, data = self._post("/api/care/wish", wish="SYNTHETIC one more")
        self.assertEqual((status, data["error"]), (429, "too_many_attempts"))

    def test_the_app_stays_signed_in_for_ninety_days(self):
        value = self.env["ir.config_parameter"].sudo().get_param("sessions.max_inactivity_seconds")
        self.assertEqual(int(value), 90 * 24 * 60 * 60)

    def test_the_tour_plays_once_per_person(self):
        home = json.loads(self.url_open("/api/care/home").text)
        self.assertFalse(home["tour_seen"])
        status, data = self._post("/api/care/tour/seen")
        self.assertEqual((status, data), (200, {"ok": True}))
        self.assertTrue(json.loads(self.url_open("/api/care/home").text)["tour_seen"])
        self.assertFalse(self.other.partner_id.faizy_tour_seen)
