from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger


@tagged("post_install", "-at_install", "pharma", "pharma_channel")
class TestChannelHub(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.channel = cls.env["pharma.channel"].create({"name": "Test Store", "code": "TST", "channel_type": "store"})
        cls.market = cls.env["pharma.channel"].create({
            "name": "Test Market", "code": "TMK", "channel_type": "marketplace_dropship"})
        cls.p1 = cls.env["product.product"].create({"name": "Master Item One", "list_price": 100})
        cls.p2 = cls.env["product.product"].create({"name": "Master Item Two", "list_price": 50})
        cls.env["pharma.channel.listing"].create({"channel_id": cls.channel.id, "external_sku": "S-1", "product_id": cls.p1.id})
        cls.env["pharma.channel.listing"].create({"channel_id": cls.channel.id, "external_sku": "S-2", "product_id": cls.p2.id})
        cls.partner = cls.env["res.partner"].create({"name": "Test Buyer"})
        cls.finance = cls.env["res.users"].create({
            "name": "chan_fin", "login": "chan_fin", "email": "chan_fin@example.test",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("pharma_core.group_pharma_finance").id])],
        })
        cls.ops = cls.env["res.users"].create({
            "name": "chan_ops", "login": "chan_ops", "email": "chan_ops@example.test",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id, cls.env.ref("pharma_core.group_pharma_user").id])],
        })

    def _lines(self, *skus):
        return [{"external_sku": s, "qty": 2, "price_unit": 90.0} for s in skus]

    def test_ingest_creates_draft_quotation_once(self):
        order = self.channel.ingest_order("ORD-1", self.partner, self._lines("S-1", "S-2"))
        self.assertEqual(order.state, "draft")
        self.assertEqual(len(order.order_line), 2)
        self.assertEqual(order.channel_id, self.channel)
        again = self.channel.ingest_order("ORD-1", self.partner, self._lines("S-1", "S-2"))
        self.assertEqual(again, order)
        self.assertEqual(self.env["sale.order"].search_count([("channel_order_ref", "=", "ORD-1")]), 1)

    def test_unmapped_sku_blocks_order_and_raises_one_issue(self):
        for _ in range(2):
            order = self.channel.ingest_order("ORD-2", self.partner, self._lines("S-1", "NOPE"))
            self.assertFalse(order)
        issues = self.env["pharma.channel.issue"].search([("external_ref", "=", "ORD-2")])
        self.assertEqual(len(issues), 1)
        self.assertEqual((issues.kind, issues.detail, issues.state), ("unmapped_sku", "NOPE", "open"))
        self.assertFalse(self.env["sale.order"].search([("channel_order_ref", "=", "ORD-2")]))

    def test_same_ref_on_two_channels_is_allowed(self):
        self.env["pharma.channel.listing"].create({"channel_id": self.market.id, "external_sku": "M-1", "product_id": self.p1.id})
        a = self.channel.ingest_order("SAME", self.partner, self._lines("S-1"))
        b = self.market.ingest_order("SAME", self.partner, self._lines("M-1"))
        self.assertNotEqual(a, b)

    def test_empty_order_raises_issue(self):
        self.assertFalse(self.channel.ingest_order("ORD-3", self.partner, []))
        self.assertEqual(self.env["pharma.channel.issue"].search_count([("external_ref", "=", "ORD-3")]), 1)

    def test_issue_needs_note_to_close(self):
        self.channel.ingest_order("ORD-4", self.partner, self._lines("NOPE"))
        issue = self.env["pharma.channel.issue"].search([("external_ref", "=", "ORD-4")])
        with self.assertRaises(UserError):
            issue.action_close()
        issue.note = "Mapped the SKU"
        issue.action_close()
        self.assertEqual(issue.state, "closed")

    @mute_logger("odoo.sql_db")
    def test_listing_constraints(self):
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env["pharma.channel.listing"].create({"channel_id": self.channel.id, "external_sku": "S-1", "product_id": self.p2.id})
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.env["pharma.channel.listing"].create({"channel_id": self.channel.id, "external_sku": "S-9", "product_id": self.p1.id})

    def _settlement(self, **kw):
        vals = {"name": "ST-1", "channel_id": self.market.id, "date_from": "2026-12-01", "date_to": "2026-12-07",
                "gross_sales": 1000.0, "commission": 100.0, "fees": 20.0, "withholding": 30.0, "received_net": 850.0}
        vals.update(kw)
        return self.env["pharma.channel.settlement"].create(vals)

    def test_settlement_expected_net_and_difference(self):
        st = self._settlement()
        self.assertAlmostEqual(st.expected_net, 850.0)
        self.assertAlmostEqual(st.difference, 0.0)
        short = self._settlement(name="ST-2", received_net=800.0)
        self.assertAlmostEqual(short.difference, -50.0)

    def test_confirm_needs_finance_and_explained_variance(self):
        st = self._settlement(name="ST-3", received_net=800.0)
        with self.assertRaises(UserError):
            st.with_user(self.ops).action_confirm()
        with self.assertRaises(UserError):
            st.with_user(self.finance).action_confirm()
        st.variance_note = "Marketplace held 50 for a disputed order"
        st.with_user(self.finance).action_confirm()
        self.assertEqual(st.state, "confirmed")

    def test_confirmed_settlement_is_locked(self):
        st = self._settlement(name="ST-4")
        st.with_user(self.finance).action_confirm()
        with self.assertRaises(UserError):
            st.write({"gross_sales": 5.0})
        with self.assertRaises(UserError):
            st.unlink()

    def test_settlement_period_must_be_valid(self):
        with self.assertRaises(ValidationError):
            self._settlement(name="ST-5", date_from="2026-12-10", date_to="2026-12-01")
