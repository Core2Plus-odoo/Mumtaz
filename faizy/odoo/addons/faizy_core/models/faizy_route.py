"""A Faizy's run for one day, put in the shortest sensible order.

No paid map service is used. Distances are straight-line (haversine) scaled by
a road factor, and times assume one average city speed. They are estimates for
planning the order of stops, not live traffic; the Google Maps link staff
forward to the Faizy does the real turn-by-turn.
"""
from datetime import datetime, time, timedelta
from math import asin, cos, radians, sin, sqrt
from urllib.parse import quote

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

EARTH_KM = 6371.0088
# Google Maps accepts an origin, a destination and up to nine points between.
POINTS_PER_LINK = 11
MAX_STOPS = 60


def haversine_km(a, b):
    """Straight-line km between two (lat, lng) points."""
    lat1, lng1, lat2, lng2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 2 * EARTH_KM * asin(sqrt(h))


def path_km(points, order, start=None):
    total, here = 0.0, start
    for index in order:
        if here is not None:
            total += haversine_km(here, points[index])
        here = points[index]
    return total


def _feasible(order, after):
    seen = set()
    for index in order:
        need = after.get(index)
        if need is not None and need not in seen:
            return False
        seen.add(index)
    return True


def _improve(points, order, after, start):
    """Relocate single stops and reverse stretches while the path gets shorter
    and every pickup still comes before its drop."""
    best = path_km(points, order, start)
    improved = True
    while improved:
        improved = False
        size = len(order)
        for i in range(size):
            for j in range(size):
                if i == j:
                    continue
                trial = order[:i] + order[i + 1:]
                trial.insert(j, order[i])
                if not _feasible(trial, after):
                    continue
                km = path_km(points, trial, start)
                if km < best - 1e-9:
                    order, best, improved = trial, km, True
        for i in range(size - 1):
            for j in range(i + 1, size):
                trial = order[:i] + order[i:j + 1][::-1] + order[j + 1:]
                if not _feasible(trial, after):
                    continue
                km = path_km(points, trial, start)
                if km < best - 1e-9:
                    order, best, improved = trial, km, True
    return order


def plan_order(points, after=None, start=None, first=()):
    """Order in which to visit `points` ([(lat, lng)]).

    `after` maps a point's index to the index that must be visited before it
    (a drop after its pickup). `first` is the set of indexes to clear before
    anything else (urgent errands). `start` is where the day begins; without
    it the run begins at whichever stop makes the path shortest.
    """
    after = dict(after or {})
    first = set(first)
    # A pickup belongs to the same tier as its drop.
    for drop, pickup in after.items():
        if drop in first:
            first.add(pickup)
    done, here = [], start
    for tier in (sorted(first), [i for i in range(len(points)) if i not in first]):
        if not tier:
            continue
        starts = [None] if here is not None else [i for i in tier if after.get(i) is None]
        best = None
        for opening in starts:
            order, visited, at = [], set(done), here
            todo = set(tier)
            if opening is not None:
                order.append(opening)
                visited.add(opening)
                todo.discard(opening)
                at = points[opening]
            while todo:
                ready = [i for i in todo if after.get(i) is None or after[i] in visited]
                nxt = min(ready, key=lambda i: (haversine_km(at, points[i]), i))
                order.append(nxt)
                visited.add(nxt)
                todo.discard(nxt)
                at = points[nxt]
            tier_after = {k: v for k, v in after.items() if k in tier and v in tier}
            order = _improve(points, order, tier_after, here)
            km = path_km(points, order, here)
            if best is None or km < best[0] - 1e-9:
                best = (km, order)
        done += best[1]
        here = points[done[-1]]
    return done


class FaizyRoute(models.Model):
    _name = "faizy.route"
    _description = "Faizy Route (one Faizy, one day)"
    _inherit = ["mail.thread", "faizy.geo.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    worker_id = fields.Many2one(
        "faizy.worker", string="Faizy", required=True, index=True, tracking=True,
        domain="[('state', '=', 'active')]",
    )
    date = fields.Date(required=True, default=fields.Date.context_today, index=True, tracking=True)
    start_time = fields.Float(string="Leaves at", default=10.0, help="Karachi time, 24-hour.")
    state = fields.Selection(
        [("draft", "Draft"), ("planned", "Planned"), ("done", "Done")],
        default="draft", required=True, tracking=True,
    )
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, index=True)
    stop_ids = fields.One2many("faizy.route.stop", "route_id", string="Stops")
    stop_count = fields.Integer(compute="_compute_totals")
    total_km = fields.Float(string="Estimated km", compute="_compute_totals", digits=(8, 1))
    total_minutes = fields.Integer(string="Estimated minutes", compute="_compute_totals")
    saved_km = fields.Float(
        string="Km saved", digits=(8, 1), readonly=True, copy=False,
        help="Against the order the stops were in before the last optimise.",
    )
    missing_pin_note = fields.Text(readonly=True, copy=False)
    directions_url = fields.Char(string="Directions", compute="_compute_share")
    share_text = fields.Text(
        string="Run sheet", compute="_compute_share",
        help="Copy and forward to the Faizy. Nothing is sent automatically.",
    )

    _worker_date_unique = models.Constraint(
        "UNIQUE(worker_id, date)", "This Faizy already has a route for that day."
    )

    @api.depends("worker_id.name", "date")
    def _compute_name(self):
        for route in self:
            route.name = "%s · %s" % (route.worker_id.name or "", route.date or "")

    @api.constrains("start_time")
    def _check_start_time(self):
        for route in self:
            if not 0 <= route.start_time < 24:
                raise ValidationError(self.env._("Leaving time must be between 0 and 24."))

    @api.onchange("worker_id")
    def _onchange_worker_id(self):
        if self.worker_id and self.worker_id._has_pin() and not self._has_pin():
            self.latitude, self.longitude = self.worker_id.latitude, self.worker_id.longitude

    # ── numbers ─────────────────────────────────────────────────────────
    def _settings(self):
        params = self.env["ir.config_parameter"].sudo()

        def number(key, default, low, high):
            try:
                value = float(params.get_param(key, default))
            except (TypeError, ValueError):
                return default
            return value if low <= value <= high else default

        return {
            "factor": number("faizy.route_road_factor", 1.4, 1.0, 3.0),
            "speed": number("faizy.route_speed_kmh", 20.0, 5.0, 80.0),
            "stop": number("faizy.route_stop_minutes", 10.0, 0.0, 120.0),
        }

    @api.depends("stop_ids.leg_km", "stop_ids.leg_minutes")
    def _compute_totals(self):
        for route in self:
            route.stop_count = len(route.stop_ids)
            route.total_km = sum(route.stop_ids.mapped("leg_km"))
            route.total_minutes = sum(route.stop_ids.mapped("leg_minutes"))

    def _start_point(self):
        self.ensure_one()
        return (self.latitude, self.longitude) if self._has_pin() else None

    def _recompute_legs(self):
        """Distance, travel time and arrival for each stop, in sequence order."""
        for route in self:
            cfg = route._settings()
            here = route._start_point()
            tz = pytz.timezone("Asia/Karachi")
            hours = int(route.start_time)
            minutes = int(round((route.start_time - hours) * 60))
            clock = tz.localize(datetime.combine(route.date, time(hours, min(minutes, 59))))
            for stop in route.stop_ids.sorted(lambda s: (s.sequence, s.id)):
                point = (stop.latitude, stop.longitude)
                km = haversine_km(here, point) * cfg["factor"] if here else 0.0
                travel = km / cfg["speed"] * 60
                clock += timedelta(minutes=travel)
                stop.write({
                    "leg_km": km,
                    "leg_minutes": int(round(travel + cfg["stop"])),
                    "eta": clock.astimezone(pytz.utc).replace(tzinfo=None),
                })
                clock += timedelta(minutes=cfg["stop"])
                here = point

    @api.depends("stop_ids.sequence", "stop_ids.latitude", "stop_ids.longitude", "latitude", "longitude")
    def _compute_share(self):
        tz = pytz.timezone("Asia/Karachi")
        for route in self:
            stops = route.stop_ids.sorted(lambda s: (s.sequence, s.id))
            points = [(s.latitude, s.longitude) for s in stops]
            start = route._start_point()
            if start:
                points.insert(0, start)
            links = []
            index = 0
            while len(points) - index >= 2:
                chunk = points[index:index + POINTS_PER_LINK]
                url = "https://www.google.com/maps/dir/?api=1&origin=%.6f,%.6f&destination=%.6f,%.6f" % (
                    chunk[0] + chunk[-1])
                if len(chunk) > 2:
                    url += "&waypoints=" + quote("|".join("%.6f,%.6f" % p for p in chunk[1:-1]))
                links.append(url + "&travelmode=driving")
                index += len(chunk) - 1
            route.directions_url = links[0] if links else False
            if not stops:
                route.share_text = False
                continue
            lines = ["%s — %s" % (route.worker_id.name or "", route.date or "")]
            for number, stop in enumerate(stops, 1):
                eta = pytz.utc.localize(stop.eta).astimezone(tz).strftime("%H:%M") if stop.eta else "--:--"
                lines.append("%d. %s  %s — %s" % (
                    number, eta, dict(stop._fields["kind"].selection)[stop.kind], stop.name or ""))
            lines.append("Estimated %.1f km, about %d min" % (route.total_km, route.total_minutes))
            lines += ["Map %d: %s" % (n, link) for n, link in enumerate(links, 1)]
            route.share_text = "\n".join(lines)

    # ── actions ─────────────────────────────────────────────────────────
    def _day_bounds_utc(self):
        self.ensure_one()
        tz = pytz.timezone("Asia/Karachi")
        begin = tz.localize(datetime.combine(self.date, time.min))
        return (
            begin.astimezone(pytz.utc).replace(tzinfo=None),
            (begin + timedelta(days=1)).astimezone(pytz.utc).replace(tzinfo=None),
        )

    def action_load_orders(self):
        """Pull this Faizy's open orders for the day: those scheduled that day
        (Karachi time) and those assigned with no date yet."""
        for route in self:
            begin, end = route._day_bounds_utc()
            orders = self.env["faizy.order"].search([
                ("worker_id", "=", route.worker_id.id),
                ("state", "in", ("assigned", "scheduled", "in_progress")),
                "|", ("scheduled_date", "=", False),
                "&", ("scheduled_date", ">=", begin), ("scheduled_date", "<", end),
            ], order="priority desc, scheduled_date, id")
            have = set(route.stop_ids.mapped("order_id").ids)
            sequence = max(route.stop_ids.mapped("sequence") or [0])
            missing, new = [], []
            for order in orders:
                if order.id in have:
                    continue
                if not order._has_pin():
                    missing.append("%s — %s" % (order.name, order.title))
                    continue
                if order.pickup_latitude or order.pickup_longitude:
                    sequence += 10
                    new.append({
                        "route_id": route.id, "order_id": order.id, "kind": "pickup",
                        "sequence": sequence, "name": order.pickup_name or order.title,
                        "latitude": order.pickup_latitude, "longitude": order.pickup_longitude,
                    })
                sequence += 10
                new.append({
                    "route_id": route.id, "order_id": order.id,
                    "kind": "drop" if (order.pickup_latitude or order.pickup_longitude) else "visit",
                    "sequence": sequence, "name": "%s — %s" % (order.name, order.title),
                    "latitude": order.latitude, "longitude": order.longitude,
                })
            if len(route.stop_ids) + len(new) > MAX_STOPS:
                raise UserError(self.env._("A route holds at most %s stops.", MAX_STOPS))
            self.env["faizy.route.stop"].create(new)
            route.missing_pin_note = "\n".join(missing) or False
            route._recompute_legs()
        return True

    def action_optimise(self):
        for route in self:
            stops = route.stop_ids.sorted(lambda s: (s.sequence, s.id))
            if not stops:
                raise UserError(self.env._("Load the day's orders first."))
            points = [(s.latitude, s.longitude) for s in stops]
            pickup_at = {s.order_id.id: i for i, s in enumerate(stops) if s.kind == "pickup"}
            after = {
                i: pickup_at[s.order_id.id]
                for i, s in enumerate(stops)
                if s.kind == "drop" and s.order_id.id in pickup_at
            }
            urgent = {i for i, s in enumerate(stops) if s.order_id.priority == "1"}
            start = route._start_point()
            factor = route._settings()["factor"]
            before = path_km(points, list(range(len(points))), start) * factor
            order = plan_order(points, after=after, start=start, first=urgent)
            for position, index in enumerate(order, 1):
                stops[index].with_context(faizy_route_legs=True).sequence = position * 10
            route._recompute_legs()
            route.saved_km = max(before - route.total_km, 0.0)
            route.state = "planned"
        return True

    def action_done(self):
        self.write({"state": "done"})

    def action_draft(self):
        self.write({"state": "draft"})


class FaizyRouteStop(models.Model):
    _name = "faizy.route.stop"
    _description = "Faizy Route Stop"
    _order = "sequence, id"

    route_id = fields.Many2one("faizy.route", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=10)
    order_id = fields.Many2one("faizy.order", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(
        [("pickup", "Pick up"), ("drop", "Deliver"), ("visit", "Visit")],
        required=True, default="visit",
    )
    name = fields.Char(string="Stop")
    latitude = fields.Float(digits=(10, 7), required=True)
    longitude = fields.Float(digits=(10, 7), required=True)
    priority = fields.Selection(related="order_id.priority")
    leg_km = fields.Float(string="Km from previous", digits=(8, 1), readonly=True)
    leg_minutes = fields.Integer(string="Minutes", readonly=True, help="Travel plus time at the stop.")
    eta = fields.Datetime(string="Arrives about", readonly=True)
    map_url = fields.Char(string="Map", compute="_compute_map_url")

    @api.depends("latitude", "longitude")
    def _compute_map_url(self):
        for stop in self:
            stop.map_url = "https://www.google.com/maps?q=%.7f,%.7f" % (stop.latitude, stop.longitude)

    @api.constrains("latitude", "longitude")
    def _check_pin(self):
        for stop in self:
            if not (-90 <= stop.latitude <= 90 and -180 <= stop.longitude <= 180):
                raise ValidationError(self.env._("That map pin is not a real place."))

    def write(self, vals):
        result = super().write(vals)
        # A stop dragged by hand, or a corrected pin, changes every later leg.
        if {"sequence", "latitude", "longitude"} & set(vals) and not self.env.context.get("faizy_route_legs"):
            self.mapped("route_id").with_context(faizy_route_legs=True)._recompute_legs()
        return result

    def unlink(self):
        routes = self.mapped("route_id")
        result = super().unlink()
        routes.exists().with_context(faizy_route_legs=True)._recompute_legs()
        return result
