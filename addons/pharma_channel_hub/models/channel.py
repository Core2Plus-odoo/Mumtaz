from odoo import _, fields, models
from odoo.exceptions import UserError

CHANNEL_TYPES = [
    ("store", "Online store"),
    ("website", "Own website"),
    ("marketplace_dropship", "Marketplace: dropship"),
    ("marketplace_express", "Marketplace: express"),
    ("b2b", "B2B / distributor"),
]


class PharmaChannel(models.Model):
    _name = "pharma.channel"
    _description = "Sales channel"
    _order = "name"

    name = fields.Char(required=True)
    code = fields.Char(required=True, help="Short stable code, for example used in order references.")
    channel_type = fields.Selection(CHANNEL_TYPES, required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    listing_ids = fields.One2many("pharma.channel.listing", "channel_id")

    _code_unique = models.Constraint("UNIQUE(code, company_id)", "Channel codes must be unique per company.")

    def _open_issue(self, external_ref, kind, detail):
        """One open issue per (channel, order, kind, detail); repeating an intake never duplicates it."""
        Issue = self.env["pharma.channel.issue"]
        existing = Issue.search([
            ("channel_id", "=", self.id), ("external_ref", "=", external_ref),
            ("kind", "=", kind), ("detail", "=", detail), ("state", "=", "open")], limit=1)
        return existing or Issue.create({
            "channel_id": self.id, "external_ref": external_ref, "kind": kind, "detail": detail})

    def ingest_order(self, external_ref, partner, lines, date_order=None):
        """Create a draft quotation from a channel order, once.

        lines: list of dicts {"external_sku", "qty", "price_unit"}. Returns the sale.order, or an empty
        recordset when the order was blocked (an intake issue is open). Never confirms the order.
        """
        self.ensure_one()
        if not external_ref:
            raise UserError(_("A channel order needs its external reference."))
        Order = self.env["sale.order"]
        existing = Order.search([("channel_id", "=", self.id), ("channel_order_ref", "=", external_ref)], limit=1)
        if existing:
            return existing
        Listing = self.env["pharma.channel.listing"]
        order_lines, missing = [], []
        for line in lines:
            listing = Listing.search([("channel_id", "=", self.id), ("external_sku", "=", line["external_sku"])], limit=1)
            if not listing:
                missing.append(line["external_sku"])
                continue
            order_lines.append((0, 0, {
                "product_id": listing.product_id.id,
                "product_uom_qty": line["qty"],
                "price_unit": line["price_unit"],
            }))
        if missing:
            for sku in missing:
                self._open_issue(external_ref, "unmapped_sku", sku)
            return Order
        if not order_lines:
            self._open_issue(external_ref, "empty_order", "no lines")
            return Order
        vals = {
            "partner_id": partner.id, "channel_id": self.id, "channel_order_ref": external_ref,
            "order_line": order_lines, "company_id": self.company_id.id,
        }
        if date_order:
            vals["date_order"] = date_order
        return Order.create(vals)


class PharmaChannelListing(models.Model):
    _name = "pharma.channel.listing"
    _description = "Channel listing: channel SKU to master product"
    _order = "channel_id, external_sku"

    channel_id = fields.Many2one("pharma.channel", required=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", related="channel_id.company_id", store=True, index=True)
    external_sku = fields.Char(required=True)
    product_id = fields.Many2one("product.product", required=True, ondelete="restrict")
    active = fields.Boolean(default=True)

    _sku_unique = models.Constraint("UNIQUE(channel_id, external_sku)", "This channel SKU is already mapped.")
    _product_unique = models.Constraint(
        "UNIQUE(channel_id, product_id)", "This product already has a listing on the channel.")


class PharmaChannelIssue(models.Model):
    _name = "pharma.channel.issue"
    _description = "Channel intake issue"
    _inherit = ["mail.thread"]
    _order = "id desc"

    channel_id = fields.Many2one("pharma.channel", required=True, ondelete="cascade")
    company_id = fields.Many2one("res.company", related="channel_id.company_id", store=True, index=True)
    external_ref = fields.Char(string="Channel order", required=True)
    kind = fields.Selection([("unmapped_sku", "Unmapped SKU"), ("empty_order", "Empty order")], required=True)
    detail = fields.Char()
    state = fields.Selection([("open", "Open"), ("closed", "Closed")], default="open", required=True, tracking=True)
    note = fields.Text(string="Resolution note")

    def action_close(self):
        for issue in self:
            if not (issue.note or "").strip():
                raise UserError(_("Write how the issue was resolved before closing it."))
            issue.state = "closed"
