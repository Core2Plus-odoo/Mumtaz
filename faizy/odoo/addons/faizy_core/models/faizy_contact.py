from odoo import api, fields, models


class FaizyCustomerPhone(models.Model):
    """A further phone number of a customer (decision §53).

    The main number stays on the customer (`res.partner.phone`). People abroad
    often hold two or three numbers, so the rest live here. A number belongs
    to one family only: the app refuses a number another family already holds.
    """

    _name = "faizy.customer.phone"
    _description = "Faizy customer extra phone"
    _order = "partner_id, id"
    _rec_name = "phone"

    partner_id = fields.Many2one(
        "res.partner", string="Customer", required=True, index=True, ondelete="cascade")
    phone = fields.Char(required=True, index=True)
    label = fields.Char(help="What the customer calls it, e.g. Work or Pakistan SIM.")

    _phone_unique = models.Constraint("unique(phone)", "This number is already saved for a customer.")


class FaizyServiceWish(models.Model):
    """Something a customer asked for that Faizy does not list yet (decision §53).

    Written by the app when the customer tells the assistant, or types it. It
    is a note for the team, never a request: nothing is booked or promised.
    """

    _name = "faizy.service.wish"
    _description = "Faizy service wish"
    _inherit = ["mail.thread"]
    _order = "create_date desc, id desc"

    name = fields.Char(string="What they asked for", required=True)
    partner_id = fields.Many2one("res.partner", string="Customer", required=True, index=True, ondelete="cascade")
    asked_by_id = fields.Many2one("res.partner", string="Asked by", help="The family login that asked.")
    city = fields.Char()
    source = fields.Selection(
        [("assistant", "Told the assistant"), ("app", "Typed in the app"), ("team", "Noted by the team")],
        default="team", required=True)
    state = fields.Selection(
        [("new", "New"), ("reviewing", "Looking into it"), ("added", "Now offered"), ("declined", "Not for now")],
        default="new", required=True, tracking=True, index=True)
    team_note = fields.Text()


class ResPartner(models.Model):
    _inherit = "res.partner"

    faizy_phone_ids = fields.One2many("faizy.customer.phone", "partner_id", string="Other numbers")
    faizy_wish_ids = fields.One2many("faizy.service.wish", "partner_id", string="Service wishes")
    faizy_tour_seen = fields.Boolean(
        string="App tour seen", copy=False,
        help="Set when this person has been shown the app tour, so it plays once per person, not once per phone.")

    @api.model
    def _faizy_phone_holders(self, phone):
        """The families (as customers) that already hold `phone` anywhere."""
        Partner = self.sudo().with_context(active_test=False)
        holders = Partner.browse()
        for partner in Partner.search([("phone", "=", phone)]):
            holders |= partner._faizy_customer()
        holders |= self.env["faizy.customer.phone"].sudo().search([("phone", "=", phone)]).partner_id
        holders |= self.env["faizy.family.member"].sudo().with_context(active_test=False).search(
            [("phone", "=", phone)]).partner_id
        return holders

    @api.model
    def _faizy_phone_free(self, phone, family=None):
        """True when no other family holds `phone`. `family` is the customer asking."""
        holders = self._faizy_phone_holders(phone)
        if family:
            holders -= family.sudo()
        return not holders
