from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    channel_id = fields.Many2one("pharma.channel", string="Sales channel", index=True, copy=False,
                                 ondelete="restrict")
    channel_order_ref = fields.Char(string="Channel order reference", index=True, copy=False)

    _channel_ref_unique = models.Constraint(
        "UNIQUE(channel_id, channel_order_ref)", "This channel order was already ingested.")
