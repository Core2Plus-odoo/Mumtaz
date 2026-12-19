from odoo import _, fields, models
from odoo.exceptions import UserError


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    def _pharma_check_materials(self):
        """Refuse to complete an order that consumed a QC-required material lot which Quality has not released, or
        any lot that has expired."""
        # sudo: production staff are not in Quality. Only a yes/no count of released batch records is read.
        Batch = self.env["pharma.qc.batch"].sudo()
        now = fields.Datetime.now()
        for order in self:
            for line in order.move_raw_ids.move_line_ids.filtered(lambda l: l.quantity > 0):
                product, lot = line.product_id, line.lot_id
                if lot and lot.expiration_date and lot.expiration_date < now:
                    raise UserError(_("Lot %(lot)s of %(product)s has expired and cannot be used in production.",
                                      lot=lot.name, product=product.display_name))
                if not product.product_tmpl_id.pharma_qc_required:
                    continue
                if not lot:
                    raise UserError(_("%(product)s needs a lot released by Quality before it is used in production.",
                                      product=product.display_name))
                if not Batch.search_count([("lot_id", "=", lot.id), ("state", "=", "released")]):
                    raise UserError(_("Lot %(lot)s of %(product)s is not released by Quality and cannot be used in "
                                      "production.", lot=lot.name, product=product.display_name))

    def button_mark_done(self):
        self._pharma_check_materials()
        return super().button_mark_done()
