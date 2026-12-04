from odoo.tests import tagged
from odoo.tests.common import HttpCase

from odoo.addons.faizy_website.controllers.main import FaizyWebsite


@tagged("post_install", "-at_install", "faizy")
class TestPublicPlaces(HttpCase):
    """The places directory is public, and shows only what a shopper needs (decision §60)."""

    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param("faizy.service_cities", "Karachi")
        service = self.env["faizy.service"].search([("active", "=", True)], limit=1)
        Place = self.env["faizy.place"]
        self.shown = Place.create({
            "name": "SYNTHETIC Nihari House", "service_id": service.id, "area": "Burns Road", "city": "Karachi",
            "speciality": "Nihari", "opening_hours": "Daily 6 pm to midnight",
            "phone": "+92 300 0000000", "contact_name": "SYNTHETIC Owner"})
        self.hidden = Place.create({
            "name": "SYNTHETIC Hidden Shop", "service_id": service.id, "city": "Karachi", "published": False})
        self.elsewhere = Place.create({
            "name": "SYNTHETIC Lahore Shop", "service_id": service.id, "city": "Lahore"})
        self.url = "/places/%d/synthetic-nihari-house-burns-road" % self.shown.id

    def test_the_list_is_open_to_everyone_and_lists_only_published_places_we_serve(self):
        page = self.url_open("/places")
        self.assertEqual(page.status_code, 200)
        self.assertIn("SYNTHETIC Nihari House", page.text)
        self.assertIn(self.url, page.text)
        self.assertNotIn("SYNTHETIC Hidden Shop", page.text)
        self.assertNotIn("SYNTHETIC Lahore Shop", page.text)

    def test_staff_only_details_never_reach_the_page(self):
        for url in ("/places", self.url):
            text = self.url_open(url).text
            self.assertNotIn("300 0000000", text, url)
            self.assertNotIn("SYNTHETIC Owner", text, url)

    def test_search_narrows_the_list(self):
        self.assertIn("SYNTHETIC Nihari House", self.url_open("/places?q=nihari+burns").text)
        missed = self.url_open("/places?q=zzzzqq").text
        self.assertNotIn("SYNTHETIC Nihari House", missed)
        self.assertIn("Nothing matches", missed)

    def test_a_place_has_one_address_and_says_what_it_is(self):
        page = self.url_open(self.url)
        self.assertEqual(page.status_code, 200)
        for text in ("SYNTHETIC Nihari House", "Burns Road", "Daily 6 pm to midnight", "not a Faizy partner"):
            self.assertIn(text, page.text)
        moved = self.url_open("/places/%d" % self.shown.id, allow_redirects=False)
        self.assertEqual(moved.status_code, 301)
        self.assertTrue(moved.headers["Location"].endswith(self.url))

    def test_no_ratings_reviews_or_prices_are_shown(self):
        # Only the page's own content: Odoo's page head lists currency codes for every page.
        text = self.url_open(self.url).text.lower().split("<main>")[1].split("</main>")[0]
        for word in ("review", "rating", "stars", "pkr", "rs."):
            self.assertNotIn(word, text, word)

    def test_hidden_and_unserved_places_are_not_found(self):
        for place in (self.hidden, self.elsewhere):
            self.assertEqual(self.url_open("/places/%d" % place.id).status_code, 404)

    def test_places_are_in_the_sitemap_and_the_menu(self):
        locs = [row["loc"] for row in FaizyWebsite._sitemap_places(self.env, None, None)]
        self.assertIn(self.url, locs)
        self.assertNotIn("/places/%d/synthetic-hidden-shop-karachi" % self.hidden.id, locs)
        website = self.env["website"].search([], limit=1)
        self.assertTrue(self.env["website.menu"].search_count(
            [("website_id", "=", website.id), ("url", "=", "/places")]))
