import json
import re

from odoo.tests import tagged
from odoo.tests.common import HttpCase

from odoo.addons.faizy_website.controllers.main import FaizyWebsite


@tagged("post_install", "-at_install", "faizy")
class TestPublicPlacesOsm(HttpCase):
    """Imported places on the website: by type, by area, marked for what they are (decision §61)."""

    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param("faizy.service_cities", "Karachi")
        bakery = self.env["faizy.service"].search([("code", "=", "food_bakery")], limit=1)
        Place = self.env["faizy.place"]
        self.pick = Place.create({
            "name": "SYNTHETIC Team Bakery", "service_id": bakery.id, "area": "Synthabad", "city": "Karachi",
            "speciality": "Plain cake"})
        self.osm = Place.create({
            "name": "SYNTHETIC Map <Bakery>", "service_id": bakery.id, "area": "Synthabad", "city": "Karachi",
            "source": "osm", "osm_ref": "node/77001", "category": "bakery", "kind": "Bakery",
            "address": "12 Synth Road", "opening_hours": "Mo-Su 08:00-22:00", "phone": "+92 21 1111111",
            "website": "https://synthetic.example", "latitude": 24.9, "longitude": 67.1})
        self.thin = Place.create({
            "name": "SYNTHETIC Thin Shop", "service_id": bakery.id, "city": "Karachi",
            "source": "osm", "osm_ref": "node/77002", "category": "bakery", "kind": "Bakery"})
        self.osm_url = FaizyWebsite._place_slug(self.env, self.osm)
        self.osm_url = "/places/%d/%s" % (self.osm.id, self.osm_url)

    def test_front_page_shows_picks_and_links_to_types_and_areas(self):
        text = self.url_open("/places").text
        self.assertIn("SYNTHETIC Team Bakery", text)
        self.assertNotIn("SYNTHETIC Map", text, "imported places are reached by type, area or search")
        self.assertIn('href="/places/c/bakery"', text)
        self.assertIn('href="/places/a/synthabad"', text)
        self.assertIn("OpenStreetMap contributors", text)

    def test_type_page_lists_both_with_the_team_pick_first(self):
        page = self.url_open("/places/c/bakery")
        self.assertEqual(page.status_code, 200)
        text = page.text
        self.assertLess(text.index("SYNTHETIC Team Bakery"), text.index("SYNTHETIC Map"))
        self.assertIn("Faizy pick", text)
        self.assertIn("have not been checked by Faizy", text)
        self.assertEqual(self.url_open("/places/c/nonsense").status_code, 404)
        self.assertEqual(self.url_open("/places/c/bakery/page/999").status_code, 404)

    def test_area_page_lists_the_area(self):
        page = self.url_open("/places/a/synthabad")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Shops and food places in Synthabad", page.text)
        self.assertIn("SYNTHETIC Map", page.text)
        self.assertNotIn("SYNTHETIC Thin Shop", page.text)
        self.assertEqual(self.url_open("/places/a/no-such-area").status_code, 404)

    def test_search_reaches_imported_places_and_is_not_indexed(self):
        page = self.url_open("/places?q=synthetic+map")
        self.assertIn("SYNTHETIC Map", page.text)
        self.assertIn("noindex", page.headers.get("X-Robots-Tag", ""))

    def test_a_search_with_no_match_hands_the_search_to_whatsapp(self):
        number = self.env["faizy.whatsapp.message"].sudo().contact_number()
        text = self.url_open("/places?q=zzqqzz+halwa").text
        self.assertIn("Nothing matches", text)
        if number:
            self.assertIn("zzqqzz", text.split("Nothing matches")[1].split("</div>")[0])

    def test_imported_place_page_says_where_it_comes_from_and_hides_the_phone(self):
        page = self.url_open(self.osm_url)
        self.assertEqual(page.status_code, 200)
        for text in ("12 Synth Road", "as listed on OpenStreetMap", "has not been checked by Faizy",
                     "checks the shop and confirms the price", "https://synthetic.example"):
            self.assertIn(text, page.text)
        self.assertNotIn("1111111", page.text)
        self.assertNotIn("X-Robots-Tag", page.headers)

    def test_structured_data_is_valid_and_cannot_break_out_of_its_tag(self):
        text = self.url_open(self.osm_url).text
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)
        data = [json.loads(block) for block in blocks]
        business = next(d for d in data if d.get("@type") == "Bakery")
        self.assertEqual(business["name"], "SYNTHETIC Map <Bakery>")
        self.assertEqual(business["address"]["streetAddress"], "12 Synth Road")
        self.assertEqual(business["address"]["addressCountry"], "PK")
        self.assertIn("geo", business)
        self.assertNotIn("telephone", business)
        self.assertNotIn("aggregateRating", business)
        crumbs = next(d for d in data if d.get("@type") == "BreadcrumbList")
        self.assertEqual(len(crumbs["itemListElement"]), 3)
        self.assertNotIn("<Bakery>", text)

    def test_a_place_with_no_location_detail_is_kept_out_of_search_engines(self):
        thin_url = "/places/%d/%s" % (self.thin.id, FaizyWebsite._place_slug(self.env, self.thin))
        page = self.url_open(thin_url)
        self.assertEqual(page.status_code, 200)
        self.assertIn("noindex", page.headers.get("X-Robots-Tag", ""))
        locs = [row["loc"] for row in FaizyWebsite._sitemap_places(self.env, None, None)]
        self.assertNotIn(thin_url, locs)
        self.assertIn(self.osm_url, locs)
        self.assertIn("/places/c/bakery", locs)

    def test_the_app_list_stays_the_team_list(self):
        user = self.env["res.users"].create({
            "name": "SYNTHETIC Customer", "login": "synthetic-osm-customer", "password": "synthetic-osm-pass-1",
            "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])]})
        self.authenticate(user.login, "synthetic-osm-pass-1")
        text = self.url_open("/api/care/places").text
        self.assertIn("SYNTHETIC Team Bakery", text)
        self.assertNotIn("SYNTHETIC Map", text)
