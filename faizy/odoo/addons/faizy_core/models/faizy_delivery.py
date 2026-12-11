"""Scheduled delivery (decision §76).

Anything a rider goes out for is booked for a day and a window, from the next
day onwards, so that a day's stops can be planned as one route. An order placed
after the cut-off goes to the day after next. Urgent delivery is a request the
team accepts only when someone is free, at a delivery charge.

The rules live on the order model, not in a controller, so the web form, the
app's API and anything written later all book against the same ones.
"""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from odoo import api, fields, models
from odoo.exceptions import UserError

from .faizy_whatsapp import SEND_TIMEZONE

# (key, label, first hour, last hour) in the delivery timezone.
DELIVERY_WINDOWS = (
    ("early", "10am to 3pm", 10, 15),
    ("late", "3pm to 9pm", 15, 21),
)
DELIVERY_CUTOFF_HOUR = 18
# How far ahead a customer may book. Further out is a conversation, not a tap.
DELIVERY_HORIZON_DAYS = 30


class FaizyOrder(models.Model):
    _inherit = "faizy.order"

    delivery_window = fields.Selection(
        [(key, label) for key, label, _start, _end in DELIVERY_WINDOWS],
        string="Delivery window", tracking=True,
        help="The part of the day the customer chose. Karachi time.")
    urgent_delivery = fields.Selection(
        [("requested", "Requested"), ("accepted", "Accepted"), ("declined", "Declined")],
        string="Urgent delivery", tracking=True, copy=False,
        help="The customer asked for delivery outside the schedule. It stands "
             "only once someone here accepts it.")
    urgent_delivery_charge = fields.Float(
        string="Urgent delivery charge", tracking=True, copy=False,
        help="What the customer was told the urgent delivery costs. Recorded "
             "here; it is not invoiced or collected automatically.")

    # ── Rules ────────────────────────────────────────────────────────────

    @api.model
    def _faizy_delivery_tz(self):
        name = self.env["ir.config_parameter"].sudo().get_param("faizy.send_timezone", SEND_TIMEZONE)
        try:
            return ZoneInfo(name or SEND_TIMEZONE)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo(SEND_TIMEZONE)

    @api.model
    def _faizy_delivery_cutoff_hour(self):
        raw = self.env["ir.config_parameter"].sudo().get_param("faizy.delivery_cutoff_hour")
        # An unset parameter comes back as False, and int(False) is 0: midnight
        # would silently become the cut-off.
        if not raw or not str(raw).strip():
            return DELIVERY_CUTOFF_HOUR
        try:
            hour = int(str(raw).strip())
        except (TypeError, ValueError):
            return DELIVERY_CUTOFF_HOUR
        return hour if 0 <= hour <= 23 else DELIVERY_CUTOFF_HOUR

    @api.model
    def _faizy_delivery_today(self, now=None):
        """The delivery timezone's calendar date for `now` (naive UTC)."""
        local = (now or fields.Datetime.now()).replace(tzinfo=timezone.utc).astimezone(self._faizy_delivery_tz())
        return local.date(), local

    @api.model
    def _faizy_earliest_delivery_date(self, now=None):
        """Tomorrow before the cut-off, the day after once it has passed."""
        today, local = self._faizy_delivery_today(now)
        days = 1 if local.hour < self._faizy_delivery_cutoff_hour() else 2
        return today + timedelta(days=days)

    @api.model
    def _faizy_latest_delivery_date(self, now=None):
        today, _local = self._faizy_delivery_today(now)
        return today + timedelta(days=DELIVERY_HORIZON_DAYS)

    @api.model
    def _faizy_urgent_delivery_charge(self):
        """The published charge, or 0 while none has been set."""
        raw = self.env["ir.config_parameter"].sudo().get_param("faizy.urgent_delivery_charge")
        if not raw:
            return 0.0
        try:
            return max(float(raw), 0.0)
        except (TypeError, ValueError):
            return 0.0

    @api.model
    def _faizy_delivery_options(self, now=None):
        """What a booking screen needs to offer a delivery slot."""
        return {
            "timezone": str(self._faizy_delivery_tz()),
            "cutoff_hour": self._faizy_delivery_cutoff_hour(),
            "earliest_date": self._faizy_earliest_delivery_date(now).isoformat(),
            "latest_date": self._faizy_latest_delivery_date(now).isoformat(),
            "windows": [
                {"id": key, "label": label, "from_hour": start, "to_hour": end}
                for key, label, start, end in DELIVERY_WINDOWS
            ],
            "urgent_charge": self._faizy_urgent_delivery_charge() or None,
        }

    @api.model
    def _faizy_check_delivery_slot(self, day, window, now=None):
        """Why this day and window cannot be booked, as {field: reason}. Empty when it can."""
        errors = {}
        if not day:
            errors["scheduled_date"] = "delivery_date_required"
        elif day < self._faizy_earliest_delivery_date(now):
            errors["scheduled_date"] = "delivery_too_soon"
        elif day > self._faizy_latest_delivery_date(now):
            errors["scheduled_date"] = "delivery_too_far"
        if window not in {key for key, _label, _start, _end in DELIVERY_WINDOWS}:
            errors["delivery_window"] = "delivery_window_required"
        return errors

    @api.model
    def _faizy_delivery_datetime(self, day, window):
        """The window's first hour on that day, as naive UTC for a Datetime field."""
        start = next((s for key, _label, s, _end in DELIVERY_WINDOWS if key == window), DELIVERY_WINDOWS[0][2])
        local = datetime.combine(day, time(start, 0), tzinfo=self._faizy_delivery_tz())
        return local.astimezone(timezone.utc).replace(tzinfo=None)

    def _faizy_delivery_day(self):
        """This order's delivery day in the delivery timezone, or False."""
        self.ensure_one()
        if not self.scheduled_date:
            return False
        return self.scheduled_date.replace(tzinfo=timezone.utc).astimezone(self._faizy_delivery_tz()).date()

    def _customer_can_reschedule(self, now=None):
        """Until the cut-off the day before, and only before anyone is on it."""
        self.ensure_one()
        if not self.service_id.needs_delivery or self.state != "pending" or not self.delivery_window:
            return False
        day = self._faizy_delivery_day()
        return bool(day and day >= self._faizy_earliest_delivery_date(now))

    # ── Urgent delivery: a person decides ───────────────────────────────

    def action_accept_urgent_delivery(self):
        for order in self:
            if order.urgent_delivery != "requested":
                raise UserError(self.env._("Only a requested urgent delivery can be accepted."))
            order.write({
                "urgent_delivery": "accepted",
                "urgent_delivery_charge": order.urgent_delivery_charge or order._faizy_urgent_delivery_charge(),
                "priority": "1",
            })

    def action_decline_urgent_delivery(self):
        """Back onto the schedule. Someone then agrees a day and window with the customer."""
        for order in self:
            if order.urgent_delivery != "requested":
                raise UserError(self.env._("Only a requested urgent delivery can be declined."))
            order.write({"urgent_delivery": "declined", "urgent_delivery_charge": 0.0, "priority": "0"})
