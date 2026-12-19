from odoo import _, models
from odoo.exceptions import UserError

QUARANTINE = "pharma_quality_release.stock_location_returns_quarantine"
APPROVER = "pharma_quality_release.group_pharma_quality_approver"


class StockReturnPickingLine(models.TransientModel):
    _inherit = "stock.return.picking.line"

    def _prepare_move_default_values(self, new_picking):
        """Goods of a QC-required product that a customer sends back never return to sellable stock directly:
        they arrive in Returns Quarantine and stay there until Quality decides."""
        vals = super()._prepare_move_default_values(new_picking)
        quarantine = self.env.ref(QUARANTINE, raise_if_not_found=False)
        from_customer = self.move_id.location_dest_id.usage == "customer"
        if quarantine and from_customer and self.product_id.product_tmpl_id.pharma_qc_required:
            vals["location_dest_id"] = quarantine.id
        return vals


class StockMoveReturnQuarantine(models.Model):
    _inherit = "stock.move"

    def _pharma_check_quarantine_exit(self):
        """Only a QA Release Approver may move goods out of Returns Quarantine into another stock location.
        Scrapping or sending them back out of the company needs no Quality decision."""
        quarantine = self.env.ref(QUARANTINE, raise_if_not_found=False)
        if not quarantine or self.env.su or self.env.user.has_group(APPROVER):
            return
        for move in self:
            leaving = move.location_id._child_of(quarantine) and not move.location_dest_id._child_of(quarantine)
            if leaving and move.location_dest_id.usage == "internal":
                raise UserError(_(
                    "%(product)s is in Returns Quarantine. Only a QA Release Approver can put returned goods "
                    "back into stock.", product=move.product_id.display_name))

    def _action_done(self, cancel_backorder=False):
        self._pharma_check_quarantine_exit()
        return super()._action_done(cancel_backorder=cancel_backorder)
