from odoo import _, fields, models
from odoo.exceptions import UserError

from .wht_entry import WHT_TYPES

AUTHORITY_HELP = "Leave the class key empty until Tax has approved a rule for it: the register then records the " \
                 "amount as printed and makes no comparison."


class PharmaCourier(models.Model):
    _inherit = "pharma.courier"

    wht_income_tax_class = fields.Char(string="Income Tax Withholding: Class Key", help=AUTHORITY_HELP)
    wht_sales_tax_class = fields.Char(string="Sales Tax Withholding: Class Key", help=AUTHORITY_HELP)


class PharmaChannel(models.Model):
    _inherit = "pharma.channel"

    wht_partner_id = fields.Many2one("res.partner", string="Withholding Agent (legal entity)",
                                     help="The marketplace or payment company that withholds and deposits the tax.")
    wht_tax_type = fields.Selection(WHT_TYPES, string="Tax Withheld on Statements Is",
                                    help="What the 'tax withheld' column of this channel's statement is. Leave empty "
                                         "if it varies: each register entry is then classified by hand.")
    wht_tax_class = fields.Char(string="Withholding: Class Key", help=AUTHORITY_HELP)


class PharmaCourierRemittance(models.Model):
    _inherit = "pharma.courier.remittance"

    def _pharma_wht_entries(self):
        """One register entry per parcel and per tax the courier withheld, as printed on the slip."""
        Entry = self.env["pharma.wht.entry"].sudo()   # sudo: system bookkeeping of a posted slip; Finance posts slips
        for rem in self:
            courier = rem.courier_id
            for line in rem.line_ids:
                for field, tax_type, class_key in (
                        ("deduction_wht_income_tax", "INCOME_TAX_153_2A", courier.wht_income_tax_class),
                        ("deduction_wht_sales_tax", "SALES_TAX_WITHHOLDING", courier.wht_sales_tax_class)):
                    amount = line[field]
                    if not amount or Entry.search_count([("remittance_line_id", "=", line.id),
                                                         ("tax_type", "=", tax_type)]):
                        continue
                    entry = Entry.create({
                        "direction": "suffered", "authority": "fbr", "tax_type": tax_type,
                        "partner_id": courier.partner_id.id, "date": rem.date, "base": line.amount_gross,
                        "amount": amount, "remittance_line_id": line.id, "company_id": rem.company_id.id,
                        "origin": "%s / %s" % (rem.slip_ref, line.shipment_id.tracking_number),
                        "is_demo": rem.is_demo})
                    entry._check_against_rule(class_key)

    def action_post(self):
        res = super().action_post()
        self._pharma_wht_entries()
        return res

    def action_cancel(self):
        entries = self.env["pharma.wht.entry"].sudo().search([("remittance_line_id", "in", self.line_ids.ids)])
        entries._pharma_cancel_with_source(self.mapped("display_name"))
        return super().action_cancel()


class PharmaChannelSettlement(models.Model):
    _inherit = "pharma.channel.settlement"

    def action_confirm(self):
        was_draft = self.filtered(lambda s: s.state == "draft")
        res = super().action_confirm()
        Entry = self.env["pharma.wht.entry"].sudo()   # sudo: system bookkeeping of a confirmed statement
        for st in was_draft.filtered(lambda s: s.state == "confirmed"):
            channel = st.channel_id
            for line in st.line_ids.filtered("withholding"):
                if Entry.search_count([("settlement_line_id", "=", line.id)]):
                    continue
                entry = Entry.create({
                    "direction": "suffered", "authority": "fbr", "tax_type": channel.wht_tax_type or False,
                    "partner_id": channel.wht_partner_id.id, "date": st.date_to, "base": line.gross,
                    "amount": line.withholding, "settlement_line_id": line.id, "company_id": st.company_id.id,
                    "origin": "%s / %s" % (st.name, line.channel_order_ref)})
                entry._check_against_rule(channel.wht_tax_class)
        return res


class PharmaWhtEntry(models.Model):
    _inherit = "pharma.wht.entry"

    def _pharma_cancel_with_source(self, names):
        blocked = self.filtered(lambda e: e.state in ("evidenced", "reported"))
        if blocked:
            raise UserError(_("%(source)s cannot be cancelled: its withholding (%(entries)s) already has evidence or "
                              "was reported. Reopen those entries first.",
                              source=", ".join(names), entries=", ".join(blocked.mapped("name"))))
        self.filtered(lambda e: e.state == "open").with_context(pharma_wht_system=True).write({"state": "cancelled"})
