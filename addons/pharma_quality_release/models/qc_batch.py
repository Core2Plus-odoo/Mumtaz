from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

QC_STATES = [
    ("quarantine", "Quarantine"),
    ("testing", "Under test"),
    ("released", "Released"),
    ("rejected", "Rejected"),
]
RESULT_STATES = [("pending", "Pending"), ("pass", "Pass"), ("fail", "Fail")]
ANALYST = "pharma_quality_release.group_pharma_quality_analyst"
APPROVER = "pharma_quality_release.group_pharma_quality_approver"


class PharmaQcBatch(models.Model):
    _name = "pharma.qc.batch"
    _description = "Batch quality release record"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(default="New", readonly=True, copy=False)
    product_id = fields.Many2one("product.product", required=True, tracking=True,
                                  domain="[('tracking', '!=', 'none')]")
    lot_id = fields.Many2one("stock.lot", required=True, tracking=True, ondelete="restrict",
                             domain="[('product_id', '=', product_id)]")
    quantity = fields.Float(digits="Product Unit", tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    state = fields.Selection(QC_STATES, default="quarantine", required=True, tracking=True, copy=False)
    line_ids = fields.One2many("pharma.qc.test.line", "batch_id", string="Tests")
    released_by_id = fields.Many2one("res.users", readonly=True, copy=False)
    released_on = fields.Datetime(readonly=True, copy=False)
    reject_reason = fields.Text(copy=False)

    _lot_unique = models.Constraint("UNIQUE(lot_id)", "A lot can have only one quality batch record.")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("pharma.qc.batch") or "New"
        return super().create(vals_list)

    @api.constrains("lot_id", "product_id")
    def _check_lot_product(self):
        for batch in self:
            if batch.lot_id.product_id != batch.product_id:
                raise ValidationError(_("The lot does not belong to the selected product."))

    def _require(self, xmlid, message):
        if not self.env.user.has_group(xmlid):
            raise UserError(message)

    def action_start_testing(self):
        self._require(ANALYST, _("Only a QC Analyst can start testing."))
        for batch in self:
            if batch.state != "quarantine":
                raise UserError(_("Only a batch in quarantine can go under test."))
            if not batch.line_ids:
                raise UserError(_("Add at least one test line before testing starts."))
            batch.state = "testing"

    def action_release(self):
        self._require(APPROVER, _("Only a QA Release Approver can release a batch."))
        for batch in self:
            if batch.state != "testing":
                raise UserError(_("Only a batch under test can be released."))
            if batch.create_uid == self.env.user:
                raise UserError(_("Maker-checker: the person who raised the batch cannot release it."))
            if any(line.result != "pass" for line in batch.line_ids):
                raise UserError(_("Every test must be recorded as Pass before release."))
            batch.write({
                "state": "released",
                "released_by_id": self.env.user.id,
                "released_on": fields.Datetime.now(),
            })

    def action_reject(self):
        self._require(APPROVER, _("Only a QA Release Approver can reject a batch."))
        for batch in self:
            if batch.state not in ("quarantine", "testing"):
                raise UserError(_("Only a batch in quarantine or under test can be rejected."))
            if not (batch.reject_reason or "").strip():
                raise UserError(_("Give the reason for rejection first."))
            batch.state = "rejected"


class PharmaQcTestLine(models.Model):
    _name = "pharma.qc.test.line"
    _description = "QC test result line"
    _order = "sequence, id"

    batch_id = fields.Many2one("pharma.qc.batch", required=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", related="batch_id.company_id", store=True, index=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Test", required=True)
    specification = fields.Char()
    measured = fields.Char(string="Measured value")
    result = fields.Selection(RESULT_STATES, default="pending", required=True)

    def _check_open(self):
        if any(line.batch_id.state in ("released", "rejected") for line in self):
            raise UserError(_("Test lines are locked once the batch is released or rejected."))

    @api.model_create_multi
    def create(self, vals_list):
        batches = self.env["pharma.qc.batch"].browse([v["batch_id"] for v in vals_list if v.get("batch_id")])
        if any(b.state in ("released", "rejected") for b in batches):
            raise UserError(_("Test lines are locked once the batch is released or rejected."))
        return super().create(vals_list)

    def write(self, vals):
        self._check_open()
        return super().write(vals)

    def unlink(self):
        self._check_open()
        return super().unlink()
