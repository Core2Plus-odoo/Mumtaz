import json
from unittest.mock import patch

import requests

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase

API = "odoo.addons.faizy_website.controllers.api.requests.get"
SECRET = "synthetic-key-not-real"


class _Reply:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("refused")

    def json(self):
        return self._payload


@tagged("post_install", "-at_install", "faizy")
class TestAppAssistantToken(HttpCase):
    """POST /api/care/assistant/token: the key stays on the server."""

    def setUp(self):
        super().setUp()
        mail_new_test_user(self.env, login="assist_cust", name="SYNTHETIC Assist", groups="base.group_portal")

    def _configure(self):
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("faizy.elevenlabs_api_key", SECRET)
        params.set_param("faizy.elevenlabs_agent_id", "agent_synthetic")

    def _post(self):
        response = self.url_open("/api/care/assistant/token", data="{}", headers={"Content-Type": "application/json"})
        return response

    def test_needs_a_signed_in_customer(self):
        self._configure()
        with patch(API) as call:
            response = self._post()
        self.assertFalse(call.called)
        self.assertNotIn("token", response.text[:200].lower().replace("csrf_token", ""))

    def test_off_until_both_parameters_are_set(self):
        self.authenticate("assist_cust", "assist_cust")
        with patch(API) as call:
            response = self._post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(json.loads(response.text)["error"], "assistant_off")
        self.assertFalse(call.called)

    def test_returns_a_token_and_never_the_key(self):
        self._configure()
        self.authenticate("assist_cust", "assist_cust")
        with patch(API, return_value=_Reply({"token": "tok_synthetic"})) as call:
            response = self._post()
        self.assertEqual(response.status_code, 200, response.text)
        data = json.loads(response.text)
        self.assertEqual(data["token"], "tok_synthetic")
        self.assertEqual(data["customer"]["first_name"], "SYNTHETIC")
        self.assertNotIn(SECRET, response.text)
        self.assertEqual(call.call_args.kwargs["params"], {"agent_id": "agent_synthetic"})
        self.assertEqual(call.call_args.kwargs["headers"], {"xi-api-key": SECRET})
        self.assertTrue(call.call_args.kwargs["timeout"])

    def test_provider_failure_is_a_clean_502(self):
        self._configure()
        self.authenticate("assist_cust", "assist_cust")
        for reply in (_Reply({}, status=401), _Reply({"other": 1})):
            with patch(API, return_value=reply):
                response = self._post()
            self.assertEqual(response.status_code, 502)
            self.assertNotIn(SECRET, response.text)
        with patch(API, side_effect=requests.ConnectionError("down")):
            self.assertEqual(self._post().status_code, 502)

    def test_eleventh_conversation_in_an_hour_is_refused(self):
        self._configure()
        self.authenticate("assist_cust", "assist_cust")
        with patch(API, return_value=_Reply({"token": "tok_synthetic"})) as call:
            for n in range(10):
                self.assertEqual(self._post().status_code, 200, n)
            self.assertEqual(self._post().status_code, 429)
        self.assertEqual(call.call_count, 10)
