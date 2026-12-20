"""Department workspaces. Each role lists only the queues of its own work; each queue names the model, the records it
holds, what the user sees and the business actions allowed on them. Everything is read and run with the user's own
rights, so a workspace never shows or does more than the user could in the standard screens. Actions are the existing
business methods (their own checks still apply); a workspace only removes the screen-hopping around them."""
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_amount, format_date, formatLang

FIN = "pharma_core.group_pharma_finance"
QC_A = "pharma_quality_release.group_pharma_quality_analyst"
QC_Q = "pharma_quality_release.group_pharma_quality_approver"


def _q(key, title, hint, model, domain, columns, facts=(), actions=(), keep=None, tone="info", order=None):
    return {"key": key, "title": title, "hint": hint, "model": model, "domain": domain, "columns": columns,
            "facts": facts, "actions": actions, "keep": keep, "tone": tone, "order": order}


def _a(method, label, style="secondary", inputs=(), confirm=None, groups=None):
    """inputs: (field, label, kind) written on the record, with the user's rights, just before the method runs."""
    return {"method": method, "label": label, "style": style, "inputs": inputs, "confirm": confirm, "groups": groups}


ROLES = [
    {"key": "quality", "title": "Quality", "icon": "fa-flask",
     "groups": ["pharma_core.group_pharma_dept_quality", QC_A, QC_Q],
     "queues": [
         _q("qc_quarantine", "Lots in quarantine", "add test results, then start testing", "pharma.qc.batch",
            [("state", "=", "quarantine")], [("name", "Batch"), ("product_id", "Product"), ("lot_id", "Lot"),
                                             ("quantity", "Quantity")],
            [("create_uid", "Raised by"), ("create_date", "Received")],
            [_a("action_start_testing", "Start testing", "primary", groups=[QC_A]),
             _a("action_reject", "Reject lot", "danger", [("reject_reason", "Reason for rejection", "text")],
                groups=[QC_Q])], tone="warning"),
         _q("qc_testing", "Lots under test", "release when every test has passed", "pharma.qc.batch",
            [("state", "=", "testing")], [("name", "Batch"), ("product_id", "Product"), ("lot_id", "Lot"),
                                          ("quantity", "Quantity")],
            [("create_uid", "Raised by")],
            [_a("action_release", "Release lot", "primary", confirm=_("Release this lot for use and sale?"),
                groups=[QC_Q]),
             _a("action_reject", "Reject lot", "danger", [("reject_reason", "Reason for rejection", "text")],
                groups=[QC_Q])], tone="warning"),
     ]},
    {"key": "sales", "title": "Sales", "icon": "fa-shopping-cart",
     "groups": ["pharma_core.group_pharma_dept_sales"],
     "queues": [
         _q("so_quotes", "Channel orders to confirm", "the tax gate checks each product", "sale.order",
            [("state", "in", ("draft", "sent")), ("channel_id", "!=", False)],
            [("name", "Order"), ("channel_id", "Channel"), ("partner_id", "Customer"), ("amount_total", "Total")],
            [("channel_order_ref", "Channel reference"), ("date_order", "Order date")],
            [_a("action_confirm", "Confirm order", "primary")]),
         _q("intake", "Orders the intake refused", "fix the mapping, then close with a note", "pharma.channel.issue",
            [("state", "=", "open")], [("external_ref", "Channel order"), ("channel_id", "Channel"),
                                       ("kind", "Problem"), ("detail", "Detail")], (),
            [_a("action_close", "Close issue", "primary", [("note", "How it was resolved", "text")])], tone="danger"),
     ]},
    {"key": "logistics", "title": "Logistics", "icon": "fa-truck",
     "groups": ["pharma_core.group_pharma_dept_logistics"],
     "queues": [
         _q("pick_ready", "Deliveries to ship", "goods reserved and ready", "stock.picking",
            [("picking_type_code", "=", "outgoing"), ("state", "=", "assigned")],
            [("name", "Delivery"), ("partner_id", "Customer"), ("origin", "Order"), ("scheduled_date", "Scheduled")],
            (), [_a("button_validate", "Validate delivery", "primary")]),
         _q("uploads", "Courier uploads to process", "validate the rows, then build the parcels",
            "pharma.courier.statement", [("state", "in", ("draft", "validated"))],
            [("name", "Upload"), ("courier_id", "Courier"), ("statement_type", "Type"), ("state", "Status")], (),
            [_a("action_validate", "Validate rows", "secondary"), _a("action_build", "Build", "primary")]),
         _q("transit", "Parcels with the courier", "booked or in transit", "pharma.courier.shipment",
            [("state", "in", ("booked", "in_transit"))],
            [("tracking_number", "Tracking"), ("courier_id", "Courier"), ("order_ref", "Order"),
             ("cod_declared", "COD declared")], [("date_booked", "Booked"), ("destination_city", "City")], ()),
         _q("overdue", "Overdue courier cash", "chase the courier for the remittance", "pharma.courier.shipment",
            [("cod_is_overdue", "=", True)],
            [("tracking_number", "Tracking"), ("courier_id", "Courier"), ("cod_outstanding", "Outstanding"),
             ("cod_ageing_bucket", "Age")], [("date_delivered", "Delivered")], (), tone="danger"),
     ]},
    {"key": "finance", "title": "Finance", "icon": "fa-university", "groups": [FIN],
     "queues": [
         _q("collect", "Courier cash to book", "create the collection entry", "pharma.courier.shipment",
            [("payment_mode", "=", "cod"), ("state", "in", ("delivered", "returned")), ("cod_collected", ">", 0),
             ("collection_move_id", "=", False)],
            [("tracking_number", "Tracking"), ("courier_id", "Courier"), ("sale_order_id", "Order"),
             ("cod_collected", "Collected")], [("date_delivered", "Delivered"), ("state", "Parcel status")],
            [_a("action_create_collection_entry", "Create collection entry", "primary")],
            keep=lambda r: not r._collection_problem()),
         _q("apply_cod", "Courier cash to apply", "the entry is posted; settle the invoice", "pharma.courier.shipment",
            [("payment_mode", "=", "cod"), ("collection_move_id", "!=", False)],
            [("tracking_number", "Tracking"), ("sale_order_id", "Order"), ("cod_collected", "Collected"),
             ("invoice_residual", "Invoice open")], (),
            [_a("action_match_invoices", "Apply to invoice", "primary")],
            keep=lambda r: r.invoice_match_state == "unmatched", tone="danger"),
         _q("remit", "Courier slips to settle", "post the slip, then reconcile it", "pharma.courier.remittance",
            [("state", "in", ("draft", "posted")), ("run_id", "=", False)],
            [("slip_ref", "Slip"), ("courier_id", "Courier"), ("amount_net", "Net"), ("bank_amount", "At bank")],
            [("amount_gross", "Gross"), ("amount_deductions", "Deductions"), ("amount_bank_variance", "Bank variance")],
            [_a("action_post", "Post slip", "secondary"), _a("action_reconcile", "Reconcile", "primary")]),
         _q("stmt_confirm", "Marketplace statements to confirm", "match the bank, then confirm",
            "pharma.channel.settlement", [("state", "=", "draft")],
            [("name", "Statement"), ("channel_id", "Channel"), ("expected_net", "Expected net"),
             ("received_net", "Received")],
            [("gross_sales", "Gross"), ("commission", "Commission"), ("fees", "Fees"), ("withholding", "Tax withheld"),
             ("difference", "Difference")],
            [_a("action_match_bank", "Match to bank", "secondary"), _a("action_confirm", "Confirm", "primary")]),
         _q("stmt_book", "Statements to book and apply", "create the entry; apply it once posted",
            "pharma.channel.settlement", [("state", "=", "confirmed")],
            [("name", "Statement"), ("channel_id", "Channel"), ("received_net", "Received"),
             ("apply_state", "Invoices")], [("applied_amount", "Applied")],
            [_a("action_create_entry", "Create entry", "primary"),
             _a("action_apply_to_invoices", "Apply to invoices", "primary")],
            keep=lambda r: r.apply_state in ("no_entry", "open", "partial")),
         _q("refunds", "Return refunds to raise", "parcel came back after the cash was collected",
            "pharma.courier.shipment", [("state", "=", "returned"), ("payment_mode", "=", "cod")],
            [("tracking_number", "Tracking"), ("sale_order_id", "Order"), ("cod_collected", "Collected"),
             ("return_refund_state", "Refund")], (),
            [_a("action_create_return_refund", "Draft credit note", "primary")],
            keep=lambda r: r.return_refund_state == "to_refund", tone="warning"),
         _q("close", "Months to close", "drafts and open exceptions block the close", "pharma.period.close",
            [("state", "=", "open")], [("name", "Month"), ("draft_entry_count", "Draft entries"),
                                       ("open_exception_count", "Open exceptions")],
            [("lock_date", "Books locked up to")],
            [_a("action_close", "Close month", "primary", confirm=_("Close this month and lock the books up to its "
                                                                     "last day?"))], order="date_end"),
     ]},
    {"key": "tax", "title": "Tax", "icon": "fa-balance-scale",
     "groups": ["pharma_core.group_pharma_dept_tax", "pharma_core.group_pharma_tax_approver"],
     "queues": [
         _q("wht", "Withholding without evidence", "record the certificate or CPR", "pharma.wht.entry",
            [("state", "=", "open")],
            [("name", "Entry"), ("partner_id", "Agent"), ("tax_type", "Type"), ("amount", "Tax withheld")],
            [("authority", "Authority"), ("date", "Date"), ("base", "Amount taxed"), ("origin", "Source")],
            [_a("action_record_evidence", "Record evidence", "primary",
                [("evidence_ref", "Certificate or CPR number", "char"), ("evidence_date", "Certificate date", "date")])],
            tone="warning"),
         _q("rules", "Tax rules to approve", "a second person approves", "pharma.tax.rule", [("state", "=", "draft")],
            [("name", "Rule"), ("authority", "Authority"), ("tax_type", "Tax"), ("rate", "Rate %")],
            [("legal_ref", "Legal reference"), ("evidence_ref", "Evidence"), ("create_uid", "Drafted by")],
            [_a("action_approve", "Approve rule", "primary", groups=["pharma_core.group_pharma_tax_approver"])]),
         _q("skus", "Products waiting for tax approval", "a proposed class needs a second person",
            "product.template", [("sale_ok", "=", True), ("pharma_tax_status", "=", "pending_evidence"),
                                 ("pharma_tax_class", "!=", False)],
            [("name", "Product"), ("default_code", "SKU"), ("pharma_tax_class", "Proposed class")], (),
            [_a("action_pharma_approve_tax_class", "Approve class", "primary",
                groups=["pharma_core.group_pharma_tax_approver"])]),
     ]},
]


class PharmaWorkspace(models.AbstractModel):
    _name = "pharma.workspace"
    _description = "Pharma department workspaces"

    # ------------------------------------------------------------------ helpers
    def _roles(self):
        user = self.env.user
        admin = user.has_group("base.group_system") or user.has_group("pharma_core.group_pharma_dept_management")
        return [r for r in ROLES if admin or any(user.has_group(g) for g in r["groups"])]

    def _queue(self, key):
        for role in self._roles():
            for q in role["queues"]:
                if q["key"] == key:
                    return q
        raise AccessError(_("This work queue is not part of your workspace."))

    def _usable(self, q):
        Model = self.env.get(q["model"])
        return Model is not None and Model.has_access("read") and \
            all(f[0] in Model._fields for f in q["domain"] + list(q["columns"]) + list(q["facts"]))

    def _records(self, q, limit=None):
        records = self.env[q["model"]].search(q["domain"], order=q["order"] or None)
        if q["keep"]:
            records = records.filtered(q["keep"])
        return records[:limit] if limit else records

    def _fmt(self, rec, fname):
        field, value = rec._fields[fname], rec[fname]
        if field.type == "many2one":
            return value.display_name or ""
        if field.type == "selection":
            return dict(field._description_selection(self.env)).get(value, "") if value else ""
        if field.type == "monetary":
            currency = rec[field.get_currency_field(rec)] if field.get_currency_field(rec) else self.env.company.currency_id
            return format_amount(self.env, value or 0.0, currency or self.env.company.currency_id)
        if field.type == "date":
            return format_date(self.env, value) if value else ""
        if field.type == "datetime":
            return format_date(self.env, fields.Datetime.context_timestamp(rec, value)) if value else ""
        if field.type == "float":
            return formatLang(self.env, value or 0.0)
        if field.type == "boolean":
            return _("Yes") if value else _("No")
        return value if value not in (False, None) else ""

    def _actions_for(self, q):
        user = self.env.user
        return [{"method": a["method"], "label": _(a["label"]), "style": a["style"], "confirm": a["confirm"],
                 "inputs": [{"field": f, "label": _(lbl), "kind": k} for f, lbl, k in a["inputs"]]}
                for a in q["actions"] if not a["groups"] or user.has_group("base.group_system")
                or any(user.has_group(g) for g in a["groups"])]

    # ------------------------------------------------------------------ API
    @api.model
    def get_roles(self):
        out = []
        for role in self._roles():
            queues = []
            for q in role["queues"]:
                if not self._usable(q):
                    continue
                count = len(self._records(q)) if q["keep"] else self.env[q["model"]].search_count(q["domain"])
                queues.append({"key": q["key"], "title": _(q["title"]), "hint": _(q["hint"]), "count": count,
                               "tone": q["tone"] if count else "quiet"})
            if queues:
                out.append({"key": role["key"], "title": _(role["title"]), "icon": role["icon"], "queues": queues,
                            "count": sum(x["count"] for x in queues)})
        return {"roles": out, "user": self.env.user.name, "company": self.env.company.name,
                "overview": self.env.user.has_group("base.group_system")
                or self.env.user.has_group("pharma_core.group_pharma_dept_management")}

    @api.model
    def get_items(self, queue_key, limit=80):
        q = self._queue(queue_key)
        if not self._usable(q):
            raise AccessError(_("You cannot read these records."))
        items = []
        for rec in self._records(q, limit=limit):
            items.append({
                "id": rec.id, "name": rec.display_name,
                "cells": [self._fmt(rec, f) for f, _l in q["columns"]],
                "facts": [{"label": _(lbl), "value": self._fmt(rec, f)} for f, lbl in list(q["columns"]) + list(q["facts"])],
            })
        return {"key": q["key"], "title": _(q["title"]), "hint": _(q["hint"]), "model": q["model"],
                "columns": [_(lbl) for _f, lbl in q["columns"]], "items": items, "actions": self._actions_for(q)}

    @api.model
    def run_action(self, queue_key, record_id, method, values=None):
        """Run one allowed business method on one record of the queue, as the user. Inputs declared for that action
        are written first; anything else in `values` is ignored."""
        q = self._queue(queue_key)
        action = next((a for a in self._actions_for(q) if a["method"] == method), None)
        if not action:
            raise AccessError(_("That action is not available in this queue."))
        record = self.env[q["model"]].search(q["domain"] + [("id", "=", int(record_id))])
        if not record:
            raise UserError(_("This item has already moved on. Refresh the list."))
        allowed = {i["field"] for i in action["inputs"]}
        vals = {k: v for k, v in (values or {}).items() if k in allowed}
        missing = [i["label"] for i in action["inputs"] if not str(vals.get(i["field"]) or "").strip()]
        if missing:
            raise UserError(_("Fill in: %s.", ", ".join(missing)))
        if vals:
            record.write(vals)
        result = getattr(record, method)()
        if isinstance(result, dict) and result.get("type") in ("ir.actions.act_window", "ir.actions.client"):
            if result.get("type") == "ir.actions.client" and result.get("tag") == "display_notification":
                return {"done": True}
            return {"done": True, "action": result}
        return {"done": True}
