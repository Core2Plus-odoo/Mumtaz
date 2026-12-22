import json
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from markupsafe import Markup

from odoo import http
from odoo.http import request

from .main import FaizyWebsite

KARACHI = ZoneInfo("Asia/Karachi")
# The hours the Faizy team messages customers, Karachi time.
TEAM_OPENS, TEAM_CLOSES = time(10, 0), time(21, 0)

# One page per country Pakistanis live in. `place` reads after "from" and "in";
# `city` is the reference city for the clock, named on the page.
COUNTRIES = [
    {"slug": "uae", "name": "United Arab Emirates", "place": "the UAE", "city": "Dubai", "tz": "Asia/Dubai"},
    {"slug": "saudi-arabia", "name": "Saudi Arabia", "place": "Saudi Arabia", "city": "Riyadh", "tz": "Asia/Riyadh"},
    {"slug": "qatar", "name": "Qatar", "place": "Qatar", "city": "Doha", "tz": "Asia/Qatar"},
    {"slug": "kuwait", "name": "Kuwait", "place": "Kuwait", "city": "Kuwait City", "tz": "Asia/Kuwait"},
    {"slug": "oman", "name": "Oman", "place": "Oman", "city": "Muscat", "tz": "Asia/Muscat"},
    {"slug": "bahrain", "name": "Bahrain", "place": "Bahrain", "city": "Manama", "tz": "Asia/Bahrain"},
    {"slug": "uk", "name": "United Kingdom", "place": "the UK", "city": "London", "tz": "Europe/London"},
    {"slug": "usa", "name": "United States", "place": "the USA", "city": "New York", "tz": "America/New_York"},
    {"slug": "canada", "name": "Canada", "place": "Canada", "city": "Toronto", "tz": "America/Toronto"},
    {"slug": "australia", "name": "Australia", "place": "Australia", "city": "Sydney", "tz": "Australia/Sydney"},
    {"slug": "germany", "name": "Germany", "place": "Germany", "city": "Berlin", "tz": "Europe/Berlin"},
]
BY_SLUG = {c["slug"]: c for c in COUNTRIES}


def _clock(moment):
    """9 pm, 10:30 am."""
    text = moment.strftime("%I:%M %p").lstrip("0").lower().replace(":00", "")
    return {"12 am": "midnight", "12 pm": "noon"}.get(text, text)


def _hours_text(hours):
    if hours == int(hours):
        return "%d hour%s" % (hours, "" if hours == 1 else "s")
    return "%s hours" % ("%.1f" % hours).rstrip("0").rstrip(".")


def time_facts(country, now=None):
    """How the country's clock sits against Karachi today: computed, so it
    stays right across daylight-saving changes."""
    now = now or datetime.now(KARACHI)
    local_zone = ZoneInfo(country["tz"])
    gap = (now.utcoffset() - now.astimezone(local_zone).utcoffset()) / timedelta(hours=1)
    if gap > 0:
        difference = "%s behind Karachi" % _hours_text(gap)
    elif gap < 0:
        difference = "%s ahead of Karachi" % _hours_text(-gap)
    else:
        difference = "the same time as Karachi"
    opens = datetime.combine(now.date(), TEAM_OPENS, KARACHI).astimezone(local_zone)
    closes = datetime.combine(now.date(), TEAM_CLOSES, KARACHI).astimezone(local_zone)
    next_day = closes.date() > opens.date()
    return {
        "difference": difference,
        "opens": _clock(opens),
        "closes": _clock(closes) + (" the next day" if next_day else ""),
        "karachi_now": _clock(now),
        "local_now": _clock(now.astimezone(local_zone)),
    }


class FaizyAbroad(FaizyWebsite):
    """Landing pages for Pakistanis living abroad (decision §63).

    One per country, saying only what is true for everyone plus the one thing
    that really differs by country: the clock.
    """

    ABROAD_OPENER = "Assalam o Alaikum! I live in %s and want help for my family in Karachi."

    @staticmethod
    def _abroad_faq(place):
        """Asked by people abroad. The page and its structured data both read
        this list, so they cannot drift apart."""
        return [
            ("Do I need to be in Pakistan to use Faizy?",
             "No. You ask from %s, and a Faizy does the job in person in Karachi." % place),
            ("Which city does Faizy work in?",
             "Karachi. If your family lives elsewhere in Pakistan, message us and we will tell you honestly "
             "whether we can help."),
            ("How do I know the job was done?",
             "You get the receipt and a photo for every job."),
            ("How much does it cost?",
             "Plans are on the Plans page. For each job, the Faizy team confirms the price with you on WhatsApp "
             "before anything is bought."),
            ("Does Faizy do repairs?",
             "For repairs and skilled work, Faizy arranges a verified expert and supervises the job."),
        ]

    def _abroad_ld(self, country, faq):
        base = request.httprequest.url_root.rstrip("/")
        blocks = [
            {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Living abroad", "item": base + "/from"},
                {"@type": "ListItem", "position": 2, "name": country["name"],
                 "item": "%s/from/%s" % (base, country["slug"])},
            ]},
            {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": question,
                 "acceptedAnswer": {"@type": "Answer", "text": answer}}
                for question, answer in faq
            ]},
        ]
        return [Markup(json.dumps(block, ensure_ascii=False).replace("<", "\\u003c")) for block in blocks]

    def _sitemap_abroad(env, rule, qs):  # noqa: N805 - Odoo calls it as a plain function
        for country in COUNTRIES:
            loc = "/from/%s" % country["slug"]
            if not qs or qs.lower() in loc:
                yield {"loc": loc}

    def _abroad_values(self):
        env = request.env
        categories = env["faizy.service.category"].sudo().search([], order="sequence").filtered(
            lambda c: any(s.active for s in c.service_ids))
        return {
            "countries": COUNTRIES, "service_categories": categories,
            "categories": self._place_categories(env), "looks": self.PLACE_LOOKS, "current": None,
            "place_total": env["faizy.place"].sudo().search_count(self._places_domain(env)),
        }

    @http.route("/from", type="http", auth="public", website=True, sitemap=True)
    def faizy_abroad(self, **kw):
        values = self._abroad_values()
        values["whatsapp_url"] = self._whatsapp_url(self.WHATSAPP_OPENER)
        return request.render("faizy_website.abroad", values)

    @http.route("/from/<string:slug>", type="http", auth="public", website=True, sitemap=_sitemap_abroad)
    def faizy_abroad_country(self, slug, **kw):
        country = BY_SLUG.get(slug)
        if not country:
            raise request.not_found()
        values = self._abroad_values()
        faq = self._abroad_faq(country["place"])
        values.update(
            country=country, clock=time_facts(country), faq=faq, ld_blocks=self._abroad_ld(country, faq),
            whatsapp_url=self._whatsapp_url(self.ABROAD_OPENER % country["place"]),
            others=[c for c in COUNTRIES if c is not country],
        )
        return request.render("faizy_website.abroad_country", values)
