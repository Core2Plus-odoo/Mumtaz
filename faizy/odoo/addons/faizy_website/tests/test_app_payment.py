import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import HttpCase


@tagged("post_install", "-at_install", "faizy")
class TestAppPlanPayment(HttpCase):
    """Choose a plan, pay by Easypaisa or bank, a person confirms, the plan starts (decision §59)."""

    def setUp(self):
        super().setUp()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("faizy.show_plan_prices", "on")
        params.set_param("faizy.service_cities", False)
        self.env.ref("base.PKR").active = True
        self.env.company.write({
            "faizy_easypaisa_number": "0300 0000000", "faizy_easypaisa_title": "SYNTHETIC Faizy",
            "faizy_bank_name": False, "faizy_bank_title": False, "faizy_bank_iban": False})
        self.cust = mail_new_test_user(
            self.env, login="pay.cust@example.com", name="SYNTHETIC Payer", groups="base.group_portal")
        self.cust.partner_id.write({"is_faizy_customer": True, "faizy_free_activities": 0})
        self.other = mail_new_test_user(
            self.env, login="pay.other@example.com", name="SYNTHETIC Other", groups="base.group_portal")
        self.other.partner_id.is_faizy_customer = True
        self.ops = mail_new_test_user(
            self.env, login="pay.ops@example.com", name="SYNTHETIC Ops",
            groups="base.group_user,faizy_core.group_faizy_ops")
        self.staff = mail_new_test_user(
            self.env, login="pay.staff@example.com", name="SYNTHETIC Staff",
            groups="base.group_user,faizy_core.group_faizy_user")
        self.lite = self.env.ref("faizy_core.plan_lite")
        self.authenticate("pay.cust@example.com", "pay.cust@example.com")

    def _post(self, url, **body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _profile(self):
        return json.loads(self.url_open("/api/care/profile").text)

    def _choose(self):
        status, data = self._post("/api/care/plan/choose", plan_id=self.lite.id)
        self.assertEqual(status, 200, data)
        return data["payment"]

    def _payment(self, row):
        return self.env["faizy.payment"].browse(row["id"])

    def test_profile_shows_where_to_pay_and_the_credits(self):
        profile = self._profile()
        self.assertEqual(profile["payment"]["easypaisa"], {"number": "0300 0000000", "title": "SYNTHETIC Faizy"})
        self.assertIsNone(profile["payment"]["bank"])
        lite = next(plan for plan in profile["plans"] if plan["id"] == self.lite.id)
        self.assertEqual(lite["credits"], self.lite.activities_included)
        self.assertIsNone(profile["pending_payment"])

    def test_nothing_is_offered_while_prices_are_hidden_or_no_account_is_set(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.show_plan_prices", "off")
        self.assertFalse(self._profile()["payment"]["ready"])
        status, data = self._post("/api/care/plan/choose", plan_id=self.lite.id)
        self.assertEqual((status, data["error"]), (409, "plans_not_open"))
        self.env["ir.config_parameter"].sudo().set_param("faizy.show_plan_prices", "on")
        self.env.company.faizy_easypaisa_number = False
        status, data = self._post("/api/care/plan/choose", plan_id=self.lite.id)
        self.assertEqual((status, data["error"]), (409, "plans_not_open"))

    def test_choosing_a_plan_quotes_the_rupee_price_and_starts_nothing(self):
        row = self._choose()
        self.assertEqual((row["amount"], row["currency"], row["state"]), (1999.0, "PKR", "awaiting"))
        self.assertTrue(row["reference"].startswith("FPY-"))
        self.assertFalse(self.cust.partner_id.faizy_subscription_id)
        self.assertEqual(self._profile()["pending_payment"]["id"], row["id"])
        # Choosing again replaces the unpaid one; it never stacks them.
        again = self._choose()
        self.assertEqual(self._payment(row).state, "cancelled")
        self.assertNotEqual(again["id"], row["id"])

    def test_i_have_paid_needs_a_method_we_offer_and_a_transaction_id(self):
        row = self._choose()
        status, data = self._post("/api/care/payment/%d/paid" % row["id"], method="bank", transaction_ref="12345678")
        self.assertEqual((status, data["errors"]), (400, {"method": "invalid"}))
        status, data = self._post("/api/care/payment/%d/paid" % row["id"], method="easypaisa", transaction_ref=" 1 ")
        self.assertEqual((status, data["errors"]), (400, {"transaction_ref": "required"}))
        status, data = self._post(
            "/api/care/payment/%d/paid" % row["id"], method="easypaisa", transaction_ref=" 2412 0398 7765 ")
        self.assertEqual((status, data["payment"]["state"]), (200, "submitted"))
        self.assertEqual(self._payment(row).transaction_ref, "2412 0398 7765")
        # Still no plan: a person has to see the money first.
        self.assertFalse(self.cust.partner_id.faizy_subscription_id)
        status, data = self._post("/api/care/plan/choose", plan_id=self.lite.id)
        self.assertEqual((status, data["error"]), (409, "payment_being_checked"))

    def test_confirming_starts_a_prepaid_month_and_only_ops_may(self):
        row = self._choose()
        self._post("/api/care/payment/%d/paid" % row["id"], method="easypaisa", transaction_ref="24120398")
        payment = self._payment(row)
        with self.assertRaises(UserError):
            payment.with_user(self.staff).action_confirm()
        payment.with_user(self.ops).action_confirm()
        self.assertEqual(payment.state, "confirmed")
        subscription = self.cust.partner_id.faizy_subscription_id
        self.assertEqual((subscription.plan_id, subscription.state), (self.lite, "active"))
        self.assertTrue(subscription.cancel_at_period_end)
        self.assertEqual(subscription.activities_remaining, self.lite.activities_included)
        self.assertEqual(subscription.currency_id.name, "PKR")
        with self.assertRaises(UserError):
            payment.with_user(self.ops).action_confirm()
        # The nightly billing run ends a prepaid month; it never bills or tops up.
        subscription.next_invoice_date = subscription.period_start
        self.env["faizy.subscription"]._cron_recurring_invoice()
        self.assertEqual(subscription.state, "cancelled")
        self.assertFalse(subscription.invoice_ids)

    def test_renewing_early_carries_unused_credits(self):
        first = self._choose()
        self._post("/api/care/payment/%d/paid" % first["id"], method="easypaisa", transaction_ref="24120398")
        self._payment(first).with_user(self.ops).action_confirm()
        subscription = self.cust.partner_id.faizy_subscription_id
        subscription.sudo().activities_used = 4
        old_end = subscription.period_end
        second = self._choose()
        self._post("/api/care/payment/%d/paid" % second["id"], method="easypaisa", transaction_ref="24129999")
        self._payment(second).with_user(self.ops).action_confirm()
        self.assertEqual(subscription.period_start, old_end)
        self.assertEqual(subscription.activities_remaining, 2 * self.lite.activities_included - 4)
        self.assertEqual(self.env["faizy.subscription"].search_count([("partner_id", "=", self.cust.partner_id.id)]), 1)

    def test_rejecting_needs_a_reason_and_tells_the_app(self):
        row = self._choose()
        self._post("/api/care/payment/%d/paid" % row["id"], method="easypaisa", transaction_ref="24120398")
        payment = self._payment(row)
        with self.assertRaises(UserError):
            payment.with_user(self.ops).action_reject()
        payment.with_user(self.ops).reject_reason = "Amount received was less"
        payment.with_user(self.ops).action_reject()
        pending = self._profile()["pending_payment"]
        self.assertEqual((pending["state"], pending["reject_reason"]), ("rejected", "Amount received was less"))
        self.assertFalse(self.cust.partner_id.faizy_subscription_id)

    def test_another_customers_payment_cannot_be_touched(self):
        theirs = self.env["faizy.payment"].create({
            "partner_id": self.other.partner_id.id, "plan_id": self.lite.id,
            "currency_id": self.env.ref("base.PKR").id, "amount": 1999})
        for action in ("paid", "cancel"):
            status, _data = self._post(
                "/api/care/payment/%d/%s" % (theirs.id, action), method="easypaisa", transaction_ref="24120398")
            self.assertEqual(status, 404, action)
        self.assertEqual(theirs.state, "awaiting")

    def test_a_delivery_service_uses_two_care_credits(self):
        Service = self.env["faizy.service"]
        delivery = Service.search([("code", "=", "med")], limit=1)
        plain = Service.search([("code", "=", "bills")], limit=1)
        self.assertEqual((delivery.credits_used, plain.credits_used), (2, 1))
        partner = self.cust.partner_id
        partner.faizy_free_activities = 3
        Order = self.env["faizy.order"]

        def order(service):
            return Order.create(
                {"partner_id": partner.id, "service_id": service.id, "title": "SYNTHETIC", "city": "Karachi"})

        first = order(delivery)
        first.with_user(self.ops).action_confirm()
        self.assertEqual(partner.faizy_free_activities, 1)
        self.assertEqual(self.env["faizy.activity.log"].search_count([("order_id", "=", first.id)]), 2)
        # One credit left is not enough for another delivery job without a plan.
        second = order(delivery)
        with self.assertRaises(UserError):
            second.with_user(self.ops).action_confirm()
        third = order(plain)
        third.with_user(self.ops).action_confirm()
        self.assertEqual(partner.faizy_free_activities, 0)
