import ast

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

# Add a source here and it appears in the Command Centre.
# key, department, label, severity, model, domain, departments that own the line (Management and Auditor see all)
SEE_ALL = ("pharma_core.group_pharma_dept_management", "pharma_auditor.group_pharma_auditor")
ATTENTION_SOURCES = [
    ("qc_awaiting", "Quality", "Batches awaiting a QC decision", "medium",
     "pharma.qc.batch", [("state", "in", ("quarantine", "testing"))],
     ("pharma_core.group_pharma_dept_quality",)),
    ("channel_issues", "Sales Channels", "Channel orders blocked by intake issues", "high",
     "pharma.channel.issue", [("state", "=", "open")],
     ("pharma_core.group_pharma_dept_sales", "pharma_core.group_pharma_finance")),
    ("settlement_variance", "Sales Channels", "Settlements with an unexplained difference", "high",
     "pharma.channel.settlement", [("state", "=", "draft"), ("difference", "!=", 0)],
     ("pharma_core.group_pharma_dept_sales", "pharma_core.group_pharma_finance")),
    ("cod_overdue", "Courier COD", "Overdue COD remittances", "high",
     "pharma.courier.shipment", [("cod_is_overdue", "=", True)],
     ("pharma_core.group_pharma_dept_logistics", "pharma_core.group_pharma_finance")),
    ("recon_exceptions", "Reconciliation", "Open reconciliation exceptions", "high",
     "pharma.recon.exception", [("state", "in", ("open", "investigating"))],
     ("pharma_core.group_pharma_finance",)),
    ("to_apply", "Finance", "Money received, not applied to the invoice", "high", "pharma.order.settlement",
     [("stage", "=", "to_apply")],
     ("pharma_core.group_pharma_finance",)),
    ("awaiting_channel", "Finance", "Orders waiting for a channel payout", "medium", "pharma.order.settlement",
     [("stage", "=", "awaiting_channel")],
     ("pharma_core.group_pharma_finance",)),
    ("wht_no_evidence", "Tax", "Tax withheld from us without a certificate", "medium", "pharma.wht.entry",
     [("direction", "=", "suffered"), ("state", "=", "open")],
     ("pharma_core.group_pharma_dept_tax", "pharma_core.group_pharma_finance")),
    ("wht_to_deposit", "Tax", "Tax we withheld without a deposit receipt", "high", "pharma.wht.entry",
     [("direction", "=", "deducted"), ("state", "=", "open")],
     ("pharma_core.group_pharma_dept_tax", "pharma_core.group_pharma_finance")),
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
        user = self.env.user
        for key, department, label, severity, model, domain, owners in ATTENTION_SOURCES:
            if model not in self.env:
                continue
            # a group of a module that is not installed simply does not count
            groups = [g for g in owners + SEE_ALL if self.env.ref(g, raise_if_not_found=False)]
            if not self.env.su and not any(user.has_group(g) for g in groups):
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
    def _launchpad_lines(self):
        """The same lines, shaped for the launchpad: each carries the action that opens its records."""
        order = {"high": 0, "medium": 1, "low": 2}
        lines = [{
            "key": item["key"], "department": item["department"], "label": item["label"],
            "severity": item["severity"], "count": item["count"],
            "action": {"type": "ir.actions.act_window", "name": item["label"], "res_model": item["res_model"],
                       "domain": ast.literal_eval(item["domain"]), "views": [[False, "list"], [False, "form"]],
                       "target": "current"},
        } for item in self._build_items()]
        return sorted(lines, key=lambda l: (order.get(l["severity"], 9), -l["count"]))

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
