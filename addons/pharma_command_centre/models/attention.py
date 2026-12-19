import ast

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# (key, department, label, severity, model, domain). Add a source here and it appears in the Command Centre.
ATTENTION_SOURCES = [
    ("qc_awaiting", "Quality", "Batches awaiting a QC decision", "medium",
     "pharma.qc.batch", [("state", "in", ("quarantine", "testing"))]),
    ("channel_issues", "Sales Channels", "Channel orders blocked by intake issues", "high",
     "pharma.channel.issue", [("state", "=", "open")]),
    ("settlement_variance", "Sales Channels", "Settlements with an unexplained difference", "high",
     "pharma.channel.settlement", [("state", "=", "draft"), ("difference", "!=", 0)]),
    ("cod_overdue", "Courier COD", "Overdue COD remittances", "high",
     "pharma.courier.shipment", [("cod_is_overdue", "=", True)]),
    ("recon_exceptions", "Reconciliation", "Open reconciliation exceptions", "high",
     "pharma.recon.exception", [("state", "in", ("open", "investigating"))]),
]
SEVERITY = [("high", "Act today"), ("medium", "This week")]


class PharmaAttention(models.TransientModel):
    _name = "pharma.attention"
    _description = "Command Centre: item needing attention"
    _order = "severity, department, id"

    key = fields.Char(required=True)
    department = fields.Char()
    label = fields.Char(required=True)
    severity = fields.Selection(SEVERITY, required=True)
    count = fields.Integer()
    res_model = fields.Char(required=True)
    domain = fields.Char(required=True)

    @api.model
    def _build_items(self):
        """Count each source with the caller's own rights. Zero counts and unavailable sources are left out."""
        items = []
        for key, department, label, severity, model, domain in ATTENTION_SOURCES:
            if model not in self.env:
                continue
            try:
                count = self.env[model].search_count(domain)
            except AccessError:
                continue
            if count:
                items.append({
                    "key": key, "department": department, "label": label, "severity": severity,
                    "count": count, "res_model": model, "domain": repr(domain),
                })
        return items

    @api.model
    def action_open_dashboard(self):
        """Rebuild the caller's lines and open them. Transient rows are private to the user who created them."""
        self.search([("create_uid", "=", self.env.uid)]).unlink()
        self.create(self._build_items())
        return {
            "type": "ir.actions.act_window",
            "name": _("Needs attention"),
            "res_model": self._name,
            "view_mode": "list",
            "domain": [("create_uid", "=", self.env.uid)],
            "target": "current",
        }

    def action_drill(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.label,
            "res_model": self.res_model,
            "view_mode": "list,form",
            "domain": ast.literal_eval(self.domain),
            "target": "current",
        }
