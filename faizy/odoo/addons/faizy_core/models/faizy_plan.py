import re

from odoo import api, fields, models

SHOW_PRICES_PARAM = "faizy.show_plan_prices"


class FaizyPlan(models.Model):
    """A subscription tier.

    Odoo Community has no Subscriptions app — `sale_subscription` is Enterprise
    — so the recurring model is built here rather than inherited. A plan is the
    template: price, how many Care Credits it includes per month, and what an
    extra one costs.
    """

    _name = "faizy.plan"
    _description = "Faizy Subscription Plan"
    _order = "sequence, price"

    name = fields.Char(required=True, translate=True)
    code = fields.Selection(
        [
            ("lite", "Lite"),
            ("standard", "Standard"),
            ("family_pro", "Family Pro"),
        ],
        required=True,
        index=True,
    )
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    price = fields.Monetary(
        required=True,
        currency_field="currency_id",
        help="Recurring price per month.",
    )

    # ── Activity allowance ────────────────────────────────────────────────
    # Real figures, from the customer app prototype: 10 / 30 / 60 activities and
    # PKR 300 / 250 / 200 per extra. These are no longer placeholders.
    activities_included = fields.Integer(
        required=True,
        default=10,
        help="Care Credits included each billing period.",
    )
    overage_price = fields.Monetary(
        currency_field="currency_id",
        help="Charged per Care Credit once the monthly allowance is spent, in the "
        "company currency.",
    )
    overage_price_pkr = fields.Float(
        string="Extra Care Credit (PKR)",
        help="The rate the customer app quotes. PKR is the source of truth "
        "because that is where the work is done and priced.",
    )

    max_family_members = fields.Integer(
        default=0,
        help="0 means unlimited.",
    )
    description = fields.Text(translate=True)
    feature_ids = fields.One2many("faizy.plan.feature", "plan_id", string="Features")

    # Product used on the invoice line for the recurring charge. Keeping the
    # accounting side on a real product means tax and account mapping behave
    # exactly as they do everywhere else in Odoo.
    product_id = fields.Many2one(
        "product.product",
        string="Subscription Product",
        domain=[("type", "=", "service")],
        help="Invoice line product for the recurring charge.",
    )
    overage_product_id = fields.Many2one(
        "product.product",
        string="Overage Product",
        domain=[("type", "=", "service")],
        help="Invoice line product used for Care Credit overage.",
    )

    price_ids = fields.One2many("faizy.plan.price", "plan_id", string="Prices")

    subscription_ids = fields.One2many("faizy.subscription", "plan_id")
    subscription_count = fields.Integer(compute="_compute_subscription_count")
    company_currency_id = fields.Many2one(
        "res.currency",
        compute="_compute_company_currency_id",
        string="Company Currency",
    )
    mrr = fields.Monetary(
        string="MRR",
        compute="_compute_subscription_count",
        currency_field="company_currency_id",
        help="Monthly recurring revenue from active subscriptions on this plan, "
        "converted to the company currency. Depends on the exchange rates in "
        "Settings > Currencies being current.",
    )

    _sql_code_unique = models.Constraint(
        "unique(code)", "Each plan code may only be used once."
    )

    def _compute_company_currency_id(self):
        for plan in self:
            plan.company_currency_id = self.env.company.currency_id

    @api.depends(
        "subscription_ids.state",
        "subscription_ids.price",
        "subscription_ids.currency_id",
    )
    def _compute_subscription_count(self):
        company = self.env.company
        today = fields.Date.context_today(self)
        for plan in self:
            live = plan.subscription_ids.filtered(
                lambda s: s.state in ("trial", "active", "past_due")
            )
            plan.subscription_count = len(live)
            # Subscribers bill in their own market's currency, so MRR has to be
            # summed somewhere common. This is the ONE place FX is used: an
            # internal comparison figure, never a price quoted to a customer.
            plan.mrr = sum(
                sub.currency_id._convert(
                    sub.price, company.currency_id, company, today
                )
                for sub in live
            )

    def _published(self, currency):
        if not self or not currency:
            return self.env["faizy.plan.price"]
        return self.price_ids.filtered(lambda p: p.currency_id == currency)[:1]

    def price_for(self, currency):
        """The published price in `currency`, or the plan's default.

        Deliberately does NOT convert. A market without a published price falls
        back to the base price rather than inventing a number from today's FX —
        a quote that changes with the exchange rate is not a price list.
        """
        self.ensure_one()
        line = self._published(currency)
        return line.amount if line else self.price

    def overage_for(self, currency):
        """What one extra activity costs in `currency`.

        Same rule as the subscription price: published per market, never
        converted. Falls back to the plan's own overage figure.
        """
        self.ensure_one()
        line = self._published(currency)
        return line.overage_amount if line and line.overage_amount else self.overage_price

    @staticmethod
    def _money(amount):
        """Thousands separated, decimals only when there are any.

        PKR 1,999 rather than PKR 1,999.00, but AED 26.50 keeps its pennies.
        Lives here rather than in the template because QWeb's expression
        namespace is restricted and a formatting bug there surfaces as a blank
        price on a live page.
        """
        amount = float(amount or 0.0)
        return f"{amount:,.0f}" if amount.is_integer() else f"{amount:,.2f}"

    @api.model
    def prices_public(self):
        """May plan prices and plan numbers be shown to the public?

        No, until Umer approves them in writing (decision of 23 Nov 2026; the
        figures in the plan data are guesses, never approved). A Manager sets
        the system parameter `faizy.show_plan_prices` to "on" once he has, and
        the website shows prices again without a code change. Anything other
        than "on", including a missing parameter, means hidden.
        """
        value = self.env["ir.config_parameter"].sudo().get_param(SHOW_PRICES_PARAM)
        return value == "on"

    def public_features(self):
        """The feature lines that may be shown. While prices are hidden, lines
        that carry a number ("10 Care Credits a month", "Up to 2 family members")
        are hidden with them, because they come from the same unapproved plan."""
        self.ensure_one()
        if self.prices_public():
            return self.feature_ids
        return self.feature_ids.filtered(lambda f: not re.search(r"\d", f.name or ""))

    def price_display(self, currency):
        """The monthly price, formatted for the website."""
        self.ensure_one()
        return self._money(self.price_for(currency))

    def overage_display(self, currency):
        """The cost of one extra activity, formatted for the website."""
        self.ensure_one()
        return self._money(self.overage_for(currency))

    def default_currency(self):
        """PKR — the currency Faizy prices in when nothing else applies.

        Muhammad's call. The work is done in Pakistan and costed in rupees;
        every other market price is a commercial decision made on top of that
        one, not a conversion of it. So PKR is the base, and a visitor or a
        customer we cannot place sees the rupee price rather than a Gulf price
        that happens to be the company's reporting currency.

        Falls back to the company currency only if PKR is somehow not on the
        database — an empty recordset here would render prices as blanks.
        """
        self.ensure_one()
        pkr = self.env.ref("base.PKR", raise_if_not_found=False)
        return pkr or self.env.company.currency_id

    def market_currency(self, partner):
        """The currency to bill `partner` in.

        Their country's currency when we publish a price in it, PKR otherwise.
        A customer in a market we have not priced is billed in rupees rather
        than being quoted a converted number — and that is the signal to go and
        publish a price for that market.
        """
        self.ensure_one()
        country_currency = partner.country_id.currency_id if partner else False
        if country_currency and self._published(country_currency):
            return country_currency
        return self.default_currency()

    def action_view_subscriptions(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.name,
            "res_model": "faizy.subscription",
            "view_mode": "list,form",
            "domain": [("plan_id", "=", self.id)],
            "context": {"default_plan_id": self.id},
        }


class FaizyPlanPrice(models.Model):
    """What a plan costs in a given currency.

    Customers are anywhere — the prototype already quotes PKR, AED, SAR, USD and
    GBP, and the CRM has people in London, Manchester and New York. These are
    published prices per market, NOT an FX conversion of a base price: AED 26.50
    and GBP 5.68 are both round numbers locally and neither is the other
    converted. Storing them explicitly is the only way to keep it that way.
    """

    _name = "faizy.plan.price"
    _description = "Faizy Plan Price"
    _order = "plan_id, currency_id"

    plan_id = fields.Many2one("faizy.plan", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one("res.currency", required=True, index=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    overage_amount = fields.Monetary(
        string="Extra Care Credit",
        currency_field="currency_id",
        help="What one Care Credit beyond the allowance costs in this market. "
        "Published, not converted — for the same reason the subscription "
        "price is.",
    )

    _sql_plan_currency_unique = models.Constraint(
        "unique(plan_id, currency_id)",
        "A plan may only have one price per currency.",
    )


class FaizyPlanFeature(models.Model):
    """A selling point shown on the pricing page. Kept as records rather than a
    text blob so the website can render them as a list and marketing can edit
    them without touching code."""

    _name = "faizy.plan.feature"
    _description = "Faizy Plan Feature"
    _order = "sequence, id"

    plan_id = fields.Many2one("faizy.plan", required=True, ondelete="cascade")
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
