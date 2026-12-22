import json
from unittest.mock import patch

import requests

from odoo.tests import tagged
from odoo.tests.common import HttpCase

START = "/faizy/assistant/start"
ANSWERS = "/faizy/assistant/answers"
GET = "odoo.addons.faizy_website.controllers.web_assistant.requests.get"


class _Answer:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


@tagged("post_install", "-at_install", "faizy")
class TestWebAssistant(HttpCase):
    """Ask Faizy: free ready answers first, a limited AI conversation only on request (decisions §64, §65)."""

    def setUp(self):
        super().setUp()
        self.params = self.env["ir.config_parameter"].sudo()
        self.params.set_param("faizy.elevenlabs_api_key", "SYNTHETIC-KEY-123")
        self.params.set_param("faizy.elevenlabs_web_agent_id", "agent_synthetic_voice")
        self.params.set_param("faizy.elevenlabs_web_text_agent_id", "agent_synthetic_text")

    def _start(self, mode=None):
        body = json.dumps({"mode": mode} if mode else {})
        return self.url_open(START, data=body, headers={"Content-Type": "application/json"})

    def test_button_shows_without_any_ai_and_can_be_hidden(self):
        self.params.set_param("faizy.elevenlabs_web_agent_id", "")
        self.params.set_param("faizy.elevenlabs_web_text_agent_id", "")
        self.assertIn("fz-ask-button", self.url_open("/places").text)
        self.assertEqual(self.url_open(ANSWERS).json()["modes"], [])
        self.assertEqual(self._start("text").status_code, 503)
        self.params.set_param("faizy.ask_faizy_hidden", "1")
        self.assertNotIn("fz-ask-button", self.url_open("/places").text)

    def test_ready_answers_come_from_live_data_in_both_languages(self):
        with patch(GET) as call:
            data = self.url_open(ANSWERS).json()
        self.assertEqual(call.call_count, 0, "ready answers never call the AI provider")
        by_id = {a["id"]: a for a in data["answers"]}
        for key in ("what", "how", "services", "price", "start", "city", "proof", "shops", "abroad", "human"):
            self.assertTrue(by_id[key]["a"]["en"] and by_id[key]["a"]["ur"], key)
        service = self.env["faizy.service"].search([("active", "=", True), ("code", "=", "med")], limit=1)
        listed = [name for group in by_id["services"]["groups"] for name in group["items"]]
        self.assertIn(service.name, listed)
        self.assertLess(len(by_id["services"]["a"]["en"]), 80, "a short line, not a wall of text")
        for entry in data["answers"]:
            for text in entry["a"].values():
                self.assertLess(len(text), 330, entry["id"])
        self.assertIn("dawai", by_id["svc_med"]["keys"])
        self.assertIn("verified expert", by_id["svc_repair"]["a"]["en"])
        self.assertEqual(sorted(data["modes"]), ["text", "voice"])
        self.assertTrue(data["greeting"]["en"] and data["greeting"]["ur"])

    def test_ready_answers_promise_nothing_faizy_does_not_offer(self):
        text = self.url_open(ANSWERS).text.lower()
        for word in ("guarantee", "24/7", "same day", "pkr", "rupees", "discount", "free delivery"):
            self.assertNotIn(word, text, word)
        self.assertNotIn("SYNTHETIC-KEY", self.url_open(ANSWERS).text)
        self.assertNotIn("agent_synthetic", self.url_open(ANSWERS).text)

    def test_an_inactive_service_is_not_offered(self):
        service = self.env["faizy.service"].search([("code", "=", "flowers")], limit=1)
        service.active = False
        ids = [a["id"] for a in self.url_open(ANSWERS).json()["answers"]]
        self.assertNotIn("svc_flowers", ids)

    def test_typed_and_voice_starts_use_their_own_agent(self):
        with patch(GET, return_value=_Answer({"signed_url": "wss://synthetic.example/abc"})) as call:
            text = self._start("text")
            voice = self._start("voice")
        self.assertEqual((text.status_code, voice.status_code), (200, 200))
        self.assertEqual(text.json()["mode"], "text")
        agents = [c.kwargs["params"]["agent_id"] for c in call.call_args_list]
        self.assertEqual(agents, ["agent_synthetic_text", "agent_synthetic_voice"])
        self.assertEqual(call.call_args.kwargs["headers"], {"xi-api-key": "SYNTHETIC-KEY-123"})
        service = self.env["faizy.service"].search([("active", "=", True)], limit=1)
        self.assertIn(service.name, text.json()["variables"]["services"])
        for answer in (text, voice):
            self.assertNotIn("SYNTHETIC-KEY", answer.text)
            self.assertNotIn("agent_synthetic", answer.text)

    def test_the_key_and_agents_never_reach_the_page(self):
        text = self.url_open("/places").text
        self.assertNotIn("SYNTHETIC-KEY", text)
        self.assertNotIn("agent_synthetic", text)

    def test_voice_and_text_are_limited_separately(self):
        self.params.set_param("faizy.web_assistant_per_visitor", "1")
        with patch(GET, return_value=_Answer({"signed_url": "wss://synthetic.example/abc"})) as call:
            codes = [self._start("voice").status_code for _ in range(3)]
            self.assertEqual(codes, [200, 429, 429])
            self.assertEqual(self._start("text").status_code, 200, "typed chat has its own allowance")
        self.assertEqual(call.call_count, 2, "a refused visitor costs nothing")
        self.params.set_param("faizy.web_assistant_text_all_visitors", "0")
        with patch(GET, return_value=_Answer({"signed_url": "wss://synthetic.example/abc"})):
            self.assertEqual(self._start("text").status_code, 429)

    def test_a_provider_failure_or_odd_answer_is_reported_plainly(self):
        with patch(GET, side_effect=requests.ConnectionError("down")):
            self.assertEqual(self._start("text").status_code, 502)
        with patch(GET, return_value=_Answer({"signed_url": "https://not-a-socket.example"})):
            self.assertEqual(self._start("voice").status_code, 502)

    def test_only_json_posts_are_accepted(self):
        answer = self.url_open(START, data=json.dumps({}), headers={"Content-Type": "text/plain"})
        self.assertEqual(answer.status_code, 415)

    def test_privacy_policy_covers_the_website_assistant(self):
        page = self.url_open("/privacy").text
        self.assertIn("Ask Faizy on this website", page)
        self.assertIn("ElevenLabs", page)
        self.assertIn("transaction ID", page)
