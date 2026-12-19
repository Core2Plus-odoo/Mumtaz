from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    pharma_qc_required = fields.Boolean(
        string="QC release required",
        help="Lots of this product cannot be delivered until a QA Approver has released their batch record.")
