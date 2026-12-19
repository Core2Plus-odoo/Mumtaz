from odoo import fields, models


class PharmaCompanyMixin(models.AbstractModel):
    """Every pharma business record belongs to one company and carries that company's currency, so amounts are real
    Monetary fields and Odoo's company rules apply. The tenant runs as ONE legal entity in ONE currency."""
    _name = "pharma.company.mixin"
    _description = "Pharma: company and currency of a record"

    company_id = fields.Many2one("res.company", string="Company", required=True, index=True,
                                 default=lambda self: self.env.company)
    currency_id = fields.Many2one("res.currency", related="company_id.currency_id", string="Currency")
