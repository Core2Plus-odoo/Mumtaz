from odoo import _, fields, models, tools

STAGES = [
    ("not_invoiced", "Not invoiced"),
    ("awaiting_delivery", "With the courier, not delivered"),
    ("with_courier", "Delivered, cash still with the courier"),
    ("awaiting_channel", "Waiting for the channel payout"),
    ("awaiting_payment", "Waiting for customer payment"),
    ("to_apply", "Money received, not applied to the invoice"),
    ("returned", "Returned"),
    ("settled", "Settled"),
]
ROUTES = [("cod", "Cash on delivery"), ("channel", "Marketplace payout"), ("direct", "Direct payment")]
LOGISTICS = [("none", "No parcel"), ("in_transit", "In transit"), ("delivered", "Delivered"), ("returned", "Returned")]


class PharmaOrderSettlement(models.Model):
    """One row per confirmed sale order. A database view: read-only, always current, nothing stored."""
    _name = "pharma.order.settlement"
    _description = "Order settlement board"
    _auto = False
    _order = "date_order desc, id desc"
    _rec_name = "order_id"

    order_id = fields.Many2one("sale.order", string="Order", readonly=True)
    date_order = fields.Datetime(readonly=True)
    days_open = fields.Integer(string="Days Since Order", readonly=True, aggregator="avg")
    partner_id = fields.Many2one("res.partner", string="Customer", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one("res.currency", readonly=True)
    channel_id = fields.Many2one("pharma.channel", string="Sales Channel", readonly=True)
    route = fields.Selection(ROUTES, string="Paid Through", readonly=True)
    stage = fields.Selection(STAGES, string="Where It Stands", readonly=True)
    logistics_state = fields.Selection(LOGISTICS, string="Delivery", readonly=True)
    parcel_count = fields.Integer(string="Parcels", readonly=True)
    amount_order = fields.Monetary(string="Order Total", readonly=True)
    amount_invoiced = fields.Monetary(string="Invoiced", readonly=True)
    amount_residual = fields.Monetary(string="Invoice Still Open", readonly=True)
    cod_collected = fields.Monetary(string="Collected by Courier", readonly=True)
    cod_net_received = fields.Monetary(string="Remitted by Courier (net)", readonly=True)
    cod_outstanding = fields.Monetary(string="Cash Still with Courier", readonly=True)
    channel_settled = fields.Monetary(string="Paid by Channel (net)", readonly=True)
    channel_pending = fields.Monetary(string="On a Draft Statement (net)", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, "pharma_channel_performance")   # it reads this view
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE VIEW pharma_order_settlement AS
            WITH inv_moves AS (
                SELECT DISTINCT sol.order_id, aml.move_id
                  FROM sale_order_line_invoice_rel rel
                  JOIN sale_order_line sol ON sol.id = rel.order_line_id
                  JOIN account_move_line aml ON aml.id = rel.invoice_line_id
            ), inv AS (
                SELECT im.order_id, COUNT(*) AS n,
                       SUM(am.amount_total_signed) AS total, SUM(am.amount_residual_signed) AS residual
                  FROM inv_moves im JOIN account_move am ON am.id = im.move_id
                 WHERE am.state = 'posted' AND am.move_type IN ('out_invoice', 'out_refund')
                 GROUP BY im.order_id
            ), ship AS (
                SELECT sale_order_id AS order_id, COUNT(*) AS n,
                       BOOL_OR(state = 'returned') AS any_returned,
                       BOOL_AND(state = 'delivered') AS all_delivered,
                       BOOL_OR(payment_mode = 'cod') AS any_cod,
                       SUM(cod_collected) AS collected, SUM(cod_net_received) AS net_received,
                       SUM(cod_outstanding) AS outstanding
                  FROM pharma_courier_shipment
                 WHERE sale_order_id IS NOT NULL AND state <> 'cancelled'
                 GROUP BY sale_order_id
            ), chan AS (
                SELECT sale_order_id AS order_id,
                       SUM(net) FILTER (WHERE settlement_state = 'confirmed') AS settled,
                       SUM(net) FILTER (WHERE settlement_state = 'draft') AS pending
                  FROM pharma_channel_settlement_line
                 WHERE sale_order_id IS NOT NULL
                 GROUP BY sale_order_id
            ), base AS (
                SELECT so.id, so.date_order, so.partner_id, so.company_id, co.currency_id, so.channel_id,
                       so.amount_total AS amount_order,
                       COALESCE(inv.n, 0) AS inv_n,
                       COALESCE(inv.total, 0) AS amount_invoiced,
                       COALESCE(inv.residual, 0) AS amount_residual,
                       COALESCE(ship.n, 0) AS parcel_count,
                       COALESCE(ship.any_returned, FALSE) AS any_returned,
                       COALESCE(ship.all_delivered, FALSE) AS all_delivered,
                       COALESCE(ship.any_cod, FALSE) AS any_cod,
                       COALESCE(ship.collected, 0) AS cod_collected,
                       COALESCE(ship.net_received, 0) AS cod_net_received,
                       COALESCE(ship.outstanding, 0) AS cod_outstanding,
                       COALESCE(chan.settled, 0) AS channel_settled,
                       COALESCE(chan.pending, 0) AS channel_pending,
                       (chan.order_id IS NOT NULL AND chan.settled IS NOT NULL) AS channel_paid,
                       -- paid by statement: a marketplace or hosted store, or any order a statement already lists.
                       -- An own website or a distributor is paid by the customer directly.
                       (chan.order_id IS NOT NULL OR COALESCE(pc.channel_type, '') IN
                            ('store', 'marketplace_dropship', 'marketplace_express')) AS by_statement
                  FROM sale_order so
                  JOIN res_company co ON co.id = so.company_id
                  LEFT JOIN pharma_channel pc ON pc.id = so.channel_id
                  LEFT JOIN inv ON inv.order_id = so.id
                  LEFT JOIN ship ON ship.order_id = so.id
                  LEFT JOIN chan ON chan.order_id = so.id
                 WHERE so.state = 'sale'
            )
            SELECT b.id, b.id AS order_id, b.date_order, b.partner_id, b.company_id, b.currency_id, b.channel_id,
                   GREATEST((CURRENT_DATE - b.date_order::date), 0) AS days_open,
                   b.amount_order, b.amount_invoiced, b.amount_residual, b.parcel_count,
                   b.cod_collected, b.cod_net_received, b.cod_outstanding, b.channel_settled, b.channel_pending,
                   CASE WHEN b.any_cod THEN 'cod' WHEN b.by_statement THEN 'channel' ELSE 'direct' END AS route,
                   CASE WHEN b.parcel_count = 0 THEN 'none' WHEN b.any_returned THEN 'returned'
                        WHEN b.all_delivered THEN 'delivered' ELSE 'in_transit' END AS logistics_state,
                   CASE
                     WHEN b.inv_n = 0 THEN 'not_invoiced'
                     WHEN b.any_returned THEN 'returned'
                     WHEN ABS(b.amount_residual) < 0.005 THEN 'settled'
                     WHEN b.any_cod AND NOT b.all_delivered THEN 'awaiting_delivery'
                     WHEN b.any_cod AND b.cod_outstanding > 0.005 THEN 'with_courier'
                     WHEN b.any_cod AND b.cod_collected > 0.005 THEN 'to_apply'
                     WHEN b.any_cod THEN 'with_courier'
                     WHEN b.by_statement AND b.channel_paid THEN 'to_apply'
                     WHEN b.by_statement THEN 'awaiting_channel'
                     ELSE 'awaiting_payment'
                   END AS stage
              FROM base b
        """)

    def _open(self, name, model, ids):
        return {"type": "ir.actions.act_window", "name": name, "res_model": model, "view_mode": "list,form",
                "domain": [("id", "in", ids)]}

    def action_open_order(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "res_model": "sale.order", "view_mode": "form",
                "res_id": self.order_id.id}

    def action_open_parcels(self):
        self.ensure_one()
        parcels = self.env["pharma.courier.shipment"].search([("sale_order_id", "=", self.order_id.id)])
        return self._open(_("Parcels of %s", self.order_id.name), "pharma.courier.shipment", parcels.ids)

    def action_open_statement_lines(self):
        self.ensure_one()
        lines = self.env["pharma.channel.settlement.line"].search([("sale_order_id", "=", self.order_id.id)])
        return self._open(_("Channel statements of %s", self.order_id.name), "pharma.channel.settlement",
                          lines.settlement_id.ids)


class PharmaChannelPerformance(models.Model):
    """Sales channels side by side, per order month: what was sold, what came back, what the channel kept, what is
    still open. A database view over the settlement board and the confirmed statement lines."""
    _name = "pharma.channel.performance"
    _description = "Sales channel performance"
    _auto = False
    _order = "month desc, channel_id"

    month = fields.Date(string="Order Month", readonly=True)
    channel_id = fields.Many2one("pharma.channel", string="Sales Channel", readonly=True,
                                 help="Empty for orders taken directly, outside any channel.")
    route = fields.Selection(ROUTES, string="Paid Through", readonly=True)
    company_id = fields.Many2one("res.company", readonly=True)
    currency_id = fields.Many2one("res.currency", readonly=True)
    order_count = fields.Integer(string="Orders", readonly=True)
    returned_count = fields.Integer(string="Returned Orders", readonly=True)
    settled_count = fields.Integer(string="Settled Orders", readonly=True)
    amount_order = fields.Monetary(string="Order Value", readonly=True)
    amount_invoiced = fields.Monetary(string="Invoiced", readonly=True)
    amount_residual = fields.Monetary(string="Still Open", readonly=True)
    commission = fields.Monetary(string="Commission (statements)", readonly=True)
    fees = fields.Monetary(string="Fees (statements)", readonly=True)
    withholding = fields.Monetary(string="Tax Withheld (statements)", readonly=True)
    channel_settled = fields.Monetary(string="Paid by Channel (net)", readonly=True)
    cod_net_received = fields.Monetary(string="Remitted by Courier (net)", readonly=True)
    cod_outstanding = fields.Monetary(string="Cash Still with Courier", readonly=True)

    def init(self):
        self.env["pharma.order.settlement"].init()   # this view reads the board
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE VIEW pharma_channel_performance AS
            WITH cost AS (
                SELECT sale_order_id AS order_id, SUM(commission) AS commission, SUM(fees) AS fees,
                       SUM(withholding) AS withholding
                  FROM pharma_channel_settlement_line
                 WHERE sale_order_id IS NOT NULL AND settlement_state = 'confirmed'
                 GROUP BY sale_order_id
            )
            SELECT MIN(b.id) AS id, DATE_TRUNC('month', b.date_order)::date AS month, b.channel_id, b.route,
                   b.company_id, b.currency_id,
                   COUNT(*) AS order_count,
                   COUNT(*) FILTER (WHERE b.logistics_state = 'returned') AS returned_count,
                   COUNT(*) FILTER (WHERE b.stage = 'settled') AS settled_count,
                   SUM(b.amount_order) AS amount_order, SUM(b.amount_invoiced) AS amount_invoiced,
                   SUM(b.amount_residual) AS amount_residual,
                   COALESCE(SUM(c.commission), 0) AS commission, COALESCE(SUM(c.fees), 0) AS fees,
                   COALESCE(SUM(c.withholding), 0) AS withholding,
                   SUM(b.channel_settled) AS channel_settled, SUM(b.cod_net_received) AS cod_net_received,
                   SUM(b.cod_outstanding) AS cod_outstanding
              FROM pharma_order_settlement b
              LEFT JOIN cost c ON c.order_id = b.order_id
             GROUP BY DATE_TRUNC('month', b.date_order)::date, b.channel_id, b.route, b.company_id, b.currency_id
        """)
