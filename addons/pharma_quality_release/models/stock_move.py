from odoo import models


class StockMove(models.Model):
    _inherit = "stock.move"

    def _action_done(self, cancel_backorder=False):
        moves = super()._action_done(cancel_backorder=cancel_backorder)
        moves._pharma_open_qc_batches()
        return moves

    def _pharma_open_qc_batches(self):
        """Every lot of a QC-required product that arrives from a supplier or from production starts in quarantine."""
        Batch = self.env["pharma.qc.batch"]
        for move in self.filtered(lambda m: m.state == "done" and m.product_id.product_tmpl_id.pharma_qc_required):
            if move.location_id.usage not in ("supplier", "production") or move.location_dest_id.usage != "internal":
                continue
            quantities = {}
            for line in move.move_line_ids.filtered("lot_id"):
                quantities[line.lot_id] = quantities.get(line.lot_id, 0.0) + line.quantity
            for lot, qty in quantities.items():
                # sudo(): the person receiving goods usually has no Quality rights. The record is created in
                # quarantine only and keeps the real user as creator, so that user can never release it
                # (maker-checker). The lookup is by lot, so repeating a receipt creates nothing new.
                if not Batch.sudo().search_count([("lot_id", "=", lot.id)]):
                    Batch.sudo().create({
                        "product_id": move.product_id.id, "lot_id": lot.id, "quantity": qty,
                        "company_id": move.company_id.id,
                    })
