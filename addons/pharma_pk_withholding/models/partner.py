from odoo import fields, models

ATL = [("unknown", "Not checked"), ("active", "On the Active Taxpayers List"), ("inactive", "Not on the list")]


class ResPartner(models.Model):
    _inherit = "res.partner"

    # The National Tax Number is Odoo's own Tax ID field (vat).
    pharma_strn = fields.Char(string="Sales Tax Registration No. (STRN)", copy=False)
    pharma_srb_no = fields.Char(string="SRB Registration No.", copy=False)
    pharma_pra_no = fields.Char(string="PRA Registration No.", copy=False)
    pharma_atl_status = fields.Selection(
        ATL, string="Active Taxpayers List", default="unknown", required=True, copy=False, tracking=True,
        help="As found on the FBR list on the date below. The status decides which withholding rule applies.")
    pharma_atl_checked_on = fields.Date(string="ATL Checked On", copy=False, tracking=True)

    def _pharma_taxpayer_status(self):
        """'atl' / 'non_atl' for rule selection; None when nobody has checked, so no rate is picked on a guess."""
        self.ensure_one()
        return {"active": "atl", "inactive": "non_atl"}.get(self.commercial_partner_id.pharma_atl_status)
