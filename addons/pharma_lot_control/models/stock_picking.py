from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _check_qc_release(self):
        """Extends the quality gate: an expired lot is never delivered, whatever the product's QC flag."""
        super()._check_qc_release()
        now = fields.Datetime.now()
        for picking in self.filtered(lambda p: p.picking_type_code == "outgoing"):
            for line in picking.move_line_ids:
                lot = line.lot_id
                if lot and lot.expiration_date and lot.expiration_date <= now:
                    raise UserError(_("Lot %(lot)s of %(product)s expired on %(date)s and cannot be delivered.",
                                      lot=lot.name, product=line.product_id.display_name,
                                      date=fields.Date.to_string(lot.expiration_date)))
