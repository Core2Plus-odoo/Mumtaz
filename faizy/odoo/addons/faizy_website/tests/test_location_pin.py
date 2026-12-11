import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import HttpCase

KARACHI = (24.8607, 67.0011)


@tagged("post_install", "-at_install", "faizy")
class TestLocationPin(HttpCase):
    """A map pin travels from the app to the order and, if asked, to the family member."""

    def setUp(self):
        super().setUp()
        self.cust = mail_new_test_user(self.env, login="pin_cust", name="SYNTHETIC Pin", groups="base.group_portal")
        self.cust.partner_id.faizy_free_activities = 3
        self.member = self.env["faizy.family.member"].create(
            {"partner_id": self.cust.partner_id.id, "name": "SYNTHETIC Abbu",
             "relationship": "father", "city": "Karachi"}
        )
        self.service = self.env["faizy.service"].search([("active", "=", True), ("needs_delivery", "=", False)], limit=1)
        self.authenticate("pin_cust", "pin_cust")
        self.n = 0

    def _post(self, **extra):
        self.n += 1
        body = {"service_id": self.service.id, "city": "Karachi", "description": "SYNTHETIC pin %s" % self.n,
                "family_member_id": self.member.id, "client_request_id": "pin-%s" % self.n}
        body.update(extra)
        response = self.url_open(
            "/api/care/request", data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _order(self, data):
        return self.env["faizy.order"].browse(data["order"]["id"])

    def test_pin_is_stored_on_the_order_with_a_maps_link(self):
        status, data = self._post(latitude=KARACHI[0], longitude=KARACHI[1])
        self.assertEqual(status, 200, data)
        order = self._order(data)
        self.assertAlmostEqual(order.latitude, KARACHI[0], places=5)
        self.assertEqual(order.map_url, "https://www.google.com/maps?q=24.8607000,67.0011000")
        self.assertFalse(self.member.latitude)
        detail = json.loads(self.url_open("/api/care/orders/%s" % order.id).text)
        self.assertAlmostEqual(detail["latitude"], KARACHI[0], places=5)

    def test_save_location_pins_the_family_member_and_later_orders_reuse_it(self):
        self._post(latitude=KARACHI[0], longitude=KARACHI[1], save_location=True)
        self.member.invalidate_recordset()
        self.assertAlmostEqual(self.member.longitude, KARACHI[1], places=5)
        status, data = self._post()
        self.assertAlmostEqual(self._order(data).latitude, KARACHI[0], places=5)
        options = json.loads(self.url_open("/api/care/request/options").text)
        self.assertAlmostEqual(options["family"][0]["latitude"], KARACHI[0], places=5)

    def test_no_pin_stays_empty(self):
        status, data = self._post()
        order = self._order(data)
        self.assertFalse(order.map_url)
        detail = json.loads(self.url_open("/api/care/orders/%s" % order.id).text)
        self.assertIsNone(detail["latitude"])

    def test_bad_pins_are_refused(self):
        for bad in ({"latitude": 95, "longitude": 67}, {"latitude": "x", "longitude": 67},
                    {"latitude": 24.8}, {"latitude": 0, "longitude": 0}):
            status, data = self._post(**bad)
            self.assertEqual(status, 400, bad)
            self.assertIn("location", data["errors"])

    def test_cannot_pin_someone_elses_family_member(self):
        other = self.env["res.partner"].create({"name": "SYNTHETIC Other"})
        stranger = self.env["faizy.family.member"].create(
            {"partner_id": other.id, "name": "SYNTHETIC Stranger", "relationship": "mother", "city": "Lahore"}
        )
        status, data = self._post(family_member_id=stranger.id, latitude=31.5, longitude=74.3, save_location=True)
        self.assertEqual(status, 400)
        self.assertFalse(stranger.latitude)

    def test_model_refuses_impossible_coordinates(self):
        with self.assertRaises(ValidationError):
            self.member.write({"latitude": 120.0, "longitude": 10.0})
