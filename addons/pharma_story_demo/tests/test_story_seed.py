from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "pharma", "pharma_story_demo")
class TestStorySeed(TransactionCase):
    """DEMO / fictional data only. The story was seeded at install; these checks read what it left behind."""

    def setUp(self):
        super().setUp()
        self.env.flush_all()
        self.Board = self.env["pharma.order.settlement"]
        self.Board.invalidate_model()

    def _stage(self, ref):
        order = self.env["sale.order"].search([("client_order_ref", "=", ref)], limit=1)
        self.assertTrue(order, ref)
        return self.Board.search([("order_id", "=", order.id)]).stage

    def test_every_settlement_stage_has_an_order(self):
        stages = set(self.Board.search([]).mapped("stage"))
        for stage in ("not_invoiced", "awaiting_delivery", "with_courier", "awaiting_channel", "awaiting_payment",
                      "to_apply", "returned", "settled"):
            self.assertIn(stage, stages)
        self.assertEqual(self._stage("DEMO-MKT-2001"), "settled")
        self.assertEqual(self._stage("DEMO-MKT-2003"), "to_apply")
        self.assertEqual(self._stage("DEMO-MKT-2004"), "awaiting_channel")
        self.assertEqual(self._stage("DEMO-MKT-2006"), "not_invoiced")
        self.assertEqual(self._stage("DEMO-B2B-3001"), "settled")
        self.assertEqual(self._stage("DEMO-B2B-3002"), "awaiting_payment")
        self.assertEqual(self._stage("DEMO-ORD-A-0001"), "settled")

    def test_channels_withholding_and_quality(self):
        env = self.env
        self.assertEqual(env["pharma.channel"].search_count([("code", "in", ("DEMOWEB", "DEMOMKT", "DEMOB2B"))]), 3)
        self.assertFalse(env["sale.order"].search_count([("client_order_ref", "=like", "DEMO-ORD-%"),
                                                         ("channel_id", "=", False)]))
        self.assertTrue(env["pharma.channel.issue"].search_count([("external_ref", "=", "DEMO-MKT-2008")]))
        entries = env["pharma.wht.entry"].search([("is_demo", "=", True)])
        self.assertTrue(entries)
        self.assertFalse(entries.filtered(lambda e: not e.partner_id))
        self.assertTrue(env["pharma.wht.entry"].search_count([("settlement_line_id", "!=", False)]))
        states = set(env["pharma.qc.batch"].search([("lot_id.name", "=like", "DEMO-LOT-RM-%")]).mapped("state"))
        self.assertEqual(states, {"quarantine", "testing", "released", "rejected"})
        self.assertTrue(env["purchase.order"].search_count([("partner_ref", "=", "DEMO-PO-4001"), ("state", "=", "purchase")]))
        self.assertTrue(env["mrp.production"].search_count([("origin", "=", "DEMO-MO-5001")]))

    def test_seed_is_idempotent(self):
        env = self.env
        models = ("sale.order", "account.move", "pharma.channel.settlement", "pharma.wht.entry", "pharma.qc.batch",
                  "purchase.order", "mrp.production", "res.partner", "stock.picking")
        before = {m: env[m].search_count([]) for m in models}
        env["pharma.story.demo.seed"].seed()
        self.assertEqual(before, {m: env[m].search_count([]) for m in models})

    def test_month_end_story(self):
        env = self.env
        env.company.sudo().fiscalyear_lock_date = False
        finance = env["res.users"].search([("login", "=", "pharma.finance")], limit=1)
        seeder = env["pharma.story.demo.seed"].with_context(seed_today=env.cr.now().date())
        seeder._seed_month_end(finance)
        closes = env["pharma.period.close"].search([("company_id", "=", env.company.id)], order="date_end")
        self.assertEqual(closes[0].state, "closed")
        self.assertEqual(env.company.fiscalyear_lock_date, closes[0].date_end)
        self.assertTrue(all(c.state == "open" for c in closes[1:]))
        ends = closes.mapped("date_end")   # one record per month, none skipped
        self.assertTrue(all((b - a).days in (28, 29, 30, 31) for a, b in zip(ends, ends[1:])))

    def test_delivered_orders_left_the_warehouse(self):
        order = self.env["sale.order"].search([("client_order_ref", "=", "DEMO-MKT-2001")], limit=1)
        self.assertTrue(order.picking_ids)
        self.assertEqual(set(order.picking_ids.mapped("state")), {"done"})
        self.assertTrue(all(s["state"] == "done" for s in order.pharma_journey["steps"]))
        waiting = self.env["sale.order"].search([("client_order_ref", "=", "DEMO-MKT-2006")], limit=1)
        self.assertNotIn("done", waiting.picking_ids.mapped("state"))

    def test_order_journey(self):
        order = self.env["sale.order"].search([("client_order_ref", "=", "DEMO-MKT-2003")], limit=1)
        steps = {s["key"]: s["state"] for s in order.pharma_journey["steps"]}
        self.assertEqual(steps["invoice"], "done")
        self.assertEqual(steps["settled"], "current")   # paid and shipped; only applying the money is left
        action = order.action_pharma_journey_open("cash")
        self.assertEqual(action["res_model"], "pharma.channel.settlement")
