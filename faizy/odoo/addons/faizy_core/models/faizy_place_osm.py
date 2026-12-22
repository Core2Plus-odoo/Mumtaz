import logging
import math

import requests

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# What a place is, as the public directory groups it. Team places get theirs
# from the service they sit under; imported places from their map tags.
CATEGORIES = [
    ("restaurant", "Restaurants and food spots"),
    ("sweets", "Mithai and sweets"),
    ("bakery", "Bakeries and cakes"),
    ("nimco", "Nimco and dry fruits"),
    ("flowers", "Flower shops"),
    ("pharmacy", "Pharmacies"),
    ("grocery", "Grocery and daily needs"),
    ("shopping", "Shops and markets"),
]
SERVICE_CATEGORY = {
    "food_famous": "restaurant", "food_sweets": "sweets", "food_bakery": "bakery", "food_nimco": "nimco",
    "flowers": "flowers", "med": "pharmacy", "groc": "grocery", "eid": "grocery",
    "shopping": "shopping", "gift": "shopping",
}
# OpenStreetMap tag -> (category, Faizy service code, plain label).
OSM_KINDS = {
    ("amenity", "restaurant"): ("restaurant", "food_famous", "Restaurant"),
    ("amenity", "fast_food"): ("restaurant", "food_famous", "Fast food"),
    ("amenity", "cafe"): ("restaurant", "food_famous", "Cafe"),
    ("amenity", "ice_cream"): ("restaurant", "food_famous", "Ice cream"),
    ("shop", "confectionery"): ("sweets", "food_sweets", "Sweet shop"),
    ("shop", "bakery"): ("bakery", "food_bakery", "Bakery"),
    ("shop", "pastry"): ("bakery", "food_bakery", "Bakery"),
    ("shop", "nuts"): ("nimco", "food_nimco", "Dry fruit shop"),
    ("shop", "florist"): ("flowers", "flowers", "Flower shop"),
    ("amenity", "pharmacy"): ("pharmacy", "med", "Pharmacy"),
    ("shop", "chemist"): ("pharmacy", "med", "Pharmacy"),
    ("shop", "supermarket"): ("grocery", "groc", "Supermarket"),
    ("shop", "convenience"): ("grocery", "groc", "General store"),
    ("shop", "greengrocer"): ("grocery", "groc", "Fruit and vegetable shop"),
    ("shop", "butcher"): ("grocery", "groc", "Meat shop"),
    ("shop", "clothes"): ("shopping", "shopping", "Clothes shop"),
    ("shop", "shoes"): ("shopping", "shopping", "Shoe shop"),
    ("shop", "fabric"): ("shopping", "shopping", "Fabric shop"),
    ("shop", "jewelry"): ("shopping", "shopping", "Jeweller"),
    ("shop", "gift"): ("shopping", "shopping", "Gift shop"),
    ("shop", "toys"): ("shopping", "shopping", "Toy shop"),
    ("shop", "books"): ("shopping", "shopping", "Book shop"),
    ("shop", "stationery"): ("shopping", "shopping", "Stationery shop"),
    ("shop", "cosmetics"): ("shopping", "shopping", "Cosmetics shop"),
    ("shop", "perfumery"): ("shopping", "shopping", "Perfume shop"),
    ("shop", "electronics"): ("shopping", "shopping", "Electronics shop"),
    ("shop", "mobile_phone"): ("shopping", "shopping", "Mobile phone shop"),
    ("shop", "department_store"): ("shopping", "shopping", "Department store"),
    ("shop", "mall"): ("shopping", "shopping", "Shopping mall"),
    ("amenity", "marketplace"): ("shopping", "shopping", "Market"),
}
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# South, west, north, east: the built-up city. A setting, so it can be widened.
KARACHI_BOX = "24.74,66.90,25.12,67.42"
# A place takes the name of the nearest mapped neighbourhood within this
# distance. Karachi has about a thousand of them, so 1.5 km keeps the name true.
AREA_REACH_KM = 1.5


def _km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 12742.0 * math.asin(math.sqrt(a))


class FaizyPlace(models.Model):
    _inherit = "faizy.place"

    source = fields.Selection(
        [("team", "Added by Faizy"), ("osm", "OpenStreetMap")], required=True, default="team", index=True,
        help="OpenStreetMap places are imported and not checked by the team. Set to "
             "'Added by Faizy' once the team has checked one; the import then leaves it alone.",
    )
    osm_ref = fields.Char(string="OpenStreetMap ID", index=True, copy=False, readonly=True)
    category = fields.Selection(
        CATEGORIES, compute="_compute_category", store=True, readonly=False, index=True,
        help="How the website groups this place.",
    )
    kind = fields.Char(string="Type of place", help="Shown on the website, e.g. Bakery.")
    cuisine = fields.Char(help="As tagged on the map, e.g. Pakistani, BBQ.")
    address = fields.Char(string="Street address")
    website = fields.Char()

    _osm_ref_unique = models.Constraint("unique(osm_ref)", "That OpenStreetMap place is already listed.")

    @api.depends("service_id")
    def _compute_category(self):
        for place in self:
            if not place.category:
                place.category = SERVICE_CATEGORY.get(place.service_id.code) or "shopping"

    # ── Import ──────────────────────────────────────────────────────────

    @api.model
    def _osm_query(self, box):
        by_key = {}
        for key, value in OSM_KINDS:
            by_key.setdefault(key, []).append(value)
        parts = [
            'nwr["%s"~"^(%s)$"]["name"](%s);' % (key, "|".join(sorted(values)), box)
            for key, values in sorted(by_key.items())
        ]
        return (
            "[out:json][timeout:170];(%s);out center tags;"
            'node["place"~"^(suburb|neighbourhood|quarter)$"]["name"](%s);out body;' % ("".join(parts), box)
        )

    @api.model
    def _osm_fetch(self, city):
        params = self.env["ir.config_parameter"].sudo()
        url = params.get_param("faizy.osm_overpass_url") or OVERPASS_URL
        box = params.get_param("faizy.osm_box_%s" % city.lower()) or (KARACHI_BOX if city == "Karachi" else "")
        if not box:
            raise UserError(self.env._(
                "No map area is set for %s. Add the setting faizy.osm_box_%s as south,west,north,east.",
                city, city.lower()))
        try:
            response = requests.post(
                url, data={"data": self._osm_query(box)}, timeout=180,
                headers={"User-Agent": "Faizy/1.0 (https://myfaizy.com)"},
            )
            response.raise_for_status()
            return response.json().get("elements") or []
        except (requests.RequestException, ValueError) as error:
            _logger.warning("OpenStreetMap import failed: %s", error)
            raise UserError(self.env._(
                "OpenStreetMap did not answer. Nothing was changed. Try again in a few minutes.")) from error

    @api.model
    def _osm_values(self, element, areas, services, city):
        """One map element as place values, or None when it is not usable."""
        tags = element.get("tags") or {}
        name = (tags.get("name:en") or tags.get("name") or "").strip()
        kind = next((OSM_KINDS[(k, tags[k])] for k in ("shop", "amenity") if (k, tags.get(k)) in OSM_KINDS), None)
        center = element.get("center") or element
        lat, lon = center.get("lat"), center.get("lon")
        if len(name) < 2 or len(name) > 120 or not kind or lat is None or lon is None:
            return None
        category, service_code, label = kind
        if service_code not in services:
            return None
        area = (tags.get("addr:suburb") or tags.get("addr:neighbourhood") or tags.get("addr:quarter") or "").strip()
        if not area and areas:
            distance, nearest = min((_km(lat, lon, a[1], a[2]), a[0]) for a in areas)
            area = nearest if distance <= AREA_REACH_KM else ""
        street = " ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street")])).strip()
        site = (tags.get("website") or tags.get("contact:website") or "").strip()
        cuisine = ", ".join(
            part.strip().replace("_", " ").capitalize()
            for part in (tags.get("cuisine") or "").split(";") if part.strip())
        return {
            "osm_ref": "%s/%s" % (element.get("type"), element.get("id")),
            "name": name, "area": area[:80] or False, "city": city, "source": "osm",
            "service_id": services[service_code], "category": category, "kind": label,
            "cuisine": cuisine[:120] or False,
            "address": (street or tags.get("addr:full") or "").strip()[:160] or False,
            "opening_hours": (tags.get("opening_hours") or "").strip()[:160] or False,
            "phone": (tags.get("phone") or tags.get("contact:phone") or "").strip()[:40] or False,
            "website": site[:200] if site.lower().startswith(("http://", "https://")) else False,
            "latitude": lat, "longitude": lon,
        }

    @api.model
    def _osm_import(self, city="Karachi"):
        """Bring in the city's shops and food places from OpenStreetMap.

        Adds new places and refreshes ones imported before. A place the team
        has taken over (source set to 'Added by Faizy'), hidden or archived is
        never touched, and nothing is ever deleted.
        """
        elements = self._osm_fetch(city)
        areas = [
            ((e["tags"].get("name:en") or e["tags"]["name"]).strip(), e["lat"], e["lon"])
            for e in elements
            if e.get("type") == "node" and (e.get("tags") or {}).get("place")
            and "lat" in e and "lon" in e and (e["tags"].get("name:en") or e["tags"].get("name") or "").strip()
        ]
        services = {s.code: s.id for s in self.env["faizy.service"].search([("code", "!=", False)])}
        everything = self.with_context(active_test=False).search([("city", "=", city)])
        by_ref = {p.osm_ref: p for p in everything if p.osm_ref}
        taken = {(p.name.strip().lower(), (p.area or "").strip().lower()) for p in everything}
        limit = int(self.env["ir.config_parameter"].sudo().get_param("faizy.osm_max_places") or 20000)
        to_create, updated, skipped = [], 0, 0
        for element in elements:
            if (element.get("tags") or {}).get("place"):
                continue
            values = self._osm_values(element, areas, services, city)
            if not values:
                skipped += 1
                continue
            existing = by_ref.get(values["osm_ref"])
            if existing:
                if existing.source == "osm" and existing.active:
                    values.pop("osm_ref")
                    key = (values["name"].lower(), (values["area"] or "").lower())
                    old = (existing.name.strip().lower(), (existing.area or "").strip().lower())
                    if key != old and key in taken:
                        values.pop("name")
                        values.pop("area")
                    elif key != old:
                        # Two branches of one shop can now land in the same
                        # neighbourhood; the second keeps what it had.
                        taken.discard(old)
                        taken.add(key)
                    existing.write(values)
                    updated += 1
                else:
                    skipped += 1
                continue
            key = (values["name"].lower(), (values["area"] or "").lower())
            if key in taken or len(to_create) >= limit:
                skipped += 1
                continue
            taken.add(key)
            values["sequence"] = 100
            to_create.append(values)
        self.create(to_create)
        _logger.info("OpenStreetMap import for %s: %d new, %d refreshed, %d skipped",
                     city, len(to_create), updated, skipped)
        return {"created": len(to_create), "updated": updated, "skipped": skipped}

    @api.model
    def action_osm_import(self):
        if not self.env.user.has_group("faizy_core.group_faizy_manager"):
            raise UserError(self.env._("Only a Faizy manager can run the import."))
        result = self.sudo()._osm_import("Karachi")
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "title": self.env._("OpenStreetMap import finished"),
                "message": self.env._(
                    "%(created)s new places, %(updated)s refreshed, %(skipped)s skipped.", **result),
                "type": "success", "sticky": True,
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }
