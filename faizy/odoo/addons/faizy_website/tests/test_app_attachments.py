import base64
import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
# The first bytes of an MPEG-4 audio file, as a phone records a voice note.
M4A = b"\x00\x00\x00\x1cftypM4A \x00\x00\x00\x00M4A mp42isom\x00\x00\x00\x00" + b"\x00" * 64
APP = {"X-Faizy-App": "1"}


@tagged("post_install", "-at_install", "faizy")
class TestAppAttachments(HttpCase):
    """A customer adds photos, a voice note and a file to their own request."""

    def setUp(self):
        super().setUp()
        self.cust = mail_new_test_user(self.env, login="att_cust", name="SYNTHETIC Attach", groups="base.group_portal")
        self.other = mail_new_test_user(self.env, login="att_other", name="SYNTHETIC Other", groups="base.group_portal")
        service = self.env["faizy.service"].search([], limit=1)
        self.order = self.env["faizy.order"].create({
            "title": "SYNTHETIC attach order", "partner_id": self.cust.partner_id.id,
            "service_id": service.id, "city": "Karachi"})
        self.url = "/api/care/orders/%s/attachments" % self.order.id
        self.authenticate("att_cust", "att_cust")

    def _send(self, kind, data, name="x.bin", headers=APP, url=None):
        response = self.url_open(
            url or self.url, data={"kind": kind}, files={"file": (name, data, "application/octet-stream")},
            headers=headers)
        return response.status_code, json.loads(response.text)

    def _detail(self):
        return json.loads(self.url_open("/api/care/orders/%s" % self.order.id).text)

    def test_photo_voice_and_file_are_saved_and_listed(self):
        self.assertEqual(self._detail()["attachments"], [])
        self.assertTrue(self._detail()["can_attach"])
        for kind, data, name in (("photo", PNG, "a.png"), ("voice", M4A, "note.m4a"), ("file", PDF, "bill.pdf")):
            status, body = self._send(kind, data, name)
            self.assertEqual(status, 200, body)
            self.assertEqual(body["attachment"]["kind"], kind)
        rows = self._detail()["attachments"]
        self.assertEqual([r["kind"] for r in rows], ["photo", "voice", "file"])
        self.assertEqual(self.order.request_attachment_count, 3)
        # The customer gets their own file back, byte for byte.
        got = self.url_open(rows[0]["url"])
        self.assertEqual((got.status_code, got.content), (200, PNG))
        self.assertEqual(got.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("attachment", self.url_open(rows[2]["url"]).headers.get("Content-Disposition", ""))

    def test_the_file_itself_decides_its_type(self):
        # A web page named like a photo is refused: the bytes are read, not the name.
        status, body = self._send("photo", b"<html><script>alert(1)</script></html>", "photo.png")
        self.assertEqual((status, body["error"]), (400, "attachment_type"))
        status, body = self._send("file", PNG, "bill.pdf")
        self.assertEqual((status, body["error"]), (400, "attachment_type"))
        status, body = self._send("video", PNG)
        self.assertEqual((status, body["errors"]), (400, {"kind": "invalid"}))
        self.assertEqual(self.order.request_attachment_count, 0)

    def test_limits(self):
        for _i in range(5):
            self.assertEqual(self._send("photo", PNG, "a.png")[0], 200)
        status, body = self._send("photo", PNG, "a.png")
        self.assertEqual((status, body["error"]), (400, "attachments_full"))
        self.assertEqual(self._send("voice", M4A, "n.m4a")[0], 200)
        self.assertEqual(self._send("voice", M4A, "n.m4a")[1]["error"], "attachments_full")
        status, body = self._send("voice", M4A + b"\x00" * (3 * 1024 * 1024), "n.m4a")
        self.assertEqual((status, body["error"]), (400, "attachment_too_big"))

    def test_another_website_cannot_upload_on_the_customers_cookie(self):
        status, body = self._send("photo", PNG, "a.png", headers={})
        self.assertEqual((status, body["error"]), (400, "bad_request"))
        self.assertEqual(self.order.request_attachment_count, 0)

    def test_somebody_else_can_neither_add_see_nor_remove(self):
        _status, body = self._send("photo", PNG, "a.png")
        mine = body["attachment"]
        self.authenticate("att_other", "att_other")
        self.assertEqual(self._send("photo", PNG, "a.png")[0], 404)
        self.assertEqual(self.url_open(mine["url"]).status_code, 404)
        gone = self.url_open(mine["url"] + "/delete", data="{}", headers={"Content-Type": "application/json"})
        self.assertEqual(gone.status_code, 404)
        self.assertEqual(self.order.request_attachment_count, 1)

    def test_remove_only_while_waiting_and_nothing_added_once_closed(self):
        first = self._send("photo", PNG, "a.png")[1]["attachment"]
        second = self._send("photo", PNG, "b.png")[1]["attachment"]
        gone = self.url_open(first["url"] + "/delete", data="{}", headers={"Content-Type": "application/json"})
        self.assertEqual(gone.status_code, 200)
        self.order.sudo().write({"state": "assigned"})
        kept = self.url_open(second["url"] + "/delete", data="{}", headers={"Content-Type": "application/json"})
        self.assertEqual((kept.status_code, json.loads(kept.text)["error"]), (400, "request_closed"))
        self.assertEqual(self._send("photo", PNG, "c.png")[0], 200, "more can be added while the job is open")
        self.order.sudo().write({"state": "cancelled"})
        self.assertFalse(self._detail()["can_attach"])
        self.assertEqual(self._send("photo", PNG, "d.png")[1]["error"], "request_closed")

    def _cancel(self, **body):
        response = self.url_open(
            "/api/care/orders/%s/cancel" % self.order.id, data=json.dumps(body),
            headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def test_customer_cancels_only_before_a_helper_has_the_job(self):
        self.assertTrue(self._detail()["can_cancel"])
        status, body = self._cancel(reason="SYNTHETIC changed my mind")
        self.assertEqual(status, 200, body)
        self.assertEqual((body["order"]["state"], body["credit_to_return"]), ("cancelled", False))
        self.assertIn("changed my mind", self.order.cancellation_reason)
        self.assertFalse(self._detail()["can_cancel"])
        self.assertEqual(self._cancel()[1]["error"], "cannot_cancel", "a second cancel is refused")

    def test_cancel_is_refused_once_assigned_and_for_somebody_else(self):
        self.authenticate("att_other", "att_other")
        self.assertEqual(self._cancel()[0], 404)
        self.assertEqual(self.order.state, "pending")
        self.authenticate("att_cust", "att_cust")
        self.order.sudo().write({"state": "assigned"})
        self.assertFalse(self._detail()["can_cancel"])
        status, body = self._cancel()
        self.assertEqual((status, body["error"]), (400, "cannot_cancel"))
        self.assertEqual(self.order.state, "assigned")

    def test_a_used_credit_is_handed_to_the_team_not_moved_by_code(self):
        partner = self.cust.partner_id
        self.order.sudo().write({"consumed_activity": True})
        before = partner.faizy_free_activities
        status, body = self._cancel()
        self.assertEqual((status, body["credit_to_return"]), (200, True))
        self.assertEqual(partner.faizy_free_activities, before)
        todo = self.env["mail.activity"].search([("res_model", "=", "faizy.order"), ("res_id", "=", self.order.id)])
        self.assertTrue(any("Care Credit" in (a.summary or "") for a in todo))
