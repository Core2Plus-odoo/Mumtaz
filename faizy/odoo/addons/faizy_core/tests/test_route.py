from itertools import permutations

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.faizy_core.models.faizy_route import haversine_km, path_km, plan_order

# Real Karachi points, roughly south to north.
CLIFTON = (24.8138, 67.0300)
SADDAR = (24.8600, 67.0280)
BURNS_ROAD = (24.8568, 67.0164)
PECHS = (24.8686, 67.0577)
GULSHAN = (24.9204, 67.0920)
NORTH_NAZIMABAD = (24.9371, 67.0409)


@tagged("post_install", "-at_install", "faizy")
class TestRoutePlanner(TransactionCase):

    def test_distance_is_sane(self):
        # Clifton to North Nazimabad is about 13.7 km in a straight line.
        self.assertAlmostEqual(haversine_km(CLIFTON, NORTH_NAZIMABAD), 13.75, delta=0.3)
        self.assertEqual(haversine_km(SADDAR, SADDAR), 0)

    def test_matches_the_best_possible_order(self):
        points = [GULSHAN, CLIFTON, NORTH_NAZIMABAD, SADDAR, PECHS, BURNS_ROAD]
        order = plan_order(points, start=CLIFTON)
        best = min(path_km(points, list(p), CLIFTON) for p in permutations(range(len(points))))
        self.assertEqual(sorted(order), list(range(len(points))))
        self.assertAlmostEqual(path_km(points, order, CLIFTON), best, places=6)

    def test_pickup_always_before_its_drop(self):
        # Drop (Clifton) is right at the start; its pickup is far north.
        points = [CLIFTON, NORTH_NAZIMABAD, SADDAR, GULSHAN]
        order = plan_order(points, after={0: 1}, start=CLIFTON)
        self.assertLess(order.index(1), order.index(0))
        feasible = [p for p in permutations(range(4)) if p.index(1) < p.index(0)]
        best = min(path_km(points, list(p), CLIFTON) for p in feasible)
        self.assertAlmostEqual(path_km(points, order, CLIFTON), best, places=6)

    def test_urgent_first_and_no_start(self):
        points = [SADDAR, BURNS_ROAD, GULSHAN, NORTH_NAZIMABAD]
        order = plan_order(points, start=CLIFTON, first={3})
        self.assertEqual(order[0], 3)
        self.assertEqual(sorted(plan_order(points)), [0, 1, 2, 3])
        self.assertEqual(plan_order([]), [])

    # ── on real records ────────────────────────────────────────────────
    def _order(self, title, pin, **extra):
        return self.env["faizy.order"].create(dict({
            "title": title, "partner_id": self.customer.id, "service_id": self.service.id,
            "worker_id": self.worker.id, "city": "Karachi", "state": "assigned",
            "latitude": pin[0] if pin else 0, "longitude": pin[1] if pin else 0,
        }, **extra))

    def test_route_end_to_end(self):
        env = self.env
        self.customer = env["res.partner"].create({"name": "SYNTHETIC Route Customer"})
        self.service = env["faizy.service"].create({"name": "SYNTHETIC errand", "code": "syn_route"})
        self.worker = env["faizy.worker"].create({
            "name": "SYNTHETIC Faizy", "phone": "+923000000000", "city": "Karachi",
            "state": "active", "latitude": CLIFTON[0], "longitude": CLIFTON[1],
        })
        far = self._order("Far visit", GULSHAN)
        near = self._order("Near visit", SADDAR)
        soup = self._order(
            "Soup for Ammi", PECHS, pickup_name="Soup shop",
            pickup_latitude=NORTH_NAZIMABAD[0], pickup_longitude=NORTH_NAZIMABAD[1],
        )
        urgent = self._order("Urgent medicine", BURNS_ROAD, priority="1")
        self._order("No pin", None)
        other = env["faizy.worker"].create({
            "name": "SYNTHETIC Other", "phone": "+923000000001", "city": "Karachi", "state": "active"})
        self._order("Someone else's", SADDAR, worker_id=other.id)
        self._order("Finished", SADDAR, state="completed")

        route = env["faizy.route"].create({
            "worker_id": self.worker.id, "date": fields.Date.context_today(self.worker),
            "latitude": CLIFTON[0], "longitude": CLIFTON[1],
        })
        with self.assertRaises(UserError):
            route.action_optimise()
        route.action_load_orders()
        self.assertEqual(set(route.stop_ids.mapped("order_id").ids), {far.id, near.id, soup.id, urgent.id})
        self.assertEqual(len(route.stop_ids), 5)
        self.assertIn("No pin", route.missing_pin_note)
        unordered_km = route.total_km
        route.action_load_orders()
        self.assertEqual(len(route.stop_ids), 5, "loading twice must not duplicate stops")

        route.action_optimise()
        stops = route.stop_ids.sorted("sequence")
        self.assertEqual(route.state, "planned")
        self.assertEqual(stops[0].order_id, urgent)
        kinds = [(s.order_id.id, s.kind) for s in stops]
        self.assertLess(kinds.index((soup.id, "pickup")), kinds.index((soup.id, "drop")))
        self.assertLessEqual(route.total_km, unordered_km + 1e-6)
        self.assertAlmostEqual(route.saved_km, unordered_km - route.total_km, places=3)
        self.assertEqual(stops[0].leg_km, round(stops[0].leg_km, 7))
        self.assertTrue(all(a.eta < b.eta for a, b in zip(stops, stops[1:])))
        self.assertGreater(route.total_minutes, 0)
        self.assertIn("google.com/maps/dir", route.directions_url)
        self.assertIn("waypoints=", route.directions_url)
        self.assertIn("Urgent medicine", route.share_text)

        # Dragging a stop by hand re-times the run.
        before = route.total_km
        stops[0].sequence = 999
        self.assertNotAlmostEqual(route.total_km, before, places=3)
        stops[-1].unlink()
        self.assertEqual(len(route.stop_ids), 4)
