from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Tax rules now name their revenue authority. Re-run the idempotent seeder so the demo provincial rule, which
    is still a draft, gets a provincial authority instead of the federal default."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["pharma.demo.seed"].seed()
