from odoo import SUPERUSER_ID, api

from odoo.addons.faizy_core.models.faizy_payment import DELIVERY_SERVICE_CODES


def migrate(cr, version):
    """Mark the services a rider goes out for, once, when the field arrives (decision §59)."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["faizy.service"].with_context(active_test=False).search(
        [("code", "in", DELIVERY_SERVICE_CODES)]).write({"needs_delivery": True})
