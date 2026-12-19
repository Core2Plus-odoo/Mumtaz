"""Idempotent seeder for the DEMO story. Everything is fictional and built on the records the other demo modules
created. Natural keys (codes, references, lot names) decide whether a record exists, so `seed()` runs at install and
again on every upgrade without creating anything twice. The real business methods are used as the demo users, so each
record went through the same checks a user would meet. A scenario that cannot be built on an unusual database is
logged and skipped; it never blocks the others."""
import logging
from datetime import timedelta

from odoo import SUPERUSER_ID, Command, api, fields, models, tools

_logger = logging.getLogger(__name__)

SKIP = {"skip_immediate": True, "skip_backorder": True}
CHANNEL_ACCOUNTS = {
    "acc_receipt_account_id": ("199920", "DEMO Marketplace payout receipts", "asset_current"),
    "acc_commission_account_id": ("599920", "DEMO Marketplace commission", "expense"),
    "acc_fees_account_id": ("599921", "DEMO Marketplace fees", "expense"),
    "acc_withholding_account_id": ("199921", "DEMO Tax withheld by marketplace", "asset_current"),
    "acc_difference_account_id": ("599922", "DEMO Marketplace settlement difference", "expense"),
}
QUALITY_USERS = {
    "analyst": ("pharma.qc", "DEMO QC Analyst",
                ["stock.group_stock_user", "pharma_quality_release.group_pharma_quality_analyst"]),
    "approver": ("pharma.qa", "DEMO QA Release Approver",
                 ["stock.group_stock_user", "pharma_quality_release.group_pharma_quality_approver"]),
}
# marketplace order -> (amount, days ago). Statement figures are printed-on-statement amounts, all fictional.
MARKET_ORDERS = {"DEMO-MKT-2001": (3000.0, 26), "DEMO-MKT-2002": (4500.0, 25), "DEMO-MKT-2003": (2800.0, 18),
                 "DEMO-MKT-2004": (3600.0, 9), "DEMO-MKT-2005": (1900.0, 6), "DEMO-MKT-2006": (2400.0, 2)}


class PharmaStoryDemoSeed(models.AbstractModel):
    _name = "pharma.story.demo.seed"
    _description = "DEMO story seeder (fictional, idempotent)"

    # ------------------------------------------------------------------ entry
    @api.model
    def seed(self):
        env = api.Environment(self.env.cr, SUPERUSER_ID, {"no_reset_password": True, "mail_create_nolog": True,
                                                          "tracking_disable": True})
        s = env["pharma.story.demo.seed"]
        finance = env["res.users"].search([("login", "=", "pharma.finance")], limit=1)
        product = env["product.product"].search([("default_code", "=", "DEMO-SKU-A")], limit=1)
        if not finance or not product:
            _logger.warning("pharma_story_demo: demo users or SKU missing (is pharma_demo_data installed?); skipped")
            return False
        s = s.with_context(seed_today=fields.Date.context_today(s))
        steps = [
            ("legal entities", lambda: s._seed_legal_entities()),
            ("channels", lambda: s._seed_channels(product)),
            ("courier orders", lambda: s._seed_cod_orders(finance)),
            ("marketplace", lambda: s._seed_marketplace(finance, product)),
            ("direct sales", lambda: s._seed_direct(product)),
            ("supply and quality", lambda: s._seed_supply_and_quality()),
            ("shipping", lambda: s._seed_shipping(product)),
        ]
        # The month-end lock is company-wide. Under the test runner it would change the ground other suites stand
        # on, so there it is exercised by this module's own test instead.
        if not tools.config["test_enable"]:
            steps.append(("month end", lambda: s._seed_month_end(finance)))
        for name, step in steps:
            try:
                with env.cr.savepoint():
                    step()
            except Exception as exc:  # noqa: BLE001 - a demo scenario must never block an install or upgrade
                _logger.warning("pharma_story_demo: scenario '%s' skipped (%s)", name, exc)
        _logger.info("pharma_story_demo: seed complete (idempotent)")
        return True

    # ------------------------------------------------------------------ helpers
    def _day(self, n):
        return self.env.context["seed_today"] - timedelta(days=n)

    def _partner(self, name, **vals):
        Partner = self.env["res.partner"]
        return Partner.search([("name", "=", name)], limit=1) or Partner.create({
            "name": name, "is_company": True, "email": "demo@example.invalid", "city": "DEMO City", **vals})

    def _invoice(self, order):
        """Post the order's invoice once, dated on the order day. Returns the order's posted invoices."""
        if not order.invoice_ids.filtered(lambda m: m.state != "cancel"):
            invoice = order._create_invoices()
            invoice.invoice_date = fields.Date.to_date(order.date_order)
            invoice.action_post()
        return order.invoice_ids.filtered(lambda m: m.state == "posted")

    def _sale(self, channel, ref, partner, product, amount, days_ago, confirm=True):
        Order = self.env["sale.order"]
        order = Order.search([("client_order_ref", "=", ref)], limit=1)
        if not order:
            order = Order.create({
                "partner_id": partner.id, "client_order_ref": ref, "origin": "DEMO " + ref,
                "channel_id": channel.id, "channel_order_ref": ref, "date_order": self._day(days_ago),
                "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 1, "price_unit": amount,
                                               "tax_ids": [Command.clear()]})]})
            if confirm:
                order.action_confirm()
                order.date_order = self._day(days_ago)   # confirming stamps today; the story needs the real day
        return order

    # ------------------------------------------------------------------ scenarios
    def _seed_legal_entities(self):
        """Couriers withhold tax as legal entities. Name them, and complete the register entries they caused."""
        Entry = self.env["pharma.wht.entry"]
        for code, name, ntn in (("DEMOA", "Courier A Logistics (DEMO, fictional)", "DEMO-NTN-0001"),
                                ("DEMOB", "Courier B Express (DEMO, fictional)", "DEMO-NTN-0002")):
            courier = self.env["pharma.courier"].search([("code", "=", code)], limit=1)
            if not courier:
                continue
            partner = self._partner(name, vat=ntn, pharma_atl_status="active",
                                    pharma_atl_checked_on=self._day(30))
            if not courier.partner_id:
                courier.partner_id = partner.id
            Entry.search([("partner_id", "=", False), ("state", "=", "open"),
                          ("remittance_line_id.remittance_id.courier_id", "=", courier.id)]).write(
                {"partner_id": courier.partner_id.id})

    def _channels(self):
        Channel = self.env["pharma.channel"]
        return {code: Channel.search([("code", "=", code)], limit=1) for code in ("DEMOWEB", "DEMOMKT", "DEMOB2B")}

    def _seed_channels(self, product):
        """Three ways to sell: the own web store (courier cash), a marketplace (payout by statement) and distributors
        (invoice and bank transfer). The courier demo orders become web store orders."""
        env = self.env
        Channel = env["pharma.channel"]
        for code, name, kind in (("DEMOWEB", "Web Store (DEMO)", "website"),
                                 ("DEMOMKT", "Marketplace M (DEMO)", "marketplace_dropship"),
                                 ("DEMOB2B", "Distributors (DEMO)", "b2b")):
            if not Channel.search([("code", "=", code)], limit=1):
                Channel.create({"name": name, "code": code, "channel_type": kind})
        ch = self._channels()
        market = ch["DEMOMKT"]
        journal = env["account.journal"].search([("type", "=", "general"), ("company_id", "=", env.company.id)], limit=1)
        if journal and not market.acc_journal_id:
            Account = env["account.account"]
            vals = {"acc_journal_id": journal.id}
            for fname, (code, name, typ) in CHANNEL_ACCOUNTS.items():
                vals[fname] = (Account.search([("code", "=", code)], limit=1)
                               or Account.create({"code": code, "name": name, "account_type": typ})).id
            market.write(vals)
        if not market.wht_partner_id:
            market.write({"wht_tax_type": "INCOME_TAX_OTHER", "wht_partner_id": self._partner(
                "Marketplace M Services (DEMO, fictional)", vat="DEMO-NTN-0003", pharma_atl_status="active",
                pharma_atl_checked_on=self._day(30)).id})
        Listing = env["pharma.channel.listing"]
        if not Listing.search([("channel_id", "=", market.id), ("external_sku", "=", "MKT-SKU-A")], limit=1):
            Listing.create({"channel_id": market.id, "external_sku": "MKT-SKU-A", "product_id": product.id})
        env["sale.order"].search([("client_order_ref", "=like", "DEMO-ORD-%"), ("channel_id", "=", False)]).write(
            {"channel_id": ch["DEMOWEB"].id})

    def _seed_cod_orders(self, finance):
        """Invoice every courier demo order, then apply the cash that is already booked. The parcels then stand at
        every stage: in transit, cash with the courier, cash received but not applied, returned and settled."""
        parcels = self.env["pharma.courier.shipment"].search([("is_demo", "=", True), ("sale_order_id", "!=", False)])
        for order in parcels.sale_order_id.filtered(lambda o: o.state == "sale"):
            try:
                with self.env.cr.savepoint():
                    self._invoice(order)
            except Exception as exc:  # noqa: BLE001
                _logger.warning("pharma_story_demo: %s not invoiced (%s)", order.name, exc)
        parcels.invalidate_recordset()
        for parcel in parcels.filtered(lambda p: p.invoice_match_state == "unmatched"):
            try:
                with self.env.cr.savepoint():
                    parcel.with_user(finance).action_match_invoices()
            except Exception as exc:  # noqa: BLE001
                _logger.warning("pharma_story_demo: %s cash not applied (%s)", parcel.tracking_number, exc)

    def _statement(self, market, finance, name, refs, days_from, days_to, state):
        """One marketplace statement listing `refs`. state: draft / confirmed / applied."""
        Statement = self.env["pharma.channel.settlement"]
        st = Statement.search([("channel_id", "=", market.id), ("name", "=", name)], limit=1)
        if st:
            return st
        lines, totals = [], {"gross": 0.0, "commission": 0.0, "fees": 0.0, "withholding": 0.0}
        for ref in refs:
            gross = MARKET_ORDERS[ref][0]
            row = {"gross": gross, "commission": round(gross * 0.1), "fees": 40.0, "withholding": 25.0}
            lines.append(Command.create({"channel_order_ref": ref, **row}))
            for key, value in row.items():
                totals[key] += value
        net = totals["gross"] - totals["commission"] - totals["fees"] - totals["withholding"]
        st = Statement.with_user(finance).create({
            "name": name, "channel_id": market.id, "date_from": self._day(days_from), "date_to": self._day(days_to),
            "gross_sales": totals["gross"], "commission": totals["commission"], "fees": totals["fees"],
            "withholding": totals["withholding"], "received_net": net, "line_ids": lines})
        if state == "draft":
            st.action_match_orders()
            return st
        st.action_confirm()
        if state == "applied":
            st.action_create_entry()
            st.move_id.sudo().action_post()   # sudo: posting is the accountant's step; the demo has no such login
            st.action_apply_to_invoices()
        return st

    def _seed_marketplace(self, finance, product):
        """Six marketplace orders and three statements: one booked and applied, one confirmed with the money not yet
        applied, one still a draft. Plus one order the intake refused and one waiting as a quotation."""
        market = self._channels()["DEMOMKT"]
        if not market:
            return
        buyer = self._partner("DEMO Marketplace Buyer (fictional)", is_company=False)
        for ref, (amount, ago) in MARKET_ORDERS.items():
            order = market.ingest_order(ref, buyer, [{"external_sku": "MKT-SKU-A", "qty": 1, "price_unit": amount}],
                                        date_order=self._day(ago))
            if order.state in ("draft", "sent"):
                order.write({"client_order_ref": ref, "origin": "DEMO " + ref})
                order.order_line.tax_ids = [Command.clear()]
                order.action_confirm()
                order.date_order = self._day(ago)
            if ref != "DEMO-MKT-2006":           # the newest order is confirmed but not invoiced yet
                self._invoice(order)
        waiting = market.ingest_order("DEMO-MKT-2007", buyer,
                                      [{"external_sku": "MKT-SKU-A", "qty": 2, "price_unit": 2100.0}])
        if waiting and not waiting.client_order_ref:
            waiting.write({"client_order_ref": "DEMO-MKT-2007", "origin": "DEMO DEMO-MKT-2007"})
        market.ingest_order("DEMO-MKT-2008", buyer, [{"external_sku": "MKT-SKU-UNKNOWN", "qty": 1, "price_unit": 900.0}])
        if not market.acc_journal_id:
            _logger.warning("pharma_story_demo: no general journal, marketplace statements skipped")
            return
        self._statement(market, finance, "DEMO-MKT-ST-01", ["DEMO-MKT-2001", "DEMO-MKT-2002"], 30, 24, "applied")
        self._statement(market, finance, "DEMO-MKT-ST-02", ["DEMO-MKT-2003"], 23, 15, "confirmed")
        self._statement(market, finance, "DEMO-MKT-ST-03", ["DEMO-MKT-2004"], 14, 7, "draft")

    def _seed_direct(self, product):
        """Distributor orders paid by bank transfer: one paid, one invoiced and waiting, one not invoiced yet."""
        b2b = self._channels()["DEMOB2B"]
        if not b2b:
            return
        distributor = self._partner("DEMO Distributor (fictional)", vat="DEMO-NTN-0004")
        paid = self._sale(b2b, "DEMO-B2B-3001", distributor, product, 18000.0, 22)
        self._sale(b2b, "DEMO-B2B-3003", distributor, product, 9500.0, 3)
        self._invoice(self._sale(b2b, "DEMO-B2B-3002", distributor, product, 24000.0, 12))
        invoices = self._invoice(paid).filtered(lambda m: m.payment_state == "not_paid")
        if invoices:
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=invoices.ids).create(
                {"payment_date": self._day(15)}).action_create_payments()

    def _seed_shipping(self, product):
        """Goods leave the warehouse for every order the story says was delivered or already paid. Orders still in
        transit with no parcel, or not invoiced, keep their delivery waiting."""
        env = self.env
        warehouse = env["stock.warehouse"].search([("company_id", "=", env.company.id)], limit=1)
        if not warehouse:
            return
        parcels = env["pharma.courier.shipment"].search([
            ("is_demo", "=", True), ("sale_order_id", "!=", False), ("state", "in", ("delivered", "returned"))])
        paid = env["sale.order"].search([("client_order_ref", "in", (
            "DEMO-MKT-2001", "DEMO-MKT-2002", "DEMO-MKT-2003", "DEMO-MKT-2004", "DEMO-B2B-3001", "DEMO-B2B-3002"))])
        pickings = (parcels.sale_order_id | paid).picking_ids.filtered(
            lambda p: p.state not in ("done", "cancel") and p.picking_type_code == "outgoing")
        if not pickings:
            return
        needed = sum(pickings.move_ids.filtered(lambda m: m.product_id == product).mapped("product_uom_qty"))
        available = env["stock.quant"]._get_available_quantity(product, warehouse.lot_stock_id)
        if needed > available:
            # opening stock for the demo SKU, as a counted quantity; no purchase is invented for it
            env["stock.quant"]._update_available_quantity(product, warehouse.lot_stock_id, needed - available)
        for picking in pickings:
            try:
                with env.cr.savepoint():
                    picking.action_assign()
                    picking.move_ids.picked = True
                    picking.with_context(**SKIP).button_validate()
            except Exception as exc:  # noqa: BLE001
                _logger.warning("pharma_story_demo: %s not shipped (%s)", picking.name, exc)

    def _quality_users(self):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        out = {}
        for role, (login, name, groups) in QUALITY_USERS.items():
            out[role] = Users.search([("login", "=", login)], limit=1) or Users.create({
                "name": name, "login": login, "email": login + "@example.invalid",
                "group_ids": [Command.set([self.env.ref("base.group_user").id, *[self.env.ref(g).id for g in groups]])]})
        return out

    def _seed_supply_and_quality(self):
        """A material received in four lots, one per quality outcome; a purchase order still on its way; and a
        manufacturing order waiting for released material."""
        env = self.env
        Product = env["product.product"]

        def product(code, name, **vals):
            return Product.search([("default_code", "=", code)], limit=1) or Product.create({
                "name": name, "default_code": code, "type": "consu", "is_storable": True, "tracking": "lot",
                "pharma_qc_required": True, "sale_ok": False, **vals})
        material = product("DEMO-RM-01", "DEMO Active Material (fictional)", standard_price=120.0)
        tablet = product("DEMO-FG-01", "DEMO Tablet 500 (fictional)", list_price=450.0)
        warehouse = env["stock.warehouse"].search([("company_id", "=", env.company.id)], limit=1)
        users = self._quality_users()
        lots = ("DEMO-LOT-RM-01", "DEMO-LOT-RM-02", "DEMO-LOT-RM-03", "DEMO-LOT-RM-04")
        Lot = env["stock.lot"]
        if warehouse and not Lot.search_count([("name", "in", lots), ("product_id", "=", material.id)]):
            supplier, stock = env.ref("stock.stock_location_suppliers"), warehouse.lot_stock_id
            receipt = env["stock.picking"].create({
                "picking_type_id": warehouse.in_type_id.id, "location_id": supplier.id, "location_dest_id": stock.id,
                "origin": "DEMO material receipt",
                "move_ids": [Command.create({"description_picking": material.name, "product_id": material.id,
                                             "product_uom_qty": 400, "location_id": supplier.id,
                                             "location_dest_id": stock.id})]})
            receipt.action_confirm()
            receipt.move_line_ids.unlink()
            move = receipt.move_ids
            for lot_name in lots:
                env["stock.move.line"].create({
                    "move_id": move.id, "picking_id": receipt.id, "product_id": material.id, "lot_name": lot_name,
                    "quantity": 100, "location_id": supplier.id, "location_dest_id": stock.id})
            move.picked = True
            receipt.with_context(**SKIP).button_validate()
        Batch, Line = env["pharma.qc.batch"], env["pharma.qc.test.line"]

        def batch(lot_name):
            return Batch.search([("lot_id.name", "=", lot_name), ("product_id", "=", material.id),
                                 ("state", "=", "quarantine")], limit=1)
        for lot_name, outcome in zip(lots[:3], ("released", "testing", "rejected")):
            b = batch(lot_name)
            if not b:
                continue
            if outcome == "rejected":
                b.reject_reason = "DEMO: assay below specification."
                b.with_user(users["approver"]).action_reject()
                continue
            Line.create({"batch_id": b.id, "name": "Assay", "result": "pass"})
            b.with_user(users["analyst"]).action_start_testing()
            if outcome == "released":
                b.with_user(users["approver"]).action_release()
        vendor = self._partner("DEMO Material Supplier (fictional)", vat="DEMO-NTN-0005")
        PO = env["purchase.order"]
        if not PO.search_count([("partner_ref", "=", "DEMO-PO-4001")]):
            PO.create({"partner_id": vendor.id, "partner_ref": "DEMO-PO-4001", "order_line": [Command.create({
                "product_id": material.id, "product_qty": 250, "price_unit": 120.0,
                "tax_ids": [Command.clear()]})]}).button_confirm()
        Bom, MO = env["mrp.bom"], env["mrp.production"]
        bom = Bom.search([("product_tmpl_id", "=", tablet.product_tmpl_id.id)], limit=1) or Bom.create({
            "product_tmpl_id": tablet.product_tmpl_id.id, "product_qty": 1.0, "type": "normal",
            "bom_line_ids": [Command.create({"product_id": material.id, "product_qty": 0.5})]})
        if not MO.search_count([("origin", "=", "DEMO-MO-5001")]):
            MO.create({"product_id": tablet.id, "product_qty": 100, "bom_id": bom.id,
                       "origin": "DEMO-MO-5001"}).action_confirm()

    def _seed_month_end(self, finance):
        """The month before the first entry in the books is closed, which locks it. Every later month that has ended
        is listed as open, so the screen shows what still blocks each one."""
        env = self.env
        Close = env["pharma.period.close"]
        first = env["account.move"].search([("company_id", "=", env.company.id)], order="date", limit=1)
        if not first:
            return
        month_start = first.date.replace(day=1)
        end = month_start - timedelta(days=1)
        today = self.env.context["seed_today"]
        ends = []
        while end < today:
            ends.append(end)
            end = (end + timedelta(days=32)).replace(day=1) + timedelta(days=31)
            end = end.replace(day=1) - timedelta(days=1)
        for date_end in ends:
            if not Close.search_count([("date_end", "=", date_end), ("company_id", "=", env.company.id)]):
                Close.create({"date_end": date_end})
        oldest = Close.search([("date_end", "=", ends[0]), ("company_id", "=", env.company.id)], limit=1)
        if oldest.state == "open" and not env.company.fiscalyear_lock_date:
            oldest.with_user(finance).action_close()
