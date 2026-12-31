"""Phone alerts for vendors (decision §84).

A vendor who installs the partner portal can switch on alerts on that phone.
The browser hands us an address to push to; we keep it against the person who
signed in. The alert says the same as the email does: the job number and one
line. Nothing of the customer and nothing of the job.

Sending reuses Odoo's own web push code and its keys, so there is no new
library on the server and no paid service.
"""
import json
import logging

from requests import Session

from odoo import SUPERUSER_ID, api, fields, models
from odoo.addons.mail.tools.web_push import DeviceUnreachableError, push_to_end_point

_logger = logging.getLogger(__name__)

MAX_DEVICES_PER_PERSON = 5


class FaizyVendorPushDevice(models.Model):
    _name = "faizy.vendor.push.device"
    _description = "Vendor phone that receives alerts"
    _order = "id desc"

    user_id = fields.Many2one("res.users", string="Person", required=True, index=True, ondelete="cascade")
    endpoint = fields.Char(required=True)
    keys = fields.Char(required=True)
    lang = fields.Char(default="en")

    _endpoint_unique = models.Constraint("unique(endpoint)", "This phone is already signed up.")

    @api.model
    def _public_key(self):
        """The key a browser needs before it will give us an address. Made on first use."""
        return self.env["mail.push.device"].sudo().get_web_push_vapid_public_key()

    @api.model
    def _keep_phone(self, user, endpoint, keys, lang):
        """Keep this phone for this person. A phone belongs to whoever signed in on it last."""
        device = self.sudo().search([("endpoint", "=", endpoint)], limit=1)
        values = {"user_id": user.id, "keys": json.dumps(keys), "lang": lang}
        if device:
            device.write(values)
        else:
            device = self.sudo().create(dict(values, endpoint=endpoint))
        extra = self.sudo().search([("user_id", "=", user.id)], offset=MAX_DEVICES_PER_PERSON)
        extra.unlink()
        return device

    @api.model
    def _send(self, base_url, private_key, public_key, sends):
        """Push each alert. Runs after the office's change is saved, so a push that
        fails can never undo or hold up the office's work."""
        session = Session()
        gone = []
        for device_id, endpoint, keys, payload in sends:
            try:
                push_to_end_point(
                    base_url=base_url, device={"id": device_id, "endpoint": endpoint, "keys": keys},
                    payload=payload, vapid_private_key=private_key, vapid_public_key=public_key, session=session)
            except DeviceUnreachableError:
                gone.append(device_id)
            except Exception as error:  # noqa: BLE001 - an alert must never raise into the office's action
                _logger.warning("Vendor alert not delivered to device %s: %s", device_id, type(error).__name__)
        if gone:
            with self.env.registry.cursor() as cr:
                api.Environment(cr, SUPERUSER_ID, {})[self._name].browse(gone).exists().unlink()
        return gone
