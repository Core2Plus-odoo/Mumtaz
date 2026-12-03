"""The plan unit is now called a Care Credit (Umer, 4 Dec 2026).

Plan features and the two billing products live in noupdate data, so a running
database keeps the old wording. Only text that still reads as shipped is
changed; anything edited by hand is left alone.
"""

from odoo import SUPERUSER_ID, api

PRODUCTS = {
    "faizy_core.product_overage_activity": (
        ("name", "Additional care activity", "Additional Care Credit"),
        ("description_sale", "Care activity beyond the monthly allowance.", "Care Credit beyond the monthly allowance."),
    ),
}


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    for feature in env["faizy.plan.feature"].search([("name", "like", "activities a month")]):
        feature.name = feature.name.replace("activities a month", "Care Credits a month")
    for xmlid, changes in PRODUCTS.items():
        product = env.ref(xmlid, raise_if_not_found=False)
        if not product:
            continue
        for field, old, new in changes:
            if product[field] == old:
                product[field] = new
    for product in env["product.product"].search(
            [("description_sale", "=", "Charge for carrying out a care activity.")]):
        product.description_sale = "Charge for carrying out a care request."
    emergency = env.ref("faizy_core.service_emergency", raise_if_not_found=False)
    old = "Urgent help when something goes wrong. Never counted against your monthly activities."
    if emergency and emergency.description == old:
        emergency.description = "Urgent help when something goes wrong. Never counted against your monthly Care Credits."
