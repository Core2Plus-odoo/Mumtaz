from odoo import api, fields, models
from odoo.exceptions import ValidationError

PROFESSIONS = [
    ("employee", "Employed"),
    ("business", "Business owner"),
    ("professional", "Doctor, engineer or other professional"),
    ("trade", "Skilled trade or driver"),
    ("student", "Student"),
    ("homemaker", "Homemaker"),
    ("retired", "Retired"),
    ("other", "Other"),
]


class FaizyProfileOption(models.Model):
    """One tappable answer to a profile question (decision §50).

    Two questions use these: who the customer cares for in Pakistan, and what
    matters to them right now. Kept as records so operations can add or retire
    an answer without a release. `service_ids` is what an interest can lead to:
    the "For you" suggestion is read from it, so every suggestion is a real
    service and nothing is invented.
    """

    _name = "faizy.profile.option"
    _description = "Faizy profile answer"
    _order = "question, sequence, id"

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, index=True)
    question = fields.Selection(
        [("cares_for", "Who they care for"), ("interest", "What matters to them")], required=True)
    sequence = fields.Integer(default=10)
    icon = fields.Char(help="Ionicons name shown in the app.")
    active = fields.Boolean(default=True)
    service_ids = fields.Many2many(
        "faizy.service", string="Leads to", help="Services worth suggesting to someone who picks this.")

    _code_unique = models.Constraint("unique(code)", "This code is already used.")


class FaizyCustomerDate(models.Model):
    """A date the customer asked us to remember: a birthday, an anniversary,
    the day a loved one passed away. Opt-in, entered by the customer or a
    family login. The app reminds them on their own phone, and from the
    reminder they can ask Faizy to arrange a gift or a visit (Umer, 7 Dec
    2026). Never used for any other message."""

    _name = "faizy.customer.date"
    _description = "Faizy date to remember"
    _order = "next_date, id"

    partner_id = fields.Many2one("res.partner", string="Customer", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(
        [("birthday", "Birthday"), ("anniversary", "Anniversary"),
         ("remembrance", "Remembering a loved one"), ("other", "Other")],
        required=True, default="birthday")
    name = fields.Char(string="Whose / what", required=True)
    date = fields.Date(required=True, help="Only the day and month are used each year.")
    family_member_id = fields.Many2one(
        "faizy.family.member", string="Family member", ondelete="set null", index=True,
        help="Set when the date belongs to somebody saved in the customer's family.")
    next_date = fields.Date(string="Next", compute="_compute_next_date", store=True)
    days_away = fields.Integer(compute="_compute_days_away")

    @api.depends("date")
    def _compute_next_date(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if not rec.date:
                rec.next_date = False
                continue
            for year in (today.year, today.year + 1):
                try:
                    candidate = rec.date.replace(year=year)
                except ValueError:  # 29 February in a short year
                    candidate = rec.date.replace(year=year, day=28)
                if candidate >= today:
                    rec.next_date = candidate
                    break

    def _compute_days_away(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.days_away = (rec.next_date - today).days if rec.next_date else 0

    @api.constrains("family_member_id", "partner_id")
    def _check_family_member(self):
        for rec in self:
            member = rec.family_member_id
            if member and member.partner_id != rec.partner_id._faizy_customer():
                raise ValidationError(self.env._("That family member belongs to another customer."))

    @api.model
    def _cron_roll_forward(self):
        """Yesterday's dates move to next year."""
        self.search([("next_date", "<", fields.Date.context_today(self))])._compute_next_date()


class FaizyCustomerPlace(models.Model):
    """A place the customer has marked on the map to use again: a loved one's
    grave, a property, a relative's house. Marked once, saved on the profile,
    and picked when making a request so the helper goes to the exact spot."""

    _name = "faizy.customer.place"
    _description = "Faizy saved place"
    _inherit = ["faizy.geo.mixin"]
    _order = "kind, name"

    partner_id = fields.Many2one("res.partner", string="Customer", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(
        [("grave", "Grave"), ("property", "Property"), ("home", "Home"), ("other", "Other")],
        required=True, default="other")
    name = fields.Char(required=True, help="For a grave, whose it is. For a property, what the customer calls it.")
    locality = fields.Char(string="Graveyard / area", help="Graveyard name, block and row, or the area and street.")
    city = fields.Char(required=True, default="Karachi")
    notes = fields.Text(help="How to find it: nearest gate, a landmark, the name on the stone.")
    active = fields.Boolean(default=True)


class ResPartner(models.Model):
    _inherit = "res.partner"

    # Everything here is optional and typed in by the customer in the app
    # (decision §50). Deliberately absent: religion, sect, income.
    faizy_live_city = fields.Char(string="Lives in (city)")
    faizy_profession = fields.Selection(PROFESSIONS, string="Work")
    faizy_cares_for_ids = fields.Many2many(
        "faizy.profile.option", "faizy_partner_cares_for_rel", "partner_id", "option_id",
        string="Cares for", domain=[("question", "=", "cares_for")])
    faizy_interest_ids = fields.Many2many(
        "faizy.profile.option", "faizy_partner_interest_rel", "partner_id", "option_id",
        string="Interests", domain=[("question", "=", "interest")])
    faizy_has_property = fields.Selection(
        [("yes", "Yes"), ("no", "No")], string="Property or paperwork in Pakistan")
    faizy_date_ids = fields.One2many("faizy.customer.date", "partner_id", string="Dates to remember")
    faizy_place_ids = fields.One2many("faizy.customer.place", "partner_id", string="Saved places")
    faizy_profile_progress = fields.Integer(string="Profile filled (%)", compute="_compute_faizy_profile")
    faizy_profile_rewarded = fields.Boolean(
        string="Profile reward given", readonly=True, copy=False,
        help="Set once the Care Credits for a complete profile have been added.")
    faizy_next_offer = fields.Char(
        string="Worth suggesting", compute="_compute_faizy_profile",
        help="Services that fit what this customer told us and has not ordered yet. A prompt for staff, not a promise.")

    def _faizy_family_dates(self):
        """Dates to remember are shared by the family: whoever in it added
        them, every login of that family sees them and is reminded."""
        self.ensure_one()
        owner = self._faizy_customer()
        return self.env["faizy.customer.date"].search(
            [("partner_id", "in", (owner | owner.faizy_household_login_ids).ids)])

    def _faizy_profile_answers(self):
        """The five questions and whether each is answered."""
        self.ensure_one()
        return {
            "lives": bool(self.country_id and self.faizy_live_city),
            "cares_for": bool(self.faizy_cares_for_ids),
            "interests": bool(self.faizy_interest_ids),
            "work": bool(self.faizy_profession),
            "property": bool(self.faizy_has_property),
        }

    def _faizy_suggested_services(self):
        """Real services that fit the stated interests and are not ordered yet."""
        self.ensure_one()
        wanted = self.faizy_interest_ids.service_ids
        if self.faizy_has_property == "yes":
            wanted |= self.env["faizy.service"].search(
                [("code", "in", ("prop", "property_docs"))])
        if self.faizy_profession == "business":
            wanted |= self.env["faizy.service"].search([("code", "in", ("company_reg", "ntn"))])
        ordered = self.env["faizy.order"].sudo().search([("partner_id", "=", self.id)]).service_id
        return (wanted - ordered).filtered("active")

    @api.depends("country_id", "faizy_live_city", "faizy_cares_for_ids", "faizy_interest_ids",
                 "faizy_profession", "faizy_has_property")
    def _compute_faizy_profile(self):
        for partner in self:
            answers = partner._faizy_profile_answers()
            partner.faizy_profile_progress = round(100 * sum(answers.values()) / len(answers))
            partner.faizy_next_offer = ", ".join(partner._faizy_suggested_services()[:4].mapped("name")) or False

    def _faizy_reward_profile(self):
        """Add the Care Credits for a complete profile, once. Returns how many were added."""
        self.ensure_one()
        if self.faizy_profile_rewarded or self.faizy_profile_progress < 100:
            return 0
        credits = int(self.env["ir.config_parameter"].sudo().get_param("faizy.profile_reward_credits", 2) or 0)
        if self.faizy_household_id:
            # A family login shares the owner's Care Credits and has none of
            # its own to add to. Paying each invited login would also let one
            # customer collect a reward per family member.
            credits = 0
        values = {"faizy_profile_rewarded": True}
        if credits > 0:
            values["faizy_free_activities"] = self.faizy_free_activities + credits
        self.sudo().write(values)
        self.sudo().message_post(body=self.env._(
            "Profile completed in the app. Free Care Credits added: %s.", max(credits, 0)))
        return max(credits, 0)
