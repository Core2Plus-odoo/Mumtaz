from odoo import _, fields, models

# The order's journey, left to right. Each step opens the real records behind it.
STEPS = ("order", "invoice", "delivery", "cash", "settled")
CASH_LABEL = {"cod": "Courier cash", "channel": "Channel payout", "direct": "Customer payment"}
CASH_DONE = ("to_apply", "settled")


class SaleOrder(models.Model):
    _inherit = "sale.order"

    pharma_journey = fields.Json(compute="_compute_pharma_journey", string="Order Journey")

    def _compute_pharma_journey(self):
        # sudo: one summary row of an order the user is already reading; the board itself stays restricted
        rows = {r.order_id.id: r for r in self.env["pharma.order.settlement"].sudo().search(
            [("order_id", "in", self.ids)])} if self.ids else {}
        for order in self:
            row = rows.get(order.id)
            if not row:
                order.pharma_journey = False
                continue
            # without a courier parcel, the warehouse transfers say whether the goods left
            pickings = order.picking_ids.filtered(lambda p: p.state != "cancel") if "picking_ids" in order._fields \
                else self.env["sale.order"]
            shipped = all(p.state == "done" for p in pickings)
            done = {
                "order": True,
                "invoice": row.stage != "not_invoiced",
                "delivery": row.logistics_state == "delivered" or (row.parcel_count == 0 and shipped),
                "cash": row.stage in CASH_DONE,
                "settled": row.stage == "settled",
            }
            labels = {"order": _("Order"), "invoice": _("Invoice"), "delivery": _("Delivery"),
                      "cash": _(CASH_LABEL[row.route]), "settled": _("Settled")}
            hints = {
                "order": order.name,
                "invoice": _("%s open", row.currency_id.format(row.amount_residual)) if done["invoice"]
                and not done["settled"] else "",
                "delivery": dict(row._fields["logistics_state"]._description_selection(self.env))[row.logistics_state]
                if row.parcel_count else (_("Shipped") if pickings and shipped else _("Not shipped yet") if pickings
                                          else ""),
                "cash": dict(row._fields["stage"]._description_selection(self.env))[row.stage]
                if not done["settled"] else "",
                "settled": "",
            }
            current = next((s for s in STEPS if not done[s]), None)
            steps = []
            for key in STEPS:
                state = "done" if done[key] else "current" if key == current else "todo"
                if key == "delivery" and row.logistics_state == "returned":
                    state = "alert"
                steps.append({"key": key, "label": labels[key], "hint": hints[key], "state": state})
            order.pharma_journey = {"order_id": order.id, "steps": steps}

    def action_pharma_journey_open(self, step):
        """Open the records behind one step of the journey, with the user's own rights."""
        self.ensure_one()

        def window(name, model, ids):
            action = {"type": "ir.actions.act_window", "name": name, "res_model": model, "target": "current",
                      "domain": [("id", "in", ids)], "views": [[False, "list"], [False, "form"]]}
            if len(ids) == 1:
                action.update({"res_id": ids[0], "views": [[False, "form"]]})
            return action

        parcels = self.env["pharma.courier.shipment"].search([("sale_order_id", "=", self.id)])
        if step == "invoice":
            return window(_("Invoices of %s", self.name), "account.move", self.invoice_ids.ids)
        if step == "delivery":
            if parcels:
                return window(_("Parcels of %s", self.name), "pharma.courier.shipment", parcels.ids)
            if "picking_ids" in self._fields:   # only when the inventory link to sales is installed
                return window(_("Deliveries of %s", self.name), "stock.picking", self.picking_ids.ids)
            return window(self.name, "sale.order", [self.id])
        if step == "cash":
            if parcels:
                slips = self.env["pharma.courier.remittance.line"].search([("shipment_id", "in", parcels.ids)])
                if slips:
                    return window(_("Courier remittances of %s", self.name), "pharma.courier.remittance",
                                  slips.remittance_id.ids)
                return window(_("Parcels of %s", self.name), "pharma.courier.shipment", parcels.ids)
            lines = self.env["pharma.channel.settlement.line"].search([("sale_order_id", "=", self.id)])
            if lines:
                return window(_("Channel statements of %s", self.name), "pharma.channel.settlement",
                              lines.settlement_id.ids)
            return window(_("Invoices of %s", self.name), "account.move", self.invoice_ids.ids)
        if step == "settled":
            return window(_("Settlement of %s", self.name), "pharma.order.settlement", [self.id])
        return window(self.name, "sale.order", [self.id])


class PharmaCourierShipment(models.Model):
    _inherit = "pharma.courier.shipment"

    pharma_journey = fields.Json(related="sale_order_id.pharma_journey", string="Order Journey")
