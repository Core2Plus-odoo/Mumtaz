import json
from datetime import datetime, timedelta

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import HttpCase


@tagged("post_install", "-at_install", "faizy")
class TestAppScheduledDelivery(HttpCase):
    """Anything delivered is booked for a day and a window, from the next day (decision §76)."""

    def setUp(self):
        super().setUp()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("faizy.service_cities", False)
        params.set_param("faizy.delivery_cutoff_hour", False)
        params.set_param("faizy.urgent_delivery_charge", False)
        self.Order = self.env["faizy.order"]
        self.cust = mail_new_test_user(
            self.env, login="deliv.cust@example.com", name="SYNTHETIC Delivery Customer", groups="base.group_portal")
        self.cust.partner_id.write({"is_faizy_customer": True, "faizy_free_activities": 5})
        self.other = mail_new_test_user(
            self.env, login="deliv.other@example.com", name="SYNTHETIC Other", groups="base.group_portal")
        self.other.partner_id.write({"is_faizy_customer": True, "faizy_free_activities": 5})
        self.ops = mail_new_test_user(
            self.env, login="deliv.ops@example.com", name="SYNTHETIC Ops",
            groups="base.group_user,faizy_core.group_faizy_ops")
        Service = self.env["faizy.service"]
        self.delivery = Service.create({"name": "SYNTHETIC groceries", "code": "syn_deliv", "needs_delivery": True})
        self.visit = Service.create({"name": "SYNTHETIC visit", "code": "syn_visit"})
        self.earliest = self.Order._faizy_earliest_delivery_date()
        self.authenticate("deliv.cust@example.com", "deliv.cust@example.com")

    def _post(self, url, **body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _request(self, service, tag, **extra):
        body = {"service_id": service.id, "city": "Karachi", "description": "SYNTHETIC %s" % tag,
                "client_request_id": "deliv-%s" % tag, "delivery_aware": True}
        body.update(extra)
        return self._post("/api/care/request", **body)

    def _order(self, data):
        return self.Order.browse(data["order"]["id"])

    # ── the rules themselves ─────────────────────────────────────────────

    def test_cutoff_moves_the_earliest_day(self):
        # 12:59 UTC is 17:59 in Karachi: still before the 6pm cut-off.
        before = self.Order._faizy_earliest_delivery_date(datetime(2026, 12, 12, 12, 59))
        after = self.Order._faizy_earliest_delivery_date(datetime(2026, 12, 12, 13, 0))
        self.assertEqual((before.isoformat(), after.isoformat()), ("2026-12-13", "2026-12-14"))
        # Late evening UTC is already the next day in Karachi.
        night = self.Order._faizy_earliest_delivery_date(datetime(2026, 12, 12, 20, 0))
        self.assertEqual(night.isoformat(), "2026-12-14")

    def test_cutoff_hour_can_be_changed(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.delivery_cutoff_hour", "20")
        day = self.Order._faizy_earliest_delivery_date(datetime(2026, 12, 12, 14, 0))  # 7pm Karachi
        self.assertEqual(day.isoformat(), "2026-12-13")

    def test_window_start_is_stored_in_karachi_time(self):
        day = datetime(2026, 12, 20).date()
        self.assertEqual(self.Order._faizy_delivery_datetime(day, "early"), datetime(2026, 12, 20, 5, 0))
        self.assertEqual(self.Order._faizy_delivery_datetime(day, "late"), datetime(2026, 12, 20, 10, 0))

    # ── what the app is told ─────────────────────────────────────────────

    def test_options_describe_the_delivery_rules(self):
        options = json.loads(self.url_open("/api/care/request/options").text)
        delivery = options["delivery"]
        self.assertEqual([w["id"] for w in delivery["windows"]], ["early", "late"])
        self.assertEqual((delivery["windows"][0]["from_hour"], delivery["windows"][1]["to_hour"]), (10, 21))
        self.assertEqual(delivery["cutoff_hour"], 18)
        self.assertEqual(delivery["earliest_date"], self.earliest.isoformat())
        self.assertIsNone(delivery["urgent_charge"], "no charge is shown until one is set")
        services = {s["id"]: s for c in options["categories"] for s in c["services"]}
        if self.delivery.id in services:  # listed only when it has a category
            self.assertTrue(services[self.delivery.id]["needs_delivery"])

    def test_urgent_charge_is_shown_once_set(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.urgent_delivery_charge", "350")
        options = json.loads(self.url_open("/api/care/request/options").text)
        self.assertEqual(options["delivery"]["urgent_charge"], 350.0)

    # ── booking ──────────────────────────────────────────────────────────

    def test_a_delivery_needs_a_day_and_a_window(self):
        status, data = self._request(self.delivery, "none")
        self.assertEqual(status, 400, data)
        self.assertIn("scheduled_date", data["errors"])
        self.assertIn("delivery_window", data["errors"])
        status, data = self._request(self.delivery, "nowindow", scheduled_date=self.earliest.isoformat())
        self.assertEqual(status, 400, data)
        self.assertEqual(list(data["errors"]), ["delivery_window"])
        self.assertFalse(self.Order.search([("partner_id", "=", self.cust.partner_id.id)]))

    def test_today_and_tomorrow_after_cutoff_are_too_soon(self):
        too_soon = self.earliest - timedelta(days=1)
        status, data = self._request(self.delivery, "soon", scheduled_date=too_soon.isoformat(), delivery_window="early")
        self.assertEqual(status, 400, data)
        self.assertIn("scheduled_date", data["errors"])

    def test_a_far_away_day_is_refused(self):
        far = self.earliest + timedelta(days=60)
        status, data = self._request(self.delivery, "far", scheduled_date=far.isoformat(), delivery_window="late")
        self.assertEqual(status, 400, data)
        self.assertIn("scheduled_date", data["errors"])

    def test_a_valid_slot_is_booked(self):
        status, data = self._request(
            self.delivery, "ok", scheduled_date=self.earliest.isoformat(), delivery_window="late")
        self.assertEqual(status, 200, data)
        order = self._order(data)
        self.assertEqual(order.delivery_window, "late")
        self.assertEqual(order.scheduled_date, self.Order._faizy_delivery_datetime(self.earliest, "late"))
        self.assertEqual(order.priority, "0")
        self.assertFalse(order.urgent_delivery)
        self.assertEqual(data["order"]["delivery_window"], "late")
        detail = json.loads(self.url_open("/api/care/orders/%s" % order.id).text)
        self.assertTrue(detail["can_reschedule"])

    def test_a_visit_is_not_touched_by_the_rule(self):
        status, data = self._request(self.visit, "visit")
        self.assertEqual(status, 200, data)
        order = self._order(data)
        self.assertFalse(order.delivery_window)
        self.assertFalse(order.scheduled_date)
        status, data = self._request(self.visit, "visit-urgent", urgent=True)
        self.assertEqual(status, 200, data)
        self.assertEqual(self._order(data).priority, "1")
        self.assertFalse(self._order(data).urgent_delivery)

    # ── urgent delivery ──────────────────────────────────────────────────

    def test_urgent_delivery_is_a_request_a_person_accepts(self):
        self.env["ir.config_parameter"].sudo().set_param("faizy.urgent_delivery_charge", "350")
        status, data = self._request(self.delivery, "urgent", urgent_delivery=True)
        self.assertEqual(status, 200, data)
        order = self._order(data)
        self.assertEqual((order.urgent_delivery, order.priority), ("requested", "1"))
        self.assertFalse(order.scheduled_date)
        self.assertFalse(order.urgent_delivery_charge, "no charge until someone accepts")
        self.assertEqual(data["order"]["urgent_delivery"], "requested")
        order.with_user(self.ops).action_accept_urgent_delivery()
        self.assertEqual((order.urgent_delivery, order.urgent_delivery_charge), ("accepted", 350.0))
        with self.assertRaises(UserError):
            order.with_user(self.ops).action_accept_urgent_delivery()

    def test_urgent_delivery_can_be_declined(self):
        _status, data = self._request(self.delivery, "decline", urgent_delivery=True)
        order = self._order(data)
        order.with_user(self.ops).action_decline_urgent_delivery()
        self.assertEqual((order.urgent_delivery, order.priority, order.urgent_delivery_charge), ("declined", "0", 0.0))

    def test_an_older_app_marking_a_delivery_urgent_asks_for_urgent_delivery(self):
        status, data = self._request(self.delivery, "old", urgent=True)
        self.assertEqual(status, 200, data)
        self.assertEqual(self._order(data).urgent_delivery, "requested")

    # ── changing the slot ────────────────────────────────────────────────

    def _booked(self, tag="move"):
        _status, data = self._request(
            self.delivery, tag, scheduled_date=self.earliest.isoformat(), delivery_window="early")
        return self._order(data)

    def test_customer_moves_the_delivery_before_the_cutoff(self):
        order = self._booked()
        new_day = self.earliest + timedelta(days=2)
        status, data = self._post(
            "/api/care/orders/%s/reschedule" % order.id, scheduled_date=new_day.isoformat(), delivery_window="late")
        self.assertEqual(status, 200, data)
        self.assertEqual(order.delivery_window, "late")
        self.assertEqual(order.scheduled_date, self.Order._faizy_delivery_datetime(new_day, "late"))

    def test_a_bad_slot_is_refused_when_moving(self):
        order = self._booked("bad")
        before = order.scheduled_date
        status, data = self._post(
            "/api/care/orders/%s/reschedule" % order.id,
            scheduled_date=(self.earliest - timedelta(days=1)).isoformat(), delivery_window="noon")
        self.assertEqual(status, 400, data)
        self.assertEqual(set(data["errors"]), {"scheduled_date", "delivery_window"})
        self.assertEqual(order.scheduled_date, before)

    def test_no_move_once_someone_has_the_job_or_the_cutoff_has_passed(self):
        order = self._booked("late")
        # The day before delivery, after the cut-off: the earliest bookable day is now later.
        after_cutoff = order.scheduled_date - timedelta(hours=15, minutes=30)  # 6:30pm Karachi the day before
        self.assertFalse(order._customer_can_reschedule(after_cutoff))
        order.sudo().state = "assigned"
        status, data = self._post(
            "/api/care/orders/%s/reschedule" % order.id,
            scheduled_date=(self.earliest + timedelta(days=1)).isoformat(), delivery_window="late")
        self.assertEqual((status, data["error"]), (400, "cannot_reschedule"))

    def test_another_customers_delivery_cannot_be_moved(self):
        order = self._booked("mine")
        self.authenticate("deliv.other@example.com", "deliv.other@example.com")
        status, data = self._post(
            "/api/care/orders/%s/reschedule" % order.id,
            scheduled_date=(self.earliest + timedelta(days=1)).isoformat(), delivery_window="late")
        self.assertEqual((status, data["error"]), (404, "not_found"))
        self.assertEqual(order.delivery_window, "early")

    # ── apps installed before the rule ──────────────────────────────────

    def _legacy(self, tag, **extra):
        body = {"service_id": self.delivery.id, "city": "Karachi", "description": "SYNTHETIC %s" % tag,
                "client_request_id": "legacy-%s" % tag}
        body.update(extra)
        return self._post("/api/care/request", **body)

    def test_older_app_delivery_is_taken_for_the_earliest_day(self):
        status, data = self._legacy("plain")
        self.assertEqual(status, 200, data)
        order = self._order(data)
        self.assertEqual(order._faizy_delivery_day(), self.earliest)
        self.assertFalse(order.delivery_window)
        self.assertFalse(order.urgent_delivery)
        self.assertTrue(any("older app" in (m.body or "") for m in order.message_ids))

    def test_older_app_same_day_date_is_moved_to_the_earliest_day(self):
        today = self.Order._faizy_delivery_today()[0]
        status, data = self._legacy("today", scheduled_date=today.isoformat())
        self.assertEqual(status, 200, data)
        self.assertEqual(self._order(data)._faizy_delivery_day(), self.earliest)

    def test_older_app_later_date_is_kept(self):
        day = self.earliest + timedelta(days=3)
        status, data = self._legacy("later", scheduled_date=day.isoformat())
        self.assertEqual(status, 200, data)
        self.assertEqual(self._order(data)._faizy_delivery_day(), day)

    def test_older_app_urgent_is_still_only_a_request(self):
        status, data = self._legacy("urgent", urgent=True)
        self.assertEqual(status, 200, data)
        self.assertEqual(self._order(data).urgent_delivery, "requested")

    # ── repeating deliveries ────────────────────────────────────────────

    def test_repeating_delivery_keeps_its_window(self):
        day = fields.Date.context_today(self.Order)
        template = self.Order.create({
            "partner_id": self.cust.partner_id.id, "service_id": self.delivery.id, "city": "Karachi",
            "title": "SYNTHETIC repeating delivery", "delivery_window": "late",
            "is_recurring": True, "recurrence_type": "weekly", "recurrence_next_date": day,
        })
        self.Order._cron_generate_recurring()
        child = self.Order.search([("parent_order_id", "=", template.id)])
        self.assertEqual(len(child), 1)
        self.assertEqual(child.delivery_window, "late")
        self.assertEqual(child.scheduled_date, self.Order._faizy_delivery_datetime(day, "late"))
