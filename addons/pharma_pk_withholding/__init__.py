from . import models


def post_init_hook(env):
    """Slips posted and statements confirmed before this module was installed also belong in the register."""
    env["pharma.courier.remittance"].search([("state", "=", "posted")])._pharma_wht_entries()
