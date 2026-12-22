def migrate(cr, version):
    """Eid is not in season (Dec 2026): hide it in the app until staff switch
    it back on under Configuration > Shopping Occasions. The seed file is
    noupdate, so an existing database needs this once."""
    if not version:
        return
    cr.execute("UPDATE faizy_place_collection SET published = FALSE WHERE code = 'eid'")
