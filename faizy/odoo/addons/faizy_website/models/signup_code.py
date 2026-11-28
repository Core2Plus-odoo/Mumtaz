import hashlib
import hmac
import secrets
from datetime import timedelta

from odoo import api, fields, models


class FaizySignupCode(models.Model):
    """A one-time code proving the person signing up can read the email they gave.

    Only a keyed hash of the code is stored, so reading this table does not
    reveal a usable code. One live code per email; five wrong tries burn it.
    Touched only with sudo() from the sign-up routes.
    """

    _name = "faizy.signup.code"
    _description = "Faizy app sign-up verification code"
    _order = "id desc"

    VALID_MINUTES = 15
    MAX_TRIES = 5

    email = fields.Char(required=True, index=True)
    code_hash = fields.Char(required=True)
    expires_at = fields.Datetime(required=True)
    tries = fields.Integer(default=0)

    def _hash(self, email, code):
        secret = self.env["ir.config_parameter"].sudo().get_param("database.secret") or ""
        message = ("%s:%s" % (email, code)).encode()
        return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()

    @api.model
    def issue(self, email):
        """Replace any earlier code for this email and return the new one."""
        self.search([("email", "=", email)]).unlink()
        code = "%06d" % secrets.randbelow(1000000)
        self.create({
            "email": email,
            "code_hash": self._hash(email, code),
            "expires_at": fields.Datetime.now() + timedelta(minutes=self.VALID_MINUTES),
        })
        return code

    @api.model
    def check(self, email, code):
        """True once, for the right code, before it expires. Wrong tries count."""
        record = self.search([("email", "=", email)], limit=1)
        if not record:
            return False
        if record.expires_at < fields.Datetime.now() or record.tries >= self.MAX_TRIES:
            record.unlink()
            return False
        if not hmac.compare_digest(record.code_hash, self._hash(email, (code or "").strip())):
            record.tries += 1
            return False
        record.unlink()
        return True

    @api.autovacuum
    def _gc_codes(self):
        self.search([("expires_at", "<", fields.Datetime.now())]).unlink()
