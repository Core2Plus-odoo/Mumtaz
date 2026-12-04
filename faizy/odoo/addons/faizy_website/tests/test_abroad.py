import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from odoo.tests import tagged
from odoo.tests.common import HttpCase

from odoo.addons.faizy_website.controllers.abroad import BY_SLUG, COUNTRIES, FaizyAbroad, time_facts


@tagged("post_install", "-at_install", "faizy")
class TestAbroadPages(HttpCase):
    """Landing pages for Pakistanis living abroad (decision §63)."""

    def test_the_clock_is_worked_out_not_typed_in(self):
        winter = datetime(2026, 12, 4, 15, 0, tzinfo=ZoneInfo("Asia/Karachi"))
        summer = datetime(2026, 7, 1, 15, 0, tzinfo=ZoneInfo("Asia/Karachi"))
        self.assertEqual(time_facts(BY_SLUG["uae"], winter)["difference"], "1 hour behind Karachi")
        self.assertEqual(time_facts(BY_SLUG["uk"], winter)["difference"], "5 hours behind Karachi")
        self.assertEqual(time_facts(BY_SLUG["uk"], summer)["difference"], "4 hours behind Karachi")
        usa = time_facts(BY_SLUG["usa"], winter)
        self.assertEqual((usa["opens"], usa["closes"]), ("midnight", "11 am"))
        sydney = time_facts(BY_SLUG["australia"], winter)
        self.assertEqual(sydney["difference"], "6 hours ahead of Karachi")
        self.assertEqual((sydney["opens"], sydney["closes"]), ("4 pm", "3 am the next day"))

    def test_every_country_page_opens_and_says_what_is_true(self):
        for country in COUNTRIES:
            page = self.url_open("/from/%s" % country["slug"])
            self.assertEqual(page.status_code, 200, country["slug"])
            self.assertIn("family in Karachi from %s" % country["place"], page.text)
            self.assertIn("%s is" % country["city"], page.text)
            self.assertIn("receipt and a photo", page.text)
        self.assertEqual(self.url_open("/from/atlantis").status_code, 404)

    def test_nothing_is_promised_that_faizy_does_not_do(self):
        text = self.url_open("/from/uae").text.lower().split("<main>")[1].split("</main>")[0]
        for word in ("guarantee", "same day", "24/7", "pay by card", "aed", "pkr", "review", "rating"):
            self.assertNotIn(word, text, word)

    def test_structured_data_matches_the_questions_on_the_page(self):
        text = self.url_open("/from/uk").text
        blocks = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S)]
        faq = next(b for b in blocks if b.get("@type") == "FAQPage")
        self.assertEqual(len(faq["mainEntity"]), len(FaizyAbroad._abroad_faq("the UK")))
        for entry in faq["mainEntity"]:
            self.assertIn(entry["name"], text)
        self.assertTrue(any(b.get("@type") == "BreadcrumbList" for b in blocks))

    def test_hub_links_every_country_and_all_are_in_the_sitemap(self):
        hub = self.url_open("/from")
        self.assertEqual(hub.status_code, 200)
        locs = [row["loc"] for row in FaizyAbroad._sitemap_abroad(self.env, None, None)]
        for country in COUNTRIES:
            self.assertIn('href="/from/%s"' % country["slug"], hub.text)
            self.assertIn("/from/%s" % country["slug"], locs)
