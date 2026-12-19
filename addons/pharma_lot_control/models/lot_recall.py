from odoo import _, api, fields, models


class PharmaLotRecall(models.TransientModel):
    _name = "pharma.lot.recall"
    _description = "Recall trace for a lot"

    lot_id = fields.Many2one("stock.lot", required=True)
    product_id = fields.Many2one("product.product", related="lot_id.product_id")
    expiration_date = fields.Datetime(related="lot_id.expiration_date")
    shipped_qty = fields.Float(compute="_compute_trace", digits="Product Unit")
    customer_count = fields.Integer(compute="_compute_trace")
    on_hand_qty = fields.Float(compute="_compute_trace", digits="Product Unit")
    qc_state = fields.Char(compute="_compute_trace", string="Quality status")

    def _shipments(self):
        self.ensure_one()
        return self.env["stock.move.line"].search([
            ("lot_id", "=", self.lot_id.id), ("state", "=", "done"), ("picking_code", "=", "outgoing")])

    @api.depends("lot_id")
    def _compute_trace(self):
        for rec in self:
            # sudo(): the recall officer may lack stock rights. Only aggregate figures are exposed here; the
            # shipment list opened by action_shipments still follows the user's own access rights.
            lines = rec.sudo()._shipments() if rec.lot_id else self.env["stock.move.line"]
            rec.shipped_qty = sum(lines.mapped("quantity"))
            rec.customer_count = len(lines.picking_id.partner_id)
            quants = self.env["stock.quant"].sudo().search([
                ("lot_id", "=", rec.lot_id.id), ("location_id.usage", "=", "internal")]) if rec.lot_id \
                else self.env["stock.quant"]
            rec.on_hand_qty = sum(quants.mapped("quantity"))
            batch = self.env["pharma.qc.batch"].sudo().search([("lot_id", "=", rec.lot_id.id)], limit=1) \
                if rec.lot_id else self.env["pharma.qc.batch"]
            rec.qc_state = dict(batch._fields["state"].selection).get(batch.state) if batch else _("No batch record")

    def action_shipments(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Shipments of lot %s", self.lot_id.name),
            "res_model": "stock.move.line",
            "view_mode": "list,form",
            "domain": [("lot_id", "=", self.lot_id.id), ("state", "=", "done"), ("picking_code", "=", "outgoing")],
        }
