from odoo import api, fields, models


class PharmaLotRecall(models.TransientModel):
    """A recall does not stop at one lot: a bad material lot recalls every finished lot made from it."""
    _inherit = "pharma.lot.recall"

    made_from_lot_ids = fields.Many2many("stock.lot", compute="_compute_genealogy", string="Made From")
    used_in_lot_ids = fields.Many2many("stock.lot", compute="_compute_genealogy", string="Used To Make")
    downstream_shipped_qty = fields.Float(compute="_compute_genealogy", digits="Product Unit",
                                          string="Shipped Inside Other Lots")
    downstream_customer_count = fields.Integer(compute="_compute_genealogy", string="Customers Reached Through Them")

    @api.depends("lot_id")
    def _compute_genealogy(self):
        # sudo: same reason as the base trace. Lot names and totals only; no stock document is opened here.
        Line = self.env["stock.move.line"].sudo()
        for rec in self:
            lines = Line.search([("lot_id", "=", rec.lot_id.id), ("state", "=", "done")]) if rec.lot_id else Line
            rec.made_from_lot_ids = (lines.consume_line_ids.lot_id - rec.lot_id).ids
            made = lines.produce_line_ids.lot_id - rec.lot_id
            rec.used_in_lot_ids = made.ids
            shipped = Line.search([("lot_id", "in", made.ids), ("state", "=", "done"),
                                   ("picking_code", "=", "outgoing")]) if made else Line
            rec.downstream_shipped_qty = sum(shipped.mapped("quantity"))
            rec.downstream_customer_count = len(shipped.picking_id.partner_id)
