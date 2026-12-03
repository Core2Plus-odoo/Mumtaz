from odoo import api, fields, models


class ResPartner(models.Model):
    """One family, several app logins (decision §45).

    The customer who signed up owns the account: the plan, the Care Credits,
    the family and the orders all hang off that partner. Another adult in the
    family (a spouse, a sibling abroad) gets a login of their own whose partner
    points here with `faizy_household_id`. Everything they see and ask for is
    read from, and filed against, the owner's partner, so there is one family
    and one plan however many people use the app.
    """

    _inherit = "res.partner"

    faizy_household_id = fields.Many2one(
        "res.partner", string="Family account", index=True, ondelete="set null", copy=False,
        domain=[("is_faizy_customer", "=", True)],
        help="Set on a family login: the customer whose family, plan and orders this person shares.",
    )
    faizy_household_login_ids = fields.One2many(
        "res.partner", "faizy_household_id", string="Family logins",
        help="Other people who sign in to the app as part of this customer's family.",
    )

    def _faizy_customer(self):
        """The customer this person acts for: the family owner, or themselves."""
        self.ensure_one()
        return self.faizy_household_id or self


class FaizyFamilyMember(models.Model):
    _inherit = "faizy.family.member"

    email = fields.Char(
        tracking=True,
        help="Only needed when this person should use the app. Signing up with this "
             "email joins this family instead of opening a second account.",
    )
    app_partner_id = fields.Many2one(
        "res.partner", string="App login", readonly=True, copy=False, ondelete="set null",
        help="Set once this family member has joined the app with their own login.",
    )
    app_invited_on = fields.Datetime(string="Invited to the app", readonly=True, copy=False)
    app_access = fields.Selection(
        [("none", "No app login"), ("invited", "Invited"), ("active", "Uses the app")],
        string="App access", compute="_compute_app_access",
    )
    matching_customer_id = fields.Many2one(
        "res.partner", string="Also a separate customer", compute="_compute_matching_customer",
        search="_search_matching_customer",
        help="Another customer account with the same email or phone as this family "
             "member: probably the same person signed up twice.",
    )

    @api.depends("app_partner_id", "app_invited_on", "email")
    def _compute_app_access(self):
        for member in self:
            if member.app_partner_id:
                member.app_access = "active"
            elif member.email and member.app_invited_on:
                member.app_access = "invited"
            else:
                member.app_access = "none"

    def _matching_customer_domain(self):
        self.ensure_one()
        keys = []
        if self.email:
            keys.append(("email", "=ilike", self.email.strip()))
        if self.phone:
            keys.append(("phone", "=", self.phone))
        if not keys:
            return None
        domain = ["|"] * (len(keys) - 1) + keys
        return [
            ("is_faizy_customer", "=", True),
            ("id", "not in", (self.partner_id | self.app_partner_id).ids),
        ] + domain

    @api.depends("email", "phone", "partner_id", "app_partner_id")
    def _compute_matching_customer(self):
        Partner = self.env["res.partner"].sudo()
        for member in self:
            domain = member._matching_customer_domain()
            member.matching_customer_id = Partner.search(domain, limit=1) if domain else False

    def _search_matching_customer(self, operator, value):
        # Only "has one" / "has none" is supported, in either spelling Odoo uses.
        if operator in ("=", "!=") and not value:
            has_match = operator == "!="
        elif operator in ("in", "not in") and not any(value):
            has_match = operator == "not in"
        else:
            return NotImplemented
        matched = self.sudo().search([]).filtered("matching_customer_id")
        return [("id", "in" if has_match else "not in", matched.ids)]

    @api.model
    def _open_invite_for(self, email):
        """The family member waiting for `email` to join, if exactly one family has it."""
        email = (email or "").strip().lower()
        if not email:
            return self.browse()
        members = self.sudo().search([
            ("email", "=ilike", email), ("app_partner_id", "=", False),
            ("partner_id.is_faizy_customer", "=", True), ("partner_id.active", "=", True),
        ])
        return members if len(members) == 1 else self.browse()


class FaizyOrder(models.Model):
    _inherit = "faizy.order"

    requested_by_id = fields.Many2one(
        "res.partner", string="Asked by", readonly=True, copy=False,
        help="The family login that filed this request, when it was not the account owner.",
    )
