from odoo import _, api, fields, models

# The business chain, left to right. Each step lists its tiles:
# (key, title, hint, model, domain, tone). A tile shows only when the user may read its model, and its number is
# counted with the user's own rights, so every department gets its own launchpad from the same definition.
CHAIN = [
    ("procure", "Procure", [
        ("po_open", "Purchase orders", "confirmed, goods on the way", "purchase.order", [("state", "=", "purchase")], "info"),
        ("receipts", "Receipts to process", "arrived or expected", "stock.picking",
         [("picking_type_code", "=", "incoming"), ("state", "in", ("assigned", "confirmed"))], "info"),
    ]),
    ("quality", "Quality", [
        ("qc_wait", "Batches awaiting a decision", "in quarantine or testing", "pharma.qc.batch",
         [("state", "in", ("quarantine", "testing"))], "warning"),
        ("qc_rejected", "Rejected batches", "never to be shipped", "pharma.qc.batch", [("state", "=", "rejected")], "danger"),
    ]),
    ("make", "Make", [
        ("mo_open", "Manufacturing orders", "confirmed or in progress", "mrp.production",
         [("state", "in", ("confirmed", "progress", "to_close"))], "info"),
    ]),
    ("sell", "Sell", [
        ("quotes", "Channel quotations", "ingested, not confirmed", "sale.order",
         [("state", "in", ("draft", "sent")), ("channel_id", "!=", False)], "info"),
        ("issues", "Intake issues", "orders the system refused", "pharma.channel.issue", [("state", "=", "open")], "danger"),
    ]),
    ("deliver", "Deliver", [
        ("ship_ready", "Deliveries ready", "reserved, waiting to ship", "stock.picking",
         [("picking_type_code", "=", "outgoing"), ("state", "=", "assigned")], "info"),
        ("transit", "Parcels in transit", "with the courier", "pharma.courier.shipment",
         [("state", "in", ("booked", "in_transit"))], "info"),
    ]),
    ("collect", "Collect", [
        ("cod_overdue", "Overdue courier cash", "past the remittance cycle", "pharma.courier.shipment",
         [("cod_is_overdue", "=", True)], "danger"),
        ("with_courier", "Orders with cash at the courier", "delivered, not remitted", "pharma.order.settlement",
         [("stage", "=", "with_courier")], "warning"),
        ("await_channel", "Orders awaiting a payout", "marketplace has not paid", "pharma.order.settlement",
         [("stage", "=", "awaiting_channel")], "warning"),
    ]),
    ("settle", "Settle", [
        ("to_apply", "Money not applied", "received, invoice still open", "pharma.order.settlement",
         [("stage", "=", "to_apply")], "danger"),
        ("statements", "Draft statements", "marketplace settlements to confirm", "pharma.channel.settlement",
         [("state", "=", "draft")], "info"),
        ("exceptions", "Reconciliation exceptions", "open or under investigation", "pharma.recon.exception",
         [("state", "in", ("open", "investigating"))], "warning"),
    ]),
    ("tax", "Tax", [
        ("unclassified", "Products without a tax class", "cannot be sold", "product.template",
         [("sale_ok", "=", True), ("pharma_tax_status", "!=", "approved")], "warning"),
        ("wht_open", "Withholding without evidence", "certificate or receipt missing", "pharma.wht.entry",
         [("state", "=", "open")], "warning"),
        ("rules_draft", "Tax rules to approve", "drafted, waiting for the approver", "pharma.tax.rule",
         [("state", "=", "draft")], "info"),
    ]),
    ("close", "Close", [
        ("drafts", "Draft journal entries", "to post before month end", "account.move", [("state", "=", "draft")], "info"),
        ("months", "Months open", "close records not locked", "pharma.period.close", [("state", "=", "open")], "info"),
    ]),
]


class PharmaLaunchpad(models.AbstractModel):
    _name = "pharma.launchpad"
    _description = "Pharma launchpad: role-based home screen"

    @api.model
    def get_data(self):
        user = self.env.user
        steps = []
        for key, title, tiles in CHAIN:
            shown = []
            for tkey, ttitle, hint, model, domain, tone in tiles:
                if model not in self.env:
                    continue
                Model = self.env[model]
                if not Model.has_access("read") or any(f[0].split(".")[0] not in Model._fields for f in domain):
                    continue
                count = Model.search_count(domain)
                shown.append({
                    "key": tkey, "title": _(ttitle), "hint": _(hint), "value": count,
                    "tone": tone if count else "quiet",
                    "action": {"type": "ir.actions.act_window", "name": _(ttitle), "res_model": model,
                               "domain": domain, "views": [[False, "list"], [False, "form"]], "target": "current"},
                })
            if shown:
                steps.append({"key": key, "title": _(title), "tiles": shown,
                              "waiting": sum(t["value"] for t in shown if t["tone"] in ("danger", "warning"))})
        attention = self.env["pharma.attention"]._launchpad_lines()
        company = self.env.company
        return {
            "user": user.name, "company": company.name,
            "today": fields.Date.to_string(fields.Date.context_today(self)),
            "locked_to": fields.Date.to_string(company.fiscalyear_lock_date)
            if "fiscalyear_lock_date" in company._fields and company.sudo().fiscalyear_lock_date else False,
            "steps": steps, "attention": attention,
        }
