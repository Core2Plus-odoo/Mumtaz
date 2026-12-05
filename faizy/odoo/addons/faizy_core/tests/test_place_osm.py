from unittest.mock import patch

import requests

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

SAMPLE = [
    {"type": "node", "id": 900001, "lat": 24.8138, "lon": 67.0300,
     "tags": {"place": "suburb", "name": "SYNTH Clifton"}},
    {"type": "node", "id": 900002, "lat": 24.9200, "lon": 67.0900,
     "tags": {"place": "suburb", "name": "SYNTH Gulshan"}},
    {"type": "node", "id": 1, "lat": 24.8140, "lon": 67.0310, "tags": {
        "name": "SYNTH Bakers", "shop": "bakery", "opening_hours": "Mo-Su 08:00-23:00",
        "phone": "+92 21 0000000", "website": "https://synth.example", "addr:street": "Sunset Lane"}},
    {"type": "way", "id": 2, "center": {"lat": 24.9210, "lon": 67.0910}, "tags": {
        "name": "SYNTH Grill", "amenity": "restaurant", "cuisine": "pakistani;bbq", "website": "javascript:alert(1)"}},
    {"type": "node", "id": 3, "lat": 24.8141, "lon": 67.0311, "tags": {"shop": "bakery"}},
    {"type": "node", "id": 4, "lat": 24.8142, "lon": 67.0312, "tags": {"name": "SYNTH Tyres", "shop": "tyres"}},
    {"type": "node", "id": 5, "lat": 24.8143, "lon": 67.0313, "tags": {"name": "SYNTH Bakers", "shop": "bakery"}},
    {"type": "node", "id": 6, "lat": 25.4000, "lon": 67.9000,
     "tags": {"name": "SYNTH Far Chemist", "amenity": "pharmacy"}},
]


@tagged("post_install", "-at_install", "faizy")
class TestPlaceOsmImport(TransactionCase):
    """Importing the city's shops from OpenStreetMap (decision §61)."""

    def setUp(self):
        super().setUp()
        self.Place = self.env["faizy.place"]
        patcher = patch.object(type(self.Place), "_osm_fetch", lambda self, city: SAMPLE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _synth(self):
        return self.Place.with_context(active_test=False).search([("name", "like", "SYNTH")])

    def test_usable_places_come_in_with_their_area_and_type(self):
        result = self.Place._osm_import("Karachi")
        self.assertEqual(result["created"], 3)
        bakers = self.Place.search([("osm_ref", "=", "node/1")])
        self.assertEqual(
            (bakers.source, bakers.category, bakers.kind, bakers.area, bakers.address, bakers.service_id.code),
            ("osm", "bakery", "Bakery", "SYNTH Clifton", "Sunset Lane", "food_bakery"))
        self.assertEqual(bakers.website, "https://synth.example")
        self.assertTrue(bakers._has_pin())
        grill = self.Place.search([("osm_ref", "=", "way/2")])
        self.assertEqual((grill.area, grill.cuisine, grill.category), ("SYNTH Gulshan", "Pakistani, Bbq", "restaurant"))
        self.assertFalse(grill.website, "only http links are kept")
        self.assertFalse(self.Place.search([("osm_ref", "=", "node/6")]).area, "no area is guessed from far away")

    def test_unnamed_unknown_and_duplicate_places_are_left_out(self):
        self.Place._osm_import("Karachi")
        names = self._synth().mapped("name")
        self.assertNotIn("SYNTH Tyres", names)
        self.assertEqual(names.count("SYNTH Bakers"), 1)
        self.assertFalse(self.Place.search([("osm_ref", "in", ("node/3", "node/5"))]))

    def test_a_second_run_refreshes_and_never_touches_what_the_team_took_over(self):
        self.Place._osm_import("Karachi")
        bakers = self.Place.search([("osm_ref", "=", "node/1")])
        grill = self.Place.search([("osm_ref", "=", "way/2")])
        bakers.write({"source": "team", "opening_hours": "Daily 9 am to 11 pm"})
        grill.write({"opening_hours": "old", "published": False})
        result = self.Place._osm_import("Karachi")
        self.assertEqual(result["created"], 0)
        self.assertEqual(bakers.opening_hours, "Daily 9 am to 11 pm")
        self.assertFalse(grill.opening_hours)
        self.assertFalse(grill.published, "a place staff hid stays hidden")

    def test_a_place_the_team_already_listed_is_not_added_again(self):
        service = self.env["faizy.service"].search([("code", "=", "food_bakery")], limit=1)
        self.Place.create(
            {"name": "synth bakers", "area": "SYNTH Clifton", "city": "Karachi", "service_id": service.id})
        self.Place._osm_import("Karachi")
        self.assertFalse(self.Place.search([("osm_ref", "=", "node/1")]))

    def test_team_places_get_their_category_from_the_service(self):
        service = self.env["faizy.service"].search([("code", "=", "flowers")], limit=1)
        place = self.Place.create({"name": "SYNTH Petals", "city": "Karachi", "service_id": service.id})
        self.assertEqual((place.source, place.category), ("team", "flowers"))

    def test_only_a_manager_can_run_it(self):
        user = self.env["res.users"].create({
            "name": "SYNTH Ops", "login": "synth-ops-osm",
            "group_ids": [(6, 0, [self.env.ref("faizy_core.group_faizy_ops").id])]})
        with self.assertRaises(UserError):
            self.Place.with_user(user).action_osm_import()


@tagged("post_install", "-at_install", "faizy")
class TestPlaceOsmFetch(TransactionCase):
    def test_a_failed_download_changes_nothing_and_says_so(self):
        before = self.env["faizy.place"].search_count([])
        with patch("odoo.addons.faizy_core.models.faizy_place_osm.requests.post",
                   side_effect=requests.ConnectionError("down")):
            with self.assertRaises(UserError):
                self.env["faizy.place"]._osm_import("Karachi")
        self.assertEqual(self.env["faizy.place"].search_count([]), before)

    def test_the_query_asks_for_named_places_inside_the_city_box(self):
        query = self.env["faizy.place"]._osm_query("1,2,3,4")
        for part in ('["shop"~"^(', "bakery", '["name"](1,2,3,4)', "out center tags", '"place"~"^(suburb'):
            self.assertIn(part, query)

    def test_area_centres_are_asked_for_with_their_coordinates(self):
        """Decision §68: "out tags" returns no coordinates, so no area could be matched."""
        query = self.env["faizy.place"]._osm_query("1,2,3,4")
        self.assertTrue(query.endswith('["name"](1,2,3,4);out body;'), query[-60:])

    def test_two_branches_moving_into_one_area_do_not_collide(self):
        Place = self.env["faizy.place"]
        service = self.env["faizy.service"].search([("code", "=", "food_bakery")], limit=1)
        common = {"name": "SYNTH Bakers", "city": "Karachi", "source": "osm", "service_id": service.id}
        first = Place.create(dict(common, area="SYNTH Old One", osm_ref="node/1"))
        second = Place.create(dict(common, area="SYNTH Old Two", osm_ref="node/5"))
        with patch.object(type(Place), "_osm_fetch", lambda self, city: SAMPLE):
            Place._osm_import("Karachi")
        self.assertEqual(first.area, "SYNTH Clifton")
        self.assertEqual(second.area, "SYNTH Old Two", "the second branch keeps what it had")

    def test_a_centre_beyond_reach_gives_no_area(self):
        Place = self.env["faizy.place"]
        far = [dict(SAMPLE[0], lat=24.8400), SAMPLE[2]]  # about 3 km from the bakery
        with patch.object(type(Place), "_osm_fetch", lambda self, city: far):
            Place._osm_import("Karachi")
        self.assertFalse(Place.search([("osm_ref", "=", "node/1")]).area)
