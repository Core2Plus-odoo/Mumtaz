from odoo import _, api, models
from odoo.exceptions import ValidationError

AUDITOR = "pharma_auditor.group_pharma_auditor"
ACTING = [
    "pharma_core.group_pharma_user",
    "pharma_core.group_pharma_finance",
    "pharma_core.group_pharma_tax_approver",
    "pharma_core.group_pharma_admin",
    "pharma_core.group_pharma_dept_quality",
    "pharma_core.group_pharma_dept_sales",
    "pharma_core.group_pharma_dept_logistics",
    "pharma_core.group_pharma_dept_tax",
    "pharma_core.group_pharma_dept_management",
    "pharma_quality_release.group_pharma_quality_analyst",
    "pharma_quality_release.group_pharma_quality_approver",
]


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.constrains("group_ids")
    def _check_pharma_auditor_exclusive(self):
        auditor = self.env.ref(AUDITOR, raise_if_not_found=False)
        if not auditor:
            return
        acting = {self.env.ref(x).id for x in ACTING}
        for user in self:
            if auditor in user.group_ids and acting & set(user.group_ids.ids):
                raise ValidationError(_(
                    "%s cannot be a pharma Auditor and hold an acting pharma role: segregation of duties.",
                    user.name))
