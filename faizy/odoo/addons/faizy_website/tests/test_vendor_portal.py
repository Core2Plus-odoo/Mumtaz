import base64
from datetime import timedelta

from odoo import fields, http
from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import HttpCase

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
