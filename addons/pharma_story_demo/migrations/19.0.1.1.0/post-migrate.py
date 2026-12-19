from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Existing demo databases get the shipped deliveries on upgrade. The seeder is idempotent."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["pharma.story.demo.seed"].seed()
