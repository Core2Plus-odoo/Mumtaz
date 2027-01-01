import base64
import json
from datetime import timedelta

from odoo import fields, http
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import HttpCase
from unittest.mock import patch

from odoo.addons.mail.tools.web_push import DeviceUnreachableError

# A 1x1 PNG.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")

SECRET_NAME = "SYNTHETIC Customer Zarmeena"
SECRET_PHONE = "+923001234567"
SECRET_MEMBER = "SYNTHETIC Ammi Khursheed"
SECRET_STREET = "SYNTHETIC House 99 Street 7"


@tagged("post_install", "-at_install", "faizy")
class TestVendorPortal(HttpCase):
    """The vendor portal shows a vendor their own jobs and nothing of the customer (decision §77)."""

    def setUp(self):
        super().setUp()
        self.Job = self.env["faizy.vendor.job"]
        self.ops = mail_new_test_user(
            self.env, login="vp.ops@example.com", name="SYNTHETIC Ops",
            groups="base.group_user,base.group_partner_manager,faizy_core.group_faizy_ops")
        self.customer = self.env["res.partner"].create({
            "name": SECRET_NAME, "phone": SECRET_PHONE, "is_faizy_customer": True, "faizy_free_activities": 5})
        self.member = self.env["faizy.family.member"].create({
            "name": SECRET_MEMBER, "partner_id": self.customer.id, "city": "Karachi"})
        service = self.env["faizy.service"].create({"name": "SYNTHETIC vendor service", "code": "syn_vp"})
        self.order = self.env["faizy.order"].create({
            "partner_id": self.customer.id, "family_member_id": self.member.id, "service_id": service.id,
            "title": "SYNTHETIC groceries", "description": "SYNTHETIC private order note",
            "city": "Karachi", "street": SECRET_STREET,
        })
        self.shop_a, self.user_a = self._vendor("a")
        self.shop_b, self.user_b = self._vendor("b")
        self.job = self._job(self.shop_a)

    def _vendor(self, tag):
        shop = self.env["res.partner"].create({
            "name": "SYNTHETIC Shop %s" % tag, "is_company": True, "is_faizy_vendor": True,
            "faizy_vendor_custom_commission": True, "faizy_vendor_commission_rate": 0.10})
        person = self.env["res.partner"].create({
            "name": "SYNTHETIC Person %s" % tag, "parent_id": shop.id, "email": "vp.%s@example.com" % tag})
        shop.with_user(self.ops).action_faizy_vendor_approve()
        person.with_user(self.ops).action_faizy_vendor_portal_grant()
        user = self.env["res.users"].search([("partner_id", "=", person.id)])
        user.password = "vp.%s@example.com" % tag
        return shop, user

    def _job(self, shop, send=True, **extra):
        values = {"order_id": self.order.id, "vendor_id": shop.id, "brief": "SYNTHETIC 10kg atta, 2 litre milk",
                  "area": "Gulshan", "address": SECRET_STREET,
                  "needed_date": fields.Date.today() + timedelta(days=1), "needed_window": "early"}
        values.update(extra)
        job = self.Job.with_user(self.ops).create(values)
        if send:
            job.action_send()
        return job.sudo()

    def _login(self, user):
        self.authenticate(user.login, user.login)

    def _post(self, url, files=None, **data):
        data["csrf_token"] = http.Request.csrf_token(self)
        return self.url_open(url, data=data, files=files)

    # ── who gets in ──────────────────────────────────────────────────────

    def test_login_needs_an_approved_vendor(self):
        prospect = self.env["res.partner"].create({
            "name": "SYNTHETIC Prospect", "is_faizy_vendor": True, "email": "vp.prospect@example.com"})
        with self.assertRaises(UserError):
            prospect.with_user(self.ops).action_faizy_vendor_portal_grant()

    def test_only_operations_can_give_a_login(self):
        staff = mail_new_test_user(
            self.env, login="vp.staff@example.com", name="SYNTHETIC Staff",
            groups="base.group_user,faizy_core.group_faizy_user")
        person = self.env["res.partner"].create({
            "name": "SYNTHETIC Second Person", "parent_id": self.shop_a.id, "email": "vp.second@example.com"})
        with self.assertRaises(AccessError):
            person.with_user(staff).action_faizy_vendor_portal_grant()
        self.assertFalse(self.env["res.users"].search([("partner_id", "=", person.id)]))

    def test_each_person_has_their_own_account(self):
        person = self.env["res.partner"].create({
            "name": "SYNTHETIC Second Person", "parent_id": self.shop_a.id, "email": "vp.second@example.com"})
        person.with_user(self.ops).action_faizy_vendor_portal_grant()
        with self.assertRaises(UserError):
            person.with_user(self.ops).action_faizy_vendor_portal_grant()
        users = self.env["res.users"].search([("partner_id", "child_of", self.shop_a.id)])
        self.assertEqual(len(users), 2)
        self.assertEqual(len(set(users.mapped("login"))), 2)

    def test_a_customer_account_is_not_a_vendor(self):
        cust = mail_new_test_user(
            self.env, login="vp.cust@example.com", name="SYNTHETIC Plain Customer", groups="base.group_portal")
        self.authenticate(cust.login, cust.login)
        self.assertEqual(self.url_open("/vendor").status_code, 403)
        self.assertEqual(self.url_open("/vendor/job/%d" % self.job.id).status_code, 403)
        self.assertEqual(self.url_open("/vendor/earnings").status_code, 403)

    def test_signed_out_goes_to_sign_in(self):
        response = self.url_open("/vendor", allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertIn("/web/login", response.headers["Location"])

    def test_suspension_ends_access_at_once(self):
        self._login(self.user_a)
        self.assertEqual(self.url_open("/vendor").status_code, 200)
        self.shop_a.with_user(self.ops).action_faizy_vendor_suspend()
        # Same session, no new sign-in.
        self.assertEqual(self.url_open("/vendor").status_code, 403)
        self.assertEqual(self.url_open("/vendor/job/%d" % self.job.id).status_code, 403)
        response = self._post("/vendor/job/%d/quote" % self.job.id, price="900", availability="noon")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.job.state, "offered")

    # ── what a vendor can see ────────────────────────────────────────────

    def test_vendor_sees_only_their_own_jobs(self):
        other = self._job(self.shop_b, brief="SYNTHETIC job for shop b only")
        self._login(self.user_a)
        home = self.url_open("/vendor").text
        self.assertIn(self.job.name, home)
        self.assertNotIn(other.name, home)
        self.assertNotIn("shop b only", home)
        self.assertEqual(self.url_open("/vendor/job/%d" % other.id).status_code, 404)
        self.assertEqual(self.url_open("/vendor/job/%d/evidence" % other.id).status_code, 404)
        response = self._post("/vendor/job/%d/quote" % other.id, price="900", availability="noon")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(other.state, "offered")

    def test_unsent_job_is_not_visible(self):
        draft = self._job(self.shop_a, send=False, brief="SYNTHETIC not sent yet")
        self._login(self.user_a)
        self.assertNotIn(draft.name, self.url_open("/vendor").text)
        self.assertEqual(self.url_open("/vendor/job/%d" % draft.id).status_code, 404)

    def test_no_customer_detail_reaches_the_vendor(self):
        self._login(self.user_a)
        pages = self.url_open("/vendor").text + self.url_open("/vendor/job/%d" % self.job.id).text
        for secret in (SECRET_NAME, SECRET_PHONE, "3001234567", SECRET_MEMBER, SECRET_STREET,
                       "private order note", self.order.name):
            self.assertNotIn(secret, pages)
        self.assertIn("Gulshan", pages)
        self.assertNotIn("customer", " ".join(self.job._vendor_view().keys()))

    def test_address_shows_only_when_the_office_ticks_it(self):
        self._login(self.user_a)
        self.assertNotIn(SECRET_STREET, self.url_open("/vendor/job/%d" % self.job.id).text)
        self.job.with_user(self.ops).share_address = True
        self.assertIn(SECRET_STREET, self.url_open("/vendor/job/%d" % self.job.id).text)

    def test_vendor_cannot_read_records_directly(self):
        Job = self.env["faizy.vendor.job"].with_user(self.user_a)
        with self.assertRaises(AccessError):
            Job.search([])
        with self.assertRaises(AccessError):
            Job.browse(self.job.id).read(["brief"])
        with self.assertRaises(AccessError):
            self.env["faizy.order"].with_user(self.user_a).browse(self.order.id).read(["title"])
        response = self.url_open(
            "/web/dataset/call_kw", data='{"jsonrpc":"2.0","method":"call","params":{"model":"faizy.vendor.job",'
            '"method":"search_read","args":[[]],"kwargs":{"fields":["brief"]}}}',
            headers={"Content-Type": "application/json"})
        self.assertNotIn("SYNTHETIC 10kg", response.text)

    # ── price ────────────────────────────────────────────────────────────

    def test_price_waits_for_the_office(self):
        self._login(self.user_a)
        self._post("/vendor/job/%d/quote" % self.job.id, price="1,250", availability="Ready by noon", note="Fresh")
        self.assertEqual((self.job.state, self.job.quoted_price, self.job.approved_price), ("quoted", 1250.0, 0.0))
        self.assertEqual(self.job.quoted_by, self.user_a)
        self.assertFalse(self.order.vendor_id)
        # The vendor cannot complete a job whose price is not approved.
        self._post("/vendor/job/%d/complete" % self.job.id, files={"photo": ("p.png", PNG, "image/png")})
        self.assertEqual(self.job.state, "quoted")
        self.assertFalse(self.job.evidence_image)

    def test_only_operations_approve_a_price(self):
        self.job._vendor_quote(1000, "noon", "", self.user_a)
        staff = mail_new_test_user(
            self.env, login="vp.staff2@example.com", name="SYNTHETIC Staff",
            groups="base.group_user,faizy_core.group_faizy_user")
        with self.assertRaises(AccessError):
            self.job.with_user(staff).action_approve_price()
        self.job.with_user(self.ops).action_approve_price()
        self.assertEqual((self.job.state, self.job.approved_price), ("approved", 1000.0))
        self.assertEqual(self.job.approved_by, self.ops)
        self.assertEqual(self.order.vendor_id, self.shop_a)
        self.assertEqual((self.job.commission, self.job.net_payable), (100.0, 900.0))

    def test_changed_price_goes_back_to_approval(self):
        self.job._vendor_quote(1000, "noon", "", self.user_a)
        self.job.with_user(self.ops).action_approve_price()
        self._login(self.user_a)
        self._post("/vendor/job/%d/quote" % self.job.id, price="1400", availability="noon")
        self.assertEqual((self.job.state, self.job.quoted_price), ("quoted", 1400.0))
        self._post("/vendor/job/%d/complete" % self.job.id, files={"photo": ("p.png", PNG, "image/png")})
        self.assertEqual(self.job.state, "quoted")

    def test_bad_prices_are_refused(self):
        self._login(self.user_a)
        for price in ("0", "-5", "abc", ""):
            self._post("/vendor/job/%d/quote" % self.job.id, price=price, availability="noon")
            self.assertEqual(self.job.state, "offered", price)
        self._post("/vendor/job/%d/quote" % self.job.id, price="500", availability=" ")
        self.assertEqual(self.job.state, "offered")

    def test_office_can_ask_for_another_price(self):
        self.job._vendor_quote(5000, "noon", "", self.user_a)
        self.job.with_user(self.ops).action_reject_price()
        self.assertEqual((self.job.state, self.job.approved_price), ("offered", 0.0))

    def test_approving_one_vendor_closes_the_same_job_elsewhere(self):
        twin = self._job(self.shop_b)
        self.job._vendor_quote(1000, "noon", "", self.user_a)
        self.job.with_user(self.ops).action_approve_price()
        self.assertEqual(twin.state, "cancelled")

    # ── offers ───────────────────────────────────────────────────────────

    def test_offer_expires_and_the_office_is_told(self):
        self.job.expires_at = fields.Datetime.now() - timedelta(minutes=1)
        with self.assertRaises(UserError):
            self.job._vendor_quote(900, "noon", "", self.user_a)
        self.Job._cron_expire_offers()
        self.assertEqual(self.job.state, "expired")
        self.assertTrue(self.job.activity_ids)

    def test_decline_is_recorded_with_a_reason(self):
        self._login(self.user_a)
        self._post("/vendor/job/%d/decline" % self.job.id, reason="Out of stock")
        self.assertEqual((self.job.state, self.job.decline_reason), ("declined", "Out of stock"))
        self.assertTrue(self.job.activity_ids)

    # ── completion ───────────────────────────────────────────────────────

    def _approved(self):
        self.job._vendor_quote(1000, "noon", "", self.user_a)
        self.job.with_user(self.ops).action_approve_price()

    def test_completion_needs_a_photo_and_an_office_check(self):
        self._approved()
        self._login(self.user_a)
        self._post("/vendor/job/%d/complete" % self.job.id, note="no photo")
        self.assertEqual(self.job.state, "approved")
        self._post("/vendor/job/%d/complete" % self.job.id, files={"photo": ("p.txt", b"not a photo", "text/plain")})
        self.assertEqual(self.job.state, "approved")
        self._post("/vendor/job/%d/complete" % self.job.id, files={"photo": ("p.png", PNG, "image/png")}, note="Packed")
        self.assertEqual(self.job.state, "done")
        self.assertTrue(self.job.evidence_image)
        # Nothing has reached the order, so nothing has reached the customer.
        self.assertFalse(self.order.proof_image)
        self.assertNotEqual(self.order.state, "completed")
        self.assertEqual(self.url_open("/vendor/job/%d/evidence" % self.job.id).status_code, 200)
        self.job.with_user(self.ops).action_verify()
        self.assertEqual((self.job.state, self.job.verified_by), ("verified", self.ops))

    def test_office_can_send_evidence_back(self):
        self._approved()
        self.job._vendor_complete(base64.b64encode(PNG), "", self.user_a)
        with self.assertRaises(UserError):
            self.job.with_user(self.ops).action_return()
        self.job.with_user(self.ops).return_reason = "Photo is blurred"
        self.job.with_user(self.ops).action_return()
        self.assertEqual(self.job.state, "approved")

    def test_cancel_needs_a_reason_and_a_problem_can_be_reported(self):
        self._approved()
        with self.assertRaises(UserError):
            self.job.with_user(self.ops).action_cancel()
        self._login(self.user_a)
        self._post("/vendor/job/%d/problem" % self.job.id, reason="Customer side changed the order")
        self.assertTrue(self.job.disputed)
        self.assertIn("changed the order", self.job.dispute_reason)
        self.job.with_user(self.ops).write({"cancel_reason": "Order changed"})
        self.job.with_user(self.ops).action_cancel()
        self.assertEqual(self.job.state, "cancelled")

    def test_every_step_is_in_the_history(self):
        # Tracking is written when a request ends; each step here is its own request in real use.
        steps = (
            lambda: self.job._vendor_quote(1000, "noon", "", self.user_a),
            lambda: self.job.with_user(self.ops).action_approve_price(),
            lambda: self.job._vendor_complete(base64.b64encode(PNG), "", self.user_a),
            lambda: self.job.with_user(self.ops).action_verify(),
        )
        self.env.flush_all()
        self.cr.precommit.run()
        for step in steps:
            step()
            self.env.flush_all()
            self.cr.precommit.run()
        tracked = self.job.message_ids.sudo().tracking_value_ids.filtered(lambda t: t.field_id.name == "state")
        self.assertEqual(tracked.sorted("id").mapped("new_value_char")[-4:], [
            "Price to approve", "Approved", "Evidence to check", "Completed"])

    # ── statement ────────────────────────────────────────────────────────

    def test_statement_is_the_vendors_own(self):
        self._approved()
        self.job._vendor_complete(base64.b64encode(PNG), "", self.user_a)
        self.job.with_user(self.ops).action_verify()
        other = self._job(self.shop_b, brief="SYNTHETIC other errand")
        other._vendor_quote(7777, "noon", "", self.user_b)
        other.with_user(self.ops).action_approve_price()
        other._vendor_complete(base64.b64encode(PNG), "", self.user_b)
        other.with_user(self.ops).action_verify()
        self._login(self.user_a)
        page = self.url_open("/vendor/earnings").text
        self.assertIn(self.job.name, page)
        self.assertIn("900", page)
        self.assertIn("Not paid yet", page)
        self.assertNotIn(other.name, page)
        self.assertNotIn("7777", page)

    def test_installable(self):
        manifest = self.url_open("/vendor/manifest.webmanifest").json()
        self.assertEqual(manifest["start_url"], "/vendor")
        self._login(self.user_a)
        self.assertIn("/vendor/manifest.webmanifest", self.url_open("/vendor").text)
        self.logout()
        self.assertIn("/faizy/manifest.webmanifest", self.url_open("/").text)

    # ── languages (decision §79) ─────────────────────────────────────────

    def test_portal_speaks_urdu_and_roman_urdu(self):
        self._login(self.user_a)
        self.assertIn("In hand", self.url_open("/vendor").text)
        page = self.url_open("/vendor/lang/ur").text
        self.assertIn("جاری", page)
        self.assertIn('dir="rtl"', page)
        self.assertNotIn("In hand", page)
        job = self.url_open("/vendor/job/%d" % self.job.id).text
        self.assertIn("قیمت بھیجیں", job)
        self.assertIn("SYNTHETIC 10kg atta", job)
        page = self.url_open("/vendor/lang/ro").text
        self.assertIn("Jaari", page)
        self.assertIn('dir="ltr"', page)
        self.assertIn("Jaari", self.url_open("/vendor/lang/xx").text)

    def test_messages_follow_the_language(self):
        self._login(self.user_a)
        self.url_open("/vendor/lang/ro")
        page = self._post("/vendor/job/%d/quote" % self.job.id, price="abc", availability="noon").text
        self.assertIn("Qeemat hindson mein likhein.", page)
        page = self._post("/vendor/job/%d/quote" % self.job.id, price="900", availability="noon").text
        self.assertIn("Qeemat bhej di gayi.", page)
        self.assertEqual(self.job.state, "quoted")

    def test_all_three_languages_have_the_same_words(self):
        from odoo.addons.faizy_website.controllers.vendor_words import EN, WORDS
        for lang, table in WORDS.items():
            self.assertEqual(set(table), set(EN), lang)
            self.assertFalse([key for key, text in table.items() if not text.strip()], lang)

    # ── alerts (decision §79) ────────────────────────────────────────────

    def _mails(self, user):
        return self.env["mail.mail"].sudo().search([("email_to", "=", user.email)], order="id")

    def test_vendor_is_emailed_at_each_office_step(self):
        self.assertEqual(len(self._mails(self.user_a)), 1)  # the offer, sent in setUp
        self.assertIn(self.job.name, self._mails(self.user_a).subject)
        self.assertFalse(self._mails(self.user_b))
        self.job._vendor_quote(5000, "noon", "", self.user_a)
        self.job.with_user(self.ops).action_reject_price()
        self.job._vendor_quote(1000, "noon", "", self.user_a)
        self.job.with_user(self.ops).action_approve_price()
        self.job._vendor_complete(base64.b64encode(PNG), "", self.user_a)
        self.job.with_user(self.ops).return_reason = "Photo is blurred"
        self.job.with_user(self.ops).action_return()
        self.job.with_user(self.ops).cancel_reason = "Order changed"
        self.job.with_user(self.ops).action_cancel()
        subjects = self._mails(self.user_a).mapped("subject")
        self.assertEqual(len(subjects), 5)
        for word in ("New job offer", "Another price needed", "Price approved", "Evidence sent back", "Job cancelled"):
            self.assertTrue(any(word in subject for subject in subjects), word)

    def test_alert_carries_no_job_or_customer_detail(self):
        mail = self._mails(self.user_a)
        text = (mail.subject or "") + (mail.body_html or "")
        for secret in (SECRET_NAME, SECRET_PHONE, SECRET_MEMBER, SECRET_STREET, "10kg atta", "Gulshan", self.order.name):
            self.assertNotIn(secret, text)
        self.assertIn("/vendor/job/%d" % self.job.id, text)

    def test_every_person_at_the_shop_is_told_and_an_unsent_job_tells_nobody(self):
        person = self.env["res.partner"].create({
            "name": "SYNTHETIC Second Person", "parent_id": self.shop_a.id, "email": "vp.second@example.com"})
        person.with_user(self.ops).action_faizy_vendor_portal_grant()
        second = self.env["res.users"].search([("partner_id", "=", person.id)])
        draft = self._job(self.shop_a, send=False, brief="SYNTHETIC second errand", cancel_reason="Not needed")
        draft.with_user(self.ops).action_cancel()
        self.assertFalse(self._mails(second))
        other = self._job(self.shop_a, brief="SYNTHETIC third errand")
        self.assertEqual(len(self._mails(second)), 1)
        self.assertIn(other.name, self._mails(second).subject)

    # ── phone alerts (decision §84) ──────────────────────────────────────

    PUSH = "odoo.addons.faizy_core.models.faizy_vendor_push.push_to_end_point"
    PHONE = "https://push.example.invalid/phone-a"

    def _phone(self, user, endpoint=None, lang="en"):
        return self.env["faizy.vendor.push.device"]._keep_phone(
            user, endpoint or self.PHONE, {"p256dh": "SYNTHETIC-key", "auth": "SYNTHETIC-auth"}, lang)

    def _pushed(self, action, effect=None):
        """Run an office step and everything queued for after it is saved."""
        self.env["faizy.vendor.push.device"]._public_key()
        self.env.cr.postcommit.clear()
        with patch(self.PUSH, side_effect=effect) as push:
            action()
            self.env.cr.postcommit.run()
        return push

    def test_worker_is_served_for_the_portal_only(self):
        reply = self.url_open("/vendor/sw.js")
        self.assertEqual(reply.status_code, 200)
        self.assertIn("javascript", reply.headers["Content-Type"])
        self.assertEqual(reply.headers["Service-Worker-Allowed"], "/vendor")
        self.assertIn("showNotification", reply.text)
        self.assertNotIn("caches", reply.text)  # nothing is kept offline

    def test_account_screen_offers_alerts_and_jobs_screen_points_to_it(self):
        self._login(self.user_a)
        page = self.url_open("/vendor/account").text
        self.assertIn('id="fz-push"', page)
        self.assertIn("/faizy_website/static/src/js/vendor_push.js", page)
        self.assertIn('data-key="', page)
        jobs = self.url_open("/vendor").text
        self.assertIn('id="fz-push-nudge"', jobs)
        self.assertNotIn('id="fz-push"', jobs)

    def test_a_vendor_phone_signs_up_and_off(self):
        self._login(self.user_a)
        reply = self._post("/vendor/push/on", endpoint=self.PHONE, p256dh="SYNTHETIC-key", auth="SYNTHETIC-auth")
        self.assertEqual(reply.status_code, 200)
        device = self.env["faizy.vendor.push.device"].search([("endpoint", "=", self.PHONE)])
        self.assertEqual(device.user_id, self.user_a)
        self.assertEqual(device.lang, "en")
        # The same phone again is the same phone, not a second one.
        self._post("/vendor/push/on", endpoint=self.PHONE, p256dh="SYNTHETIC-key-2", auth="SYNTHETIC-auth")
        self.assertEqual(self.env["faizy.vendor.push.device"].search_count([("endpoint", "=", self.PHONE)]), 1)
        self.assertEqual(self._post("/vendor/push/off", endpoint=self.PHONE).status_code, 200)
        self.assertFalse(self.env["faizy.vendor.push.device"].search([("endpoint", "=", self.PHONE)]))

    def test_sign_up_is_refused_for_others_and_for_bad_addresses(self):
        outsider = mail_new_test_user(
            self.env, login="vp.outsider@example.com", name="SYNTHETIC Outsider", groups="base.group_portal")
        outsider.password = "vp.outsider@example.com"
        self._login(outsider)
        reply = self._post("/vendor/push/on", endpoint=self.PHONE, p256dh="k", auth="a")
        self.assertEqual(reply.status_code, 403)
        self._login(self.user_a)
        for bad in ({"endpoint": "http://push.example.invalid/x", "p256dh": "k", "auth": "a"},
                    {"endpoint": self.PHONE, "p256dh": "", "auth": "a"},
                    {"endpoint": self.PHONE + "x" * 2100, "p256dh": "k", "auth": "a"}):
            self.assertEqual(self._post("/vendor/push/on", **bad).status_code, 400, bad)
        # Without the page's token the request is not accepted at all.
        self.assertEqual(self.url_open("/vendor/push/on", data={"endpoint": self.PHONE}).status_code, 400)
        self.assertFalse(self.env["faizy.vendor.push.device"].search([]))

    def test_one_vendor_cannot_turn_off_another_vendors_phone(self):
        self._phone(self.user_a)
        self._login(self.user_b)
        self._post("/vendor/push/off", endpoint=self.PHONE)
        self.assertTrue(self.env["faizy.vendor.push.device"].search([("endpoint", "=", self.PHONE)]))

    def test_alert_reaches_the_phone_with_no_job_or_customer_detail(self):
        self._phone(self.user_a)
        self._phone(self.user_b, endpoint="https://push.example.invalid/phone-b")
        holder = {}
        push = self._pushed(lambda: holder.update(job=self._job(self.shop_a, brief="SYNTHETIC push errand")))
        self.assertEqual(push.call_count, 1)  # shop B's phone hears nothing of shop A's job
        sent = push.call_args.kwargs
        self.assertEqual(sent["device"]["endpoint"], self.PHONE)
        for secret in (SECRET_NAME, SECRET_PHONE, SECRET_MEMBER, SECRET_STREET, "push errand", "Gulshan", self.order.name):
            self.assertNotIn(secret, sent["payload"])
        self.assertIn(holder["job"].name, sent["payload"])
        self.assertIn("/vendor/job/%d" % holder["job"].id, sent["payload"])
        self.assertIn("New job offer", sent["payload"])

    def test_alert_is_in_urdu_for_a_phone_set_to_urdu(self):
        self._phone(self.user_a, lang="ur")
        push = self._pushed(lambda: self._job(self.shop_a, brief="SYNTHETIC urdu errand"))
        self.assertIn("ایک نیا کام", json.loads(push.call_args.kwargs["payload"])["body"])

    def test_a_phone_that_is_gone_is_forgotten(self):
        self._phone(self.user_a)
        self._pushed(lambda: self._job(self.shop_a, brief="SYNTHETIC gone errand"), effect=DeviceUnreachableError("gone"))
        self.assertFalse(self.env["faizy.vendor.push.device"].search([("endpoint", "=", self.PHONE)]))

    def test_a_failed_alert_never_stops_the_office(self):
        self._phone(self.user_a)
        holder = {}
        self._pushed(lambda: holder.update(job=self._job(self.shop_a, brief="SYNTHETIC failing errand")),
                     effect=RuntimeError("network"))
        self.assertEqual(holder["job"].state, "offered")
        self.assertTrue(self.env["faizy.vendor.push.device"].search([("endpoint", "=", self.PHONE)]))

    def test_no_phone_no_push_and_nothing_before_the_change_is_saved(self):
        self.env["faizy.vendor.push.device"]._public_key()
        self.env.cr.postcommit.clear()
        with patch(self.PUSH) as push:
            self._job(self.shop_a, brief="SYNTHETIC quiet errand")
            self.env.cr.postcommit.run()
            self.assertEqual(push.call_count, 0)
            self._phone(self.user_a)
            self._job(self.shop_a, brief="SYNTHETIC waiting errand")
            self.assertEqual(push.call_count, 0)  # still waiting for the save
            self.env.cr.postcommit.run()
            self.assertEqual(push.call_count, 1)

    def test_a_person_keeps_at_most_five_phones(self):
        for number in range(7):
            self._phone(self.user_a, endpoint="https://push.example.invalid/phone-%d" % number)
        self.assertEqual(self.env["faizy.vendor.push.device"].search_count([("user_id", "=", self.user_a.id)]), 5)


    # ── laid out as an app (decision §87) ────────────────────────────────

    def test_jobs_sit_under_three_tabs(self):
        in_hand = self._job(self.shop_a, brief="SYNTHETIC in-hand errand")
        in_hand._vendor_quote(800, "noon", "", self.user_a)
        self._login(self.user_a)
        new = self.url_open("/vendor").text
        self.assertIn("SYNTHETIC 10kg atta", new)
        self.assertNotIn("SYNTHETIC in-hand errand", new)
        self.assertIn("Send your price", new)
        hand = self.url_open("/vendor?tab=hand").text
        self.assertIn("SYNTHETIC in-hand errand", hand)
        self.assertNotIn("SYNTHETIC 10kg atta", hand)
        done = self.url_open("/vendor?tab=done").text
        self.assertIn("No earlier jobs yet.", done)
        # An unknown tab is the first tab, never an error.
        self.assertIn("SYNTHETIC 10kg atta", self.url_open("/vendor?tab=zzz").text)

    def test_offer_shows_time_left_and_where_the_job_stands(self):
        self._login(self.user_a)
        self.assertRegex(self.url_open("/vendor").text, r"Answer in \d+h \d+m")
        page = self.url_open("/vendor/job/%d" % self.job.id).text
        self.assertEqual(page.count("fzv-step is-done"), 1)
        self.assertEqual(page.count("fzv-step is-now"), 1)
        self.assertEqual(page.count("fzv-step is-todo"), 3)
        self.job.write({"state": "expired"})
        self.assertNotIn("fzv-step ", self.url_open("/vendor/job/%d" % self.job.id).text)

    def test_app_shell_has_its_own_bar_and_tabs_and_no_site_header(self):
        self._login(self.user_a)
        for path in ("/vendor", "/vendor/earnings", "/vendor/account", "/vendor/job/%d" % self.job.id):
            page = self.url_open(path).text
            self.assertIn('class="fzv-top"', page, path)
            self.assertEqual(page.count('class="fzv-tab '), 3, path)
            self.assertNotIn('<header id="top"', page, path)
            self.assertNotIn('id="footer"', page, path)

    def test_account_screen_shows_who_is_signed_in_and_nothing_of_customers(self):
        self._login(self.user_a)
        page = self.url_open("/vendor/account").text
        self.assertIn(self.shop_a.name, page)
        self.assertIn(self.user_a.name, page)
        self.assertIn("wa.me/923342726048", page)
        for secret in (SECRET_NAME, SECRET_PHONE, SECRET_MEMBER, SECRET_STREET, self.shop_b.name):
            self.assertNotIn(secret, page)
        # The language in use is the one marked.
        self.assertRegex(page, r'fzv-seg-item is-on"[^>]*href="/vendor/lang/en')
        # Choosing a language there comes back there.
        reply = self.url_open("/vendor/lang/ro?next=account", allow_redirects=False)
        self.assertTrue(reply.headers["Location"].endswith("/vendor/account"))

    def test_account_screen_is_closed_to_a_person_who_is_not_a_vendor(self):
        outsider = mail_new_test_user(
            self.env, login="vp.nobody@example.com", name="SYNTHETIC Nobody", groups="base.group_portal")
        outsider.password = "vp.nobody@example.com"
        self._login(outsider)
        self.assertEqual(self.url_open("/vendor/account").status_code, 403)

