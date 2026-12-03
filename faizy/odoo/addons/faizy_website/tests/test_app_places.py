import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase


@tagged("post_install", "-at_install", "faizy")
class TestAppPlaces(HttpCase):
    """Places to order from: what the app may list, and ordering from one."""

    def setUp(self):
        super().setUp()
        self.cust = mail_new_test_user(
            self.env, login="place_cust", name="SYNTHETIC Places", groups="base.group_portal")
        self.cust.partner_id.faizy_free_activities = 3
        self.service = self.env["faizy.service"].create({"name": "SYNTHETIC food", "code": "syn_food"})
        Place = self.env["faizy.place"]
        self.shop = Place.create({
            "name": "SYNTHETIC Soup House", "service_id": self.service.id, "area": "Test Town",
            "speciality": "Soup", "latitude": 24.93, "longitude": 67.04,
        })
        self.no_pin = Place.create({"name": "SYNTHETIC Sweets", "service_id": self.service.id})
        self.hidden = Place.create({
            "name": "SYNTHETIC Hidden", "service_id": self.service.id, "published": False})
        self.archived = Place.create({
            "name": "SYNTHETIC Closed", "service_id": self.service.id, "active": False})

    def _request(self, **extra):
        body = dict({"service_id": self.service.id, "city": "Karachi", "description": "SYNTHETIC two bowls"}, **extra)
        response = self.url_open(
            "/api/care/request", data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def test_needs_sign_in(self):
        response = self.url_open("/api/care/places", allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))

    def test_lists_only_published_places(self):
        self.authenticate("place_cust", "place_cust")
        data = json.loads(self.url_open("/api/care/places").text)
        group = next(g for g in data["groups"] if g["service"]["id"] == self.service.id)
        names = {p["name"] for p in group["places"]}
        self.assertEqual(names, {"SYNTHETIC Soup House", "SYNTHETIC Sweets"})
        shop = next(p for p in group["places"] if p["id"] == self.shop.id)
        self.assertEqual((shop["area"], shop["speciality"], shop["city"]), ("Test Town", "Soup", "Karachi"))
        self.assertAlmostEqual(shop["latitude"], 24.93)
        sweets = next(p for p in group["places"] if p["id"] == self.no_pin.id)
        self.assertIsNone(sweets["latitude"])
        self.assertNotIn("price", json.dumps(data).lower())

    def test_order_from_a_place_sets_the_pickup(self):
        self.authenticate("place_cust", "place_cust")
        status, data = self._request(place_id=self.shop.id, client_request_id="place-1")
        self.assertEqual(status, 200, data)
        order = self.env["faizy.order"].browse(data["order"]["id"])
        self.assertEqual(order.place_id, self.shop)
        self.assertEqual(order.pickup_name, "SYNTHETIC Soup House, Test Town")
        self.assertAlmostEqual(order.pickup_latitude, 24.93)
        self.assertEqual(data["order"]["place"], "SYNTHETIC Soup House, Test Town")
        self.assertEqual(order.state, "pending")
        self.assertEqual(self.shop.order_count, 1)

    def test_hidden_archived_or_bad_place_is_refused(self):
        self.authenticate("place_cust", "place_cust")
        for n, bad in enumerate((self.hidden.id, self.archived.id, 999999, "abc")):
            status, data = self._request(place_id=bad, client_request_id="place-bad-%s" % n)
            self.assertEqual(status, 400, bad)
            self.assertIn("place_id", data["errors"])
        self.assertFalse(self.env["faizy.order"].search([("partner_id", "=", self.cust.partner_id.id)]))

    def test_other_cities_are_coming_soon_not_bookable(self):
        self.authenticate("place_cust", "place_cust")
        self.env["faizy.place"].create({
            "name": "SYNTHETIC Lahore Shop", "service_id": self.service.id, "city": "Lahore"})
        data = json.loads(self.url_open("/api/care/places").text)
        self.assertEqual(data["cities_soon"], ["Lahore", "Islamabad"])
        self.assertNotIn("SYNTHETIC Lahore Shop", json.dumps(data))
        options = json.loads(self.url_open("/api/care/request/options").text)
        self.assertEqual((options["cities"], options["cities_soon"]), (["Karachi"], ["Lahore", "Islamabad"]))
        status, data = self._request(city="Lahore", client_request_id="place-lhr")
        self.assertEqual((status, data["errors"].get("city")), (400, "not_served"))
        # Once a city is served it stops being "soon".
        self.env["ir.config_parameter"].sudo().set_param("faizy.service_cities", "Karachi, Lahore")
        options = json.loads(self.url_open("/api/care/request/options").text)
        self.assertEqual(options["cities_soon"], ["Islamabad"])

    def test_seeded_directory(self):
        soup = self.env.ref("faizy_core.place_al_hussaini_soup")
        self.assertEqual(soup.service_id, self.env.ref("faizy_core.service_food_famous"))
        self.assertFalse(soup._has_pin())
        self.assertGreaterEqual(self.env["faizy.place"].search_count([("published", "=", True)]), 46)
        self.assertIn(self.env.ref("faizy_core.collection_winter"), soup.collection_ids)
        self.authenticate("place_cust", "place_cust")
        data = json.loads(self.url_open("/api/care/places").text)
        self.assertEqual([o["code"] for o in data["occasions"]], ["winter", "wedding", "birthday"])
        shopping = next(g for g in data["groups"] if g["service"]["name"] == "Brands & Shopping")
        khaadi = next(p for p in shopping["places"] if p["name"] == "Khaadi")
        self.assertEqual(khaadi["occasions"], ["winter"], "Eid is out of season and hidden")
        from datetime import timedelta
        from odoo import fields
        today = fields.Date.context_today(self.cust)
        eid = self.env.ref("faizy_core.collection_eid")
        eid.write({"published": True, "show_from": today + timedelta(days=5)})
        self.assertNotIn("eid", [o["code"] for o in json.loads(self.url_open("/api/care/places").text)["occasions"]])
        eid.write({"show_from": today - timedelta(days=1), "show_until": today})
        self.assertIn("eid", [o["code"] for o in json.loads(self.url_open("/api/care/places").text)["occasions"]])

    def test_video_call_wish_is_recorded(self):
        self.authenticate("place_cust", "place_cust")
        status, data = self._request(place_id=self.shop.id, video_call=True, client_request_id="place-video")
        self.assertEqual(status, 200, data)
        self.assertTrue(self.env["faizy.order"].browse(data["order"]["id"]).wants_video_call)
        self.assertTrue(data["order"]["video_call"])
        status, data = self._request(client_request_id="place-novideo")
        self.assertFalse(data["order"]["video_call"])

    def test_order_from_a_place_queues_a_call_for_operations(self):
        self.shop.write({"phone": "+922100000000", "contact_name": "SYNTHETIC Counter"})
        self.authenticate("place_cust", "place_cust")
        status, data = self._request(place_id=self.shop.id, urgent=True, client_request_id="place-queue")
        self.assertEqual(status, 200, data)
        Contact = self.env["faizy.vendor.contact"]
        call = Contact.search([("order_id", "=", data["order"]["id"])])
        self.assertEqual(len(call), 1)
        self.assertEqual((call.state, call.kind), ("to_contact", "availability"))
        self.assertEqual((call.phone, call.priority), ("+922100000000", "1"))
        self.assertEqual(call.service_id, self.service)
        call.action_no_answer()
        call.action_no_answer()
        self.assertEqual((call.state, call.attempts), ("no_answer", 2))
        call.action_confirmed()
        self.assertEqual((call.state, call.attempts), ("confirmed", 3))
        self.assertTrue(call.user_id and call.last_attempt)
        # A request with no place queues nothing; the place's phone never reaches the app.
        status, data = self._request(client_request_id="place-noqueue")
        self.assertFalse(Contact.search([("order_id", "=", data["order"]["id"])]))
        self.assertNotIn("+922100000000", self.url_open("/api/care/places").text)

    def test_hours_and_image_reach_the_app_only_when_set(self):
        png = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGBgAAAABQABh6FO1AAAAABJRU5ErkJggg==")
        self.shop.write({"opening_hours": "SYNTHETIC hours", "image": png})
        self.hidden.write({"image": png})
        self.authenticate("place_cust", "place_cust")
        data = json.loads(self.url_open("/api/care/places").text)
        group = next(g for g in data["groups"] if g["service"]["id"] == self.service.id)
        shop = next(p for p in group["places"] if p["id"] == self.shop.id)
        plain = next(p for p in group["places"] if p["id"] == self.no_pin.id)
        self.assertEqual(shop["opening_hours"], "SYNTHETIC hours")
        self.assertEqual((plain["opening_hours"], plain["image_url"]), (None, None))
        self.assertEqual(self.url_open(shop["image_url"]).status_code, 200)
        self.assertEqual(self.url_open("/api/care/places/%s/image" % self.hidden.id).status_code, 404)
        self.assertEqual(self.url_open("/api/care/places/%s/image" % self.no_pin.id).status_code, 404)

    def test_a_date_and_a_repeat_wish_are_recorded(self):
        from datetime import timedelta
        from odoo import fields
        self.authenticate("place_cust", "place_cust")
        day = fields.Date.context_today(self.cust) + timedelta(days=3)
        status, data = self._request(scheduled_date=str(day), repeat="weekly", client_request_id="place-when")
        self.assertEqual(status, 200, data)
        order = self.env["faizy.order"].browse(data["order"]["id"])
        self.assertEqual((order.scheduled_date.date(), order.repeat_wish), (day, "weekly"))
        self.assertEqual(data["order"]["repeat"], "weekly")
        self.assertFalse(order.is_recurring, "a wish, not an automatic repeat")
        self.assertEqual(order.state, "pending")
        status, data = self._request(repeat="hourly", client_request_id="place-when-bad")
        self.assertFalse(self.env["faizy.order"].browse(data["order"]["id"]).repeat_wish)

    def test_care_schedule_runs_only_once_operations_confirm(self):
        from datetime import timedelta
        from odoo import fields
        from odoo.exceptions import UserError
        self.authenticate("place_cust", "place_cust")
        day = fields.Date.context_today(self.cust) + timedelta(days=2)
        status, data = self._request(scheduled_date=str(day), repeat="monthly", client_request_id="sched-1")
        order = self.env["faizy.order"].browse(data["order"]["id"])
        self._request(client_request_id="sched-none")
        rows = json.loads(self.url_open("/api/care/schedules").text)["schedules"]
        self.assertEqual([(r["id"], r["repeat"], r["status"], r["next_date"]) for r in rows],
                         [(order.id, "monthly", "pending", None)])
        order.action_confirm_repeat()
        self.assertTrue(order.is_recurring)
        rows = json.loads(self.url_open("/api/care/schedules").text)["schedules"]
        self.assertEqual(rows[0]["status"], "active")
        self.assertEqual(rows[0]["next_date"], str(fields.Date.add(day, months=1)))
        plain = self.env["faizy.order"].search(
            [("partner_id", "=", self.cust.partner_id.id), ("repeat_wish", "=", False)], limit=1)
        with self.assertRaises(UserError):
            plain.action_confirm_repeat()
        other = mail_new_test_user(self.env, login="sched_other", name="SYNTHETIC Other", groups="base.group_portal")
        self.authenticate("sched_other", "sched_other")
        self.assertEqual(json.loads(self.url_open("/api/care/schedules").text)["schedules"], [], other.name)
