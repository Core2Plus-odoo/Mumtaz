from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PharmaPkChartSetup(models.TransientModel):
    _name = "pharma.pk.chart.setup"
    _description = "Apply the Pakistan chart of accounts"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, readonly=True)
    current_chart = fields.Char(compute="_compute_status", string="Current Chart")
    entry_count = fields.Integer(compute="_compute_status", string="Journal Entries")
    can_apply = fields.Boolean(compute="_compute_status")

    @api.depends("company_id")
    def _compute_status(self):
        for rec in self:
            company = rec.company_id.sudo()
            rec.current_chart = company.chart_template or _("none")
            rec.entry_count = self.env["account.move"].sudo().search_count([("company_id", "=", company.id)])
            rec.can_apply = not rec.entry_count and company.chart_template != "pk"

    def action_apply(self):
        """Switch the company to Odoo's Pakistan chart. Only possible before the first journal entry: a chart is
        never swapped under existing books."""
        self.ensure_one()
        if not self.env.su and not self.env.user.has_group("pharma_core.group_pharma_admin"):
            raise UserError(_("Only a Pharma Administrator can apply the chart of accounts."))
        company = self.company_id.sudo()
        if company.chart_template == "pk":
            raise UserError(_("%s already uses the Pakistan chart.", company.name))
        if self.entry_count:
            raise UserError(_(
                "%(company)s already has %(count)s journal entries. The chart of accounts cannot be replaced under "
                "existing books; apply it on a new database before the first entry.",
                company=company.name, count=self.entry_count))
        pkr = self.env.ref("base.PKR").sudo()
        pkr.active = True
        # sudo: company, currency and chart are system configuration; the Administrator group was checked above
        company.write({"country_id": self.env.ref("base.pk").id, "currency_id": pkr.id})
        self.env["account.chart.template"].sudo().try_loading("pk", company, install_demo=False)
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"title": _("Chart of accounts"), "type": "success", "sticky": False,
                           "message": _("Pakistan chart applied to %s. Have the accountant review it.", company.name)}}
