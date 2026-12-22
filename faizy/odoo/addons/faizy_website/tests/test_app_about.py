import json

from odoo.addons.mail.tests.common import mail_new_test_user
from odoo.tests import tagged
from odoo.tests.common import HttpCase


@tagged("post_install", "-at_install", "faizy")
class TestAppAbout(HttpCase):
    """The optional profile: partial saves, a one-time reward, saved places and dates."""

    def setUp(self):
        super().setUp()
        self.env["ir.config_parameter"].sudo().set_param("faizy.service_cities", False)
        self.cust = mail_new_test_user(
            self.env, login="about.cust@example.com", name="SYNTHETIC About", groups="base.group_portal")
        self.cust.partner_id.is_faizy_customer = True
        self.other = mail_new_test_user(
            self.env, login="about.other@example.com", name="SYNTHETIC Other", groups="base.group_portal")
        self.authenticate("about.cust@example.com", "about.cust@example.com")

    def _post(self, url, **body):
        response = self.url_open(url, data=json.dumps(body), headers={"Content-Type": "application/json"})
        return response.status_code, json.loads(response.text)

    def _about(self):
        return json.loads(self.url_open("/api/care/about").text)

    def _ids(self, about, key, *codes):
        Option = self.env["faizy.profile.option"]
        return Option.search([("code", "in", ["%s_%s" % (key, c) for c in codes])]).ids

    def test_starts_empty_and_asks_nothing_sensitive(self):
        about = self._about()
        self.assertEqual(about["progress"], 0)
        self.assertFalse(about["rewarded"])
        self.assertGreaterEqual(len(about["interests"]), 6)
        text = json.dumps(about).lower()
        for word in ("religion", "sect", "income", "salary"):
            self.assertNotIn(word, text)

    def test_partial_answers_save_and_complete_profile_earns_credits_once(self):
        partner = self.cust.partner_id
        before = partner.faizy_free_activities
        status, data = self._post("/api/care/about", country_code="ae", city="Dubai")
        self.assertEqual((status, data["earned_credits"]), (200, 0))
        self.assertEqual(data["about"]["progress"], 20)
        self.assertEqual(partner.country_id.code, "AE")
        status, data = self._post(
            "/api/care/about", profession="business", has_property="yes",
            cares_for=self._ids(None, "cares_for", "parents"),
            interests=self._ids(None, "interest", "health", "remembrance") + [999999])
        self.assertEqual(status, 200, data)
        self.assertEqual(data["about"]["progress"], 100)
        self.assertEqual(data["earned_credits"], 2)
        self.assertEqual(partner.faizy_free_activities, before + 2)
        self.assertEqual(len(partner.faizy_interest_ids), 2, "an unknown answer id is dropped")
        names = [s["name"] for s in data["about"]["for_you"]]
        self.assertTrue(names, "interests lead to real services")
        self.assertTrue(set(names) <= set(self.env["faizy.service"].search([]).mapped("name")))
        # Saving again never pays twice.
        status, data = self._post("/api/care/about", city="Abu Dhabi")
        self.assertEqual(data["earned_credits"], 0)
        self.assertEqual(partner.faizy_free_activities, before + 2)

    def test_family_login_completes_profile_without_a_reward(self):
        owner = self.other.partner_id
        partner = self.cust.partner_id
        partner.faizy_household_id = owner
        before = (owner.faizy_free_activities, partner.faizy_free_activities)
        self.assertEqual(self._about()["reward_credits"], 0)
        status, data = self._post(
            "/api/care/about", country_code="AE", city="Dubai", profession="employee", has_property="no",
            cares_for=self._ids(None, "cares_for", "parents"), interests=self._ids(None, "interest", "health"))
        self.assertEqual((status, data["about"]["progress"], data["earned_credits"]), (200, 100, 0))
        self.assertEqual((owner.faizy_free_activities, partner.faizy_free_activities), before)

    def test_bad_answers_are_refused(self):
        status, data = self._post("/api/care/about", profession="astronaut", has_property="maybe", country_code="ZZ")
        self.assertEqual(status, 400)
        self.assertEqual(set(data["errors"]), {"profession", "has_property", "country_code"})

    def test_saved_place_with_a_pin_and_dates_belong_to_the_caller(self):
        status, data = self._post(
            "/api/care/about/places", kind="grave", name="SYNTHETIC Dada", locality="SYNTHETIC graveyard, block B",
            city="karachi", latitude=24.9, longitude=67.05, notes="Near the second gate")
        self.assertEqual(status, 200, data)
        place = self.env["faizy.customer.place"].browse(data["place"]["id"])
        self.assertEqual((place.partner_id, place.city, place.kind), (self.cust.partner_id, "Karachi", "grave"))
        self.assertAlmostEqual(place.latitude, 24.9)
        status, data = self._post("/api/care/about/places", kind="grave", name="SYNTHETIC", latitude=0, longitude=0)
        self.assertEqual((status, data["errors"]), (400, {"location": "invalid"}))
        status, data = self._post("/api/care/about/dates", kind="remembrance", name="SYNTHETIC Dada", date="2019-03-14")
        self.assertEqual(status, 200, data)
        about = self._about()
        self.assertEqual(len(about["places"]), 1)
        self.assertEqual(about["dates"][0]["kind"], "remembrance")
        self.assertTrue(about["dates"][0]["next_date"])
        # Somebody else can neither see nor delete them.
        self.authenticate("about.other@example.com", "about.other@example.com")
        self.assertEqual(self._about()["places"], [])
        status, _data = self._post("/api/care/about/places/%s/delete" % place.id)
        self.assertEqual(status, 404)
        self.assertTrue(place.exists())

    def _member(self, partner, name="SYNTHETIC Ammi"):
        return self.env["faizy.family.member"].create(
            {"partner_id": partner.id, "name": name, "relationship": "mother", "city": "Karachi"})

    def test_an_occasion_can_belong_to_a_family_member(self):
        member = self._member(self.cust.partner_id)
        status, data = self._post(
            "/api/care/about/dates", kind="birthday", date="2000-02-29", family_member_id=member.id)
        self.assertEqual(status, 200, data)
        row = data["date"]
        self.assertEqual((row["name"], row["family_member"], row["can_remove"]), (member.name, member.name, True))
        self.assertTrue(0 <= row["days_away"] <= 366)
        gift = self.env.ref("faizy_core.service_gift")
        self.assertEqual(row["arrange"], {"id": gift.id, "name": gift.name})
        gift.active = False
        self.assertIsNone(json.loads(self.url_open("/api/care/dates").text)["dates"][0]["arrange"])
        gift.active = True
        listed = json.loads(self.url_open("/api/care/dates").text)
        self.assertEqual([d["id"] for d in listed["dates"]], [row["id"]])
        self.assertEqual(listed["max"], 20)
        # Somebody else's family member is refused, and nothing is saved.
        stranger = self._member(self.other.partner_id, "SYNTHETIC Stranger")
        status, data = self._post(
            "/api/care/about/dates", kind="birthday", name="x", date="2000-05-01", family_member_id=stranger.id)
        self.assertEqual((status, data["errors"]), (400, {"family_member_id": "invalid"}))
        self.assertEqual(len(json.loads(self.url_open("/api/care/dates").text)["dates"]), 1)
        # Removing the family member keeps the occasion, with its name.
        member.unlink()
        self.assertEqual(json.loads(self.url_open("/api/care/dates").text)["dates"][0]["family_member"], None)

    def test_occasions_are_shared_by_the_family_and_nobody_else(self):
        owner = self.cust.partner_id
        status, mine = self._post("/api/care/about/dates", kind="anniversary", name="SYNTHETIC ours", date="2010-06-12")
        self.assertEqual(status, 200, mine)
        # A stranger sees nothing and cannot remove it.
        self.authenticate("about.other@example.com", "about.other@example.com")
        self.assertEqual(json.loads(self.url_open("/api/care/dates").text)["dates"], [])
        status, _data = self._post("/api/care/about/dates/%s/delete" % mine["id"])
        self.assertEqual(status, 404)
        # Once that person is a login of the family, they see it but cannot remove it.
        self.other.partner_id.faizy_household_id = owner
        rows = json.loads(self.url_open("/api/care/dates").text)["dates"]
        self.assertEqual([(d["id"], d["can_remove"]) for d in rows], [(mine["id"], False)])
        status, data = self._post("/api/care/about/dates/%s/delete" % mine["id"])
        self.assertEqual((status, data["error"]), (403, "date_not_yours"))
        # They can add for the family's own member, and remove what they added.
        member = self._member(owner)
        status, theirs = self._post(
            "/api/care/about/dates", kind="birthday", date="1990-01-05", family_member_id=member.id)
        self.assertEqual(status, 200, theirs)
        self.assertTrue(theirs["date"]["can_remove"])
        # The owner sees both and may remove either.
        self.authenticate("about.cust@example.com", "about.cust@example.com")
        rows = json.loads(self.url_open("/api/care/dates").text)["dates"]
        self.assertEqual({d["id"] for d in rows}, {mine["id"], theirs["id"]})
        self.assertTrue(all(d["can_remove"] for d in rows))
        status, _data = self._post("/api/care/about/dates/%s/delete" % theirs["id"])
        self.assertEqual(status, 200)

    def test_home_shows_progress_and_the_grave_visit_service_exists(self):
        home = json.loads(self.url_open("/api/care/home").text)
        self.assertEqual(home["profile"], {"progress": 0, "rewarded": False, "reward_credits": 2})
        service = self.env.ref("faizy_core.service_grave_visit")
        self.assertTrue(service.active)
        self.assertFalse(service.price_unit)
