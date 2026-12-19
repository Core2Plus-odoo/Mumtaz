from odoo import _, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _check_qc_release(self):
        """Refuse an outgoing delivery that contains a QC-required lot without a released batch record."""
        # sudo: warehouse staff validate deliveries and are not in Quality. Only a yes/no count is read.
        released = self.env["pharma.qc.batch"].sudo()
        for picking in self.filtered(lambda p: p.picking_type_code == "outgoing"):
            lines = picking.move_line_ids.filtered(
                lambda ml: ml.product_id.product_tmpl_id.pharma_qc_required)
            for line in lines:
                if not line.lot_id:
                    raise UserError(_("%(product)s needs a lot with a released quality batch before delivery.",
                                      product=line.product_id.display_name))
                ok = released.search_count([("lot_id", "=", line.lot_id.id), ("state", "=", "released")])
                if not ok:
                    raise UserError(_("Lot %(lot)s of %(product)s is not released by Quality.",
                                      lot=line.lot_id.name, product=line.product_id.display_name))

    def button_validate(self):
        self._check_qc_release()
        return super().button_validate()
