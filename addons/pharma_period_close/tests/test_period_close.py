from datetime import date, timedelta

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "pharma", "pharma_period_close")
class TestPeriodClose(TransactionCase):
    """DEMO / fictional data only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        def g(x):
            return cls.env.ref(x).id
        U = cls.env["res.users"].with_context(no_reset_password=True)
        base = g("base.group_user")
        cls.fin = U.create({"name": "PC Fin", "login": "pc_fin", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_finance")])]})
        cls.fin2 = U.create({"name": "PC Fin 2", "login": "pc_fin2", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_finance")])]})
        cls.ops = U.create({"name": "PC Ops", "login": "pc_ops", "group_ids": [(6, 0, [base, g("pharma_core.group_pharma_dept_management")])]})
        cls.company = cls.env.company
        cls.company.sudo().fiscalyear_lock_date = False
        cls.journal = cls.env["account.journal"].search([("company_id", "=", cls.company.id), ("type", "=", "general")], limit=1)
        accounts = cls.env["account.account"].search([("company_ids", "in", cls.company.id)], limit=2)
        cls.a1, cls.a2 = accounts[0], accounts[1]
        first = date.today().replace(day=1)
        cls.m2_end = first - timedelta(days=1)                       # last month
        cls.m1_end = cls.m2_end.replace(day=1) - timedelta(days=1)   # the month before
        # start from clean books for the two months under test
        cls.env["account.move"].search([("company_id", "=", cls.company.id), ("date", "<=", cls.m2_end),
                                        ("state", "=", "draft")]).unlink()

    def _entry(self, on, post=True):
        move = self.env["account.move"].create({"journal_id": self.journal.id, "date": on, "line_ids": [
            (0, 0, {"account_id": self.a1.id, "debit": 10.0, "name": "t"}),
            (0, 0, {"account_id": self.a2.id, "credit": 10.0, "name": "t"})]})
        if post:
            move.action_post()
        return move

    def _month(self, end):
        return self.env["pharma.period.close"].with_user(self.fin).create({"date_end": end})

    def test_close_locks_the_books(self):
        month = self._month(self.m1_end)
        month.action_close()
        self.assertEqual((month.state, month.closed_by), ("closed", self.fin))
        self.assertEqual(self.company.fiscalyear_lock_date, self.m1_end)
        # Odoo's own lock keeps the closed month intact: a posting dated inside it is either refused or moved
        # by Odoo to the first open date. Either way nothing lands in the closed month.
        try:
            late = self._entry(self.m1_end)
        except UserError:
            late = None
        if late:
            self.assertGreater(late.date, self.m1_end)
        self.assertFalse(self.env["account.move"].search_count([
            ("id", "=", late.id if late else 0), ("date", "<=", self.m1_end), ("state", "=", "posted")]))
        self.assertEqual(self._entry(self.m2_end).state, "posted")

    def test_draft_entries_block_the_close(self):
        draft = self._entry(self.m1_end, post=False)
        month = self._month(self.m1_end)
        self.assertEqual(month.draft_entry_count, 1)
        with self.assertRaises(UserError):
            month.action_close()
        draft.action_post()
        month.invalidate_recordset(["draft_entry_count"])
        month.action_close()
        self.assertEqual(month.state, "closed")

    def test_months_close_in_order(self):
        self._entry(self.m1_end)                # books exist in the earlier month, which is not closed
        later = self._month(self.m2_end)
        with self.assertRaises(UserError):
            later.action_close()
        self._month(self.m1_end).action_close()
        later.action_close()
        self.assertEqual(self.company.fiscalyear_lock_date, self.m2_end)

    def test_only_finance_and_never_a_running_month(self):
        month = self._month(self.m1_end)
        with self.assertRaises(UserError):
            month.with_user(self.ops).sudo(False).action_close()
        today = date.today()
        running_end = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        with self.assertRaises(UserError):
            self._month(running_end).action_close()

    def test_reopen_needs_a_reason_and_a_second_person(self):
        month = self._month(self.m1_end)
        month.action_close()
        with self.assertRaises(UserError):
            month.with_user(self.fin2).action_reopen()                    # no reason
        month.with_user(self.fin).write({"reopen_reason": "late supplier bill"})
        with self.assertRaises(UserError):
            month.with_user(self.fin).action_reopen()                     # same person who closed it
        month.with_user(self.fin2).action_reopen()
        self.assertEqual(month.state, "open")
        self.assertEqual(self.company.fiscalyear_lock_date, month.date_start - timedelta(days=1))
        back = self._entry(self.m1_end)
        self.assertEqual((back.state, back.date), ("posted", self.m1_end))   # the month takes postings again

    def test_reopen_runs_backwards_and_closed_months_are_protected(self):
        first, second = self._month(self.m1_end), self._month(self.m2_end)
        first.action_close()
        second.action_close()
        first.write({"reopen_reason": "x"})
        with self.assertRaises(UserError):
            first.with_user(self.fin2).action_reopen()                    # a later month is still closed
        with self.assertRaises(UserError):
            first.with_user(self.fin).unlink()
        with self.assertRaises(UserError):
            first.with_user(self.fin).write({"date_end": self.m2_end})

    def test_one_record_per_month_and_only_month_ends(self):
        self._month(self.m1_end)
        with self.assertRaises(ValidationError):
            self._month(self.m1_end - timedelta(days=3))
        same = self.env["pharma.period.close"].with_user(self.fin).action_prepare_last_month()
        again = self.env["pharma.period.close"].with_user(self.fin).action_prepare_last_month()
        self.assertEqual(same, again)
        self.assertEqual(same.date_end, self.m2_end)
