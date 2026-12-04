import json
from unittest.mock import patch

import requests

from odoo.tests import tagged
from odoo.tests.common import HttpCase

START = "/faizy/assistant/start"
POST = "odoo.addons.faizy_website.controllers.web_assistant.requests.get"


class _Answer:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


@tagged("post_install", "-at_install", "faizy")
class TestWebAssistant(HttpCase):
    """The website assistant: off unless set up, limited, and never leaks the key (decision §64)."""

    def setUp(self):
        super().setUp()
        self.params = self.env["ir.config_parameter"].sudo()
        self.params.set_param("faizy.elevenlabs_api_key", "SYNTHETIC-KEY-123")
        self.params.set_param("faizy.elevenlabs_web_agent_id", "agent_synthetic")

    def _start(self):
        return self.url_open(START, data="{}", headers={"Content-Type": "application/json"})

    def test_button_is_absent_until_an_assistant_is_configured(self):
        self.assertIn("fz-ask-button", self.url_open("/places").text)
        self.params.set_param("faizy.elevenlabs_web_agent_id", "")
        self.assertNotIn("fz-ask-button", self.url_open("/places").text)
        self.assertEqual(self._start().status_code, 503)

    def test_a_start_returns_one_signed_address_and_the_live_services(self):
        with patch(POST, return_value=_Answer({"signed_url": "wss://synthetic.example/abc"})) as call:
            answer = self._start()
        self.assertEqual(answer.status_code, 200)
        data = answer.json()
        self.assertEqual(data["signed_url"], "wss://synthetic.example/abc")
        service = self.env["faizy.service"].search([("active", "=", True)], limit=1)
        self.assertIn(service.name, data["variables"]["services"])
        self.assertEqual(call.call_args.kwargs["headers"], {"xi-api-key": "SYNTHETIC-KEY-123"})
        self.assertEqual(call.call_args.kwargs["params"], {"agent_id": "agent_synthetic"})
        self.assertNotIn("SYNTHETIC-KEY", answer.text)
        self.assertNotIn("agent_synthetic", answer.text)

    def test_the_key_and_agent_never_reach_the_page(self):
        text = self.url_open("/places").text
        self.assertNotIn("SYNTHETIC-KEY", text)
        self.assertNotIn("agent_synthetic", text)

    def test_each_visitor_and_all_visitors_together_are_limited(self):
        self.params.set_param("faizy.web_assistant_per_visitor", "2")
        with patch(POST, return_value=_Answer({"signed_url": "wss://synthetic.example/abc"})) as call:
            codes = [self._start().status_code for _ in range(4)]
        self.assertEqual(codes, [200, 200, 429, 429])
        self.assertEqual(call.call_count, 2, "a refused visitor costs nothing")
        self.params.set_param("faizy.web_assistant_per_visitor", "50")
        self.params.set_param("faizy.web_assistant_all_visitors", "0")
        with patch(POST, return_value=_Answer({"signed_url": "wss://synthetic.example/abc"})):
            self.assertEqual(self._start().status_code, 429)

    def test_a_provider_failure_or_odd_answer_is_reported_plainly(self):
        with patch(POST, side_effect=requests.ConnectionError("down")):
            self.assertEqual(self._start().status_code, 502)
        with patch(POST, return_value=_Answer({"signed_url": "https://not-a-socket.example"})):
            self.assertEqual(self._start().status_code, 502)

    def test_only_json_posts_are_accepted(self):
        answer = self.url_open(START, data=json.dumps({}), headers={"Content-Type": "text/plain"})
        self.assertEqual(answer.status_code, 415)
