import logging

import requests

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class FaizyWebAssistant(http.Controller):
    """The Faizy assistant for website visitors (decision §64).

    The page never holds a key or an agent id. A visitor presses "Ask Faizy",
    this route checks the daily limits and, if there is room, asks ElevenLabs
    for a short-lived signed address for one conversation. The agent itself
    refuses conversations without one, and has its own daily limit as a second
    lock.
    """

    KEY_PARAM = "faizy.elevenlabs_api_key"
    AGENT_PARAM = "faizy.elevenlabs_web_agent_id"
    PER_VISITOR_PARAM = "faizy.web_assistant_per_visitor"
    ALL_VISITORS_PARAM = "faizy.web_assistant_all_visitors"
    PER_VISITOR = 3      # conversations per visitor address per day
    ALL_VISITORS = 20    # conversations from all visitors per day
    SIGNED_URL = "https://api.elevenlabs.io/v1/convai/conversation/get-signed-url"

    @staticmethod
    def _limit(params, name, default):
        try:
            return max(0, int(params.get_param(name) or default))
        except ValueError:
            return default

    @staticmethod
    def _services(env):
        """The live service list, as the assistant is told it."""
        services = env["faizy.service"].sudo().search([("active", "=", True)], order="sequence, id")
        return ", ".join(services.mapped("name"))[:1500]

    @http.route("/faizy/assistant/start", type="http", auth="public", website=True, methods=["POST"], csrf=False)
    def faizy_assistant_start(self, **kw):
        if request.httprequest.mimetype != "application/json":
            return request.make_json_response({"ok": False, "error": "json_only"}, status=415)
        params = request.env["ir.config_parameter"].sudo()
        api_key = params.get_param(self.KEY_PARAM)
        agent_id = params.get_param(self.AGENT_PARAM)
        if not api_key or not agent_id:
            return request.make_json_response({"ok": False, "error": "assistant_off"}, status=503)

        throttle = request.env["faizy.api.throttle"].sudo()
        address = request.httprequest.remote_addr or "unknown"
        within_own = throttle.allow(
            "web_assistant", address, self._limit(params, self.PER_VISITOR_PARAM, self.PER_VISITOR), 24 * 60)
        within_all = throttle.allow(
            "web_assistant_all", "all", self._limit(params, self.ALL_VISITORS_PARAM, self.ALL_VISITORS), 24 * 60)
        if not (within_own and within_all):
            return request.make_json_response({"ok": False, "error": "assistant_limit"}, status=429)

        try:
            response = requests.get(
                self.SIGNED_URL, params={"agent_id": agent_id}, headers={"xi-api-key": api_key}, timeout=10)
            response.raise_for_status()
            signed_url = response.json().get("signed_url")
        except (requests.RequestException, ValueError) as error:
            # The key is in the request headers, never in the message.
            _logger.warning("Faizy website assistant: start failed (%s)", type(error).__name__)
            signed_url = None
        if not signed_url or not str(signed_url).startswith("wss://"):
            return request.make_json_response({"ok": False, "error": "assistant_unavailable"}, status=502)
        return request.make_json_response({
            "ok": True, "signed_url": signed_url, "variables": {"services": self._services(request.env)},
        })
