from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Apps and records are now shown per department. Re-run the idempotent seeder so the existing
    operations demo user joins Logistics; without it that user would see only the Command Centre."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["pharma.demo.seed"].seed()
