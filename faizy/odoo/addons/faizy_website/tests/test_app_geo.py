import json
from unittest.mock import patch

import requests

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase

GET = "odoo.addons.faizy_website.controllers.api.requests.get"


class _Reply:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        return None

    def json(self):
        return self.body


@tagged("post_install", "-at_install", "faizy")
class TestAppGeoSearch(HttpCase):
    """Typing a place finds it on the map; the phone only ever talks to Faizy (decision §57)."""

    def setUp(self):
        super().setUp()
        self.cust = mail_new_test_user(
            self.env, login="geo.cust@example.com", name="SYNTHETIC Geo", groups="base.group_portal")
        self.cust.partner_id.is_faizy_customer = True

    def _search(self, **body):
        response = self.url_open(
            "/api/care/geo/search", data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def test_results_are_named_places_with_coordinates(self):
        self.authenticate("geo.cust@example.com", "geo.cust@example.com")
        body = {"features": [
            {"geometry": {"coordinates": [67.0672, 24.8829]},
             "properties": {"name": "Tariq Road", "district": "PECHS", "city": "Karachi", "state": "Sindh"}},
            {"geometry": {"coordinates": [67.03, 24.86]}, "properties": {"street": "Burns Road", "city": "Karachi"}},
            {"geometry": {}, "properties": {"name": "Broken"}},
            {"geometry": {"coordinates": [67.0, 24.8]}, "properties": {}},
        ]}
        with patch(GET, return_value=_Reply(body)) as get:
            status, data = self._search(q=" tariq  road ", near_lat=24.86, near_lng=67.01)
        self.assertEqual(status, 200, data)
        self.assertEqual(data["places"], [
            {"name": "Tariq Road", "detail": "PECHS, Karachi, Sindh", "latitude": 24.8829, "longitude": 67.0672},
            {"name": "Burns Road", "detail": "Karachi", "latitude": 24.86, "longitude": 67.03},
        ])
        params = get.call_args.kwargs["params"]
        self.assertEqual((params["q"], params["lat"], params["lon"]), ("tariq road", 24.86, 67.01))
        self.assertIn("bbox", params)

    def test_short_text_asks_nobody(self):
        self.authenticate("geo.cust@example.com", "geo.cust@example.com")
        with patch(GET) as get:
            status, data = self._search(q="ta")
        self.assertEqual((status, data["places"]), (200, []))
        get.assert_not_called()

    def test_a_failed_lookup_is_reported_not_invented(self):
        self.authenticate("geo.cust@example.com", "geo.cust@example.com")
        with patch(GET, side_effect=requests.ConnectionError()):
            status, data = self._search(q="tariq road")
        self.assertEqual((status, data["error"]), (502, "search_unavailable"))

    def test_signed_out_callers_get_nothing(self):
        with patch(GET) as get:
            response = self.url_open(
                "/api/care/geo/search", data=json.dumps({"q": "tariq road"}),
                headers={"Content-Type": "application/json"}, allow_redirects=False)
        self.assertNotEqual(response.status_code, 200)
        get.assert_not_called()
