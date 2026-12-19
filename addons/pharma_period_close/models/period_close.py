from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

FINANCE = "pharma_core.group_pharma_finance"


class PharmaPeriodClose(models.Model):
    _name = "pharma.period.close"
    _description = "Month-end close"
    _inherit = ["mail.thread", "pharma.company.mixin"]
    _order = "date_end desc"
    _rec_name = "name"

    name = fields.Char(compute="_compute_name", store=True)
    date_end = fields.Date(string="Month End", required=True, tracking=True,
                           help="Last day of the month being closed.")
    date_start = fields.Date(compute="_compute_name", store=True)
    state = fields.Selection([("open", "Open"), ("closed", "Closed")], default="open", required=True, tracking=True,
                             copy=False)
    closed_by = fields.Many2one("res.users", readonly=True, copy=False)
    closed_on = fields.Datetime(readonly=True, copy=False)
    reopen_reason = fields.Text(copy=False, tracking=True)
    draft_entry_count = fields.Integer(compute="_compute_blockers", string="Draft Entries in the Month")
    open_exception_count = fields.Integer(compute="_compute_blockers", string="Open Reconciliation Exceptions")
    lock_date = fields.Date(related="company_id.fiscalyear_lock_date", string="Books Locked Up To")

    _month_unique = models.Constraint("unique(company_id, date_end)", "This month already has a close record.")

    @api.depends("date_end")
    def _compute_name(self):
        for rec in self:
            rec.date_start = rec.date_end.replace(day=1) if rec.date_end else False
            rec.name = rec.date_end.strftime("%Y-%m") if rec.date_end else False

    @api.constrains("date_end")
    def _check_month_end(self):
        for rec in self:
            if (rec.date_end + timedelta(days=1)).day != 1:
                raise ValidationError(_("%s is not the last day of a month.", rec.date_end))

    def _draft_entries(self):
        self.ensure_one()
        # sudo: a Finance Controller has no Accounting rights; only a count and a list of the month's drafts
        return self.env["account.move"].sudo().search([
            ("company_id", "=", self.company_id.id), ("state", "=", "draft"),
            ("date", ">=", self.date_start), ("date", "<=", self.date_end)])

    @api.depends("date_end", "company_id")
    def _compute_blockers(self):
        Exc = self.env["pharma.recon.exception"].sudo()
        for rec in self:
            rec.draft_entry_count = len(rec._draft_entries()) if rec.date_end else 0
            rec.open_exception_count = Exc.search_count([
                ("company_id", "=", rec.company_id.id), ("state", "in", ("open", "investigating"))])

    def _require_finance(self):
        if not self.env.su and not self.env.user.has_group(FINANCE):
            raise UserError(_("Only a Finance Controller can close or reopen a month."))

    def action_close(self):
        """Lock the month. Months close in order and never with draft entries left inside."""
        self._require_finance()
        for rec in self.sorted("date_end"):
            if rec.state != "open":
                raise UserError(_("%s is already closed.", rec.name))
            if rec.date_end >= fields.Date.context_today(rec):
                raise UserError(_("%s has not ended yet.", rec.name))
            company = rec.company_id.sudo()
            locked = company.fiscalyear_lock_date
            previous_end = rec.date_start - timedelta(days=1)
            earlier_books = self.env["account.move"].sudo().search_count([
                ("company_id", "=", company.id), ("date", "<=", previous_end)])
            if earlier_books and (not locked or locked < previous_end):
                raise UserError(_("Close the earlier months first: the books are locked only up to %s.",
                                  locked or _("nothing")))
            if rec.draft_entry_count:
                raise UserError(_("%(month)s still has %(count)s draft journal entries. Post or delete them first.",
                                  month=rec.name, count=rec.draft_entry_count))
            # sudo: the lock date is company configuration. The Finance Controller group was checked above and
            # the close is recorded on this record with the real user.
            company.write({"fiscalyear_lock_date": rec.date_end})
            rec.write({"state": "closed", "closed_by": self.env.user.id, "closed_on": fields.Datetime.now()})
            rec.message_post(body=_("Month closed. Books locked up to %s.", rec.date_end))

    def action_reopen(self):
        """Move the lock back by one month. Needs a reason and a second person (maker-checker)."""
        self._require_finance()
        for rec in self:
            if rec.state != "closed":
                raise UserError(_("%s is not closed.", rec.name))
            if not (rec.reopen_reason or "").strip():
                raise UserError(_("Give the reason for reopening %s first.", rec.name))
            if not self.env.su and rec.closed_by == self.env.user:
                raise UserError(_("%s was closed by you. Another Finance Controller must reopen it.", rec.name))
            later = self.search([("company_id", "=", rec.company_id.id), ("state", "=", "closed"),
                                 ("date_end", ">", rec.date_end)], limit=1)
            if later:
                raise UserError(_("Reopen %s first: months reopen from the latest backwards.", later.name))
            # sudo: see action_close
            rec.company_id.sudo().write({"fiscalyear_lock_date": rec.date_start - timedelta(days=1)})
            rec.write({"state": "open", "closed_by": False, "closed_on": False})
            rec.message_post(body=_("Month reopened. Reason: %s", rec.reopen_reason))

    def action_open_drafts(self):
        self.ensure_one()
        return {"type": "ir.actions.act_window", "name": _("Draft entries in %s", self.name),
                "res_model": "account.move", "view_mode": "list,form",
                "domain": [("id", "in", self._draft_entries().ids)]}

    @api.model
    def action_prepare_last_month(self):
        """Create (once) the close record of the month that has just ended."""
        end = fields.Date.context_today(self).replace(day=1) - timedelta(days=1)
        rec = self.search([("company_id", "=", self.env.company.id), ("date_end", "=", end)], limit=1)
        return rec or self.create({"date_end": end})

    def write(self, vals):
        if "date_end" in vals and any(r.state == "closed" for r in self):
            raise UserError(_("A closed month cannot be changed."))
        return super().write(vals)

    def unlink(self):
        if any(r.state == "closed" for r in self):
            raise UserError(_("A closed month cannot be deleted."))
        return super().unlink()
