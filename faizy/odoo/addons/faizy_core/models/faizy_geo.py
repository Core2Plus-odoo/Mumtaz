from odoo import api, fields, models
from odoo.exceptions import ValidationError


class FaizyGeoMixin(models.AbstractModel):
    """A map pin: where the helper actually has to go.

    Street lines in Pakistan are often vague, so the customer drops a pin in
    the app. Staff open it with `map_url`, a plain Google Maps link (no API
    key, no cost) that they can forward to the assigned Faizy on WhatsApp.
    A pin is both coordinates or neither.
    """

    _name = "faizy.geo.mixin"
    _description = "Faizy map pin"

    latitude = fields.Float(digits=(10, 7))
    longitude = fields.Float(digits=(10, 7))
    map_url = fields.Char(string="Map", compute="_compute_map_url")

    def _has_pin(self):
        self.ensure_one()
        return bool(self.latitude or self.longitude)

    @api.depends("latitude", "longitude")
    def _compute_map_url(self):
        for record in self:
            record.map_url = (
                "https://www.google.com/maps?q=%.7f,%.7f" % (record.latitude, record.longitude)
                if record._has_pin() else False
            )

    @api.constrains("latitude", "longitude")
    def _check_pin(self):
        for record in self:
            if not record._has_pin():
                continue
            if not (-90 <= record.latitude <= 90 and -180 <= record.longitude <= 180):
                raise ValidationError(self.env._("That map pin is not a real place."))
