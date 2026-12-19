from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import AccountingCase


@tagged("post_install", "-at_install", "pharma")
class TestBankMatch(AccountingCase):
    """DEMO / fictional data only. The bank amount of a remittance comes from the bank statement, not from typing."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bank_journal = cls.env["account.journal"].search(
            [("company_id", "=", cls.env.company.id), ("type", "=", "bank")], limit=1)

    def _bank(self, ref, amount):
        return self.env["account.bank.statement.line"].create({
            "journal_id": self.bank_journal.id, "payment_ref": ref, "amount": amount, "date": self.today})

    def _remittance(self, slip, gross=1000.0):
        s = self._ship(f"{slip}-P", declared=gross)
        return self._remit(slip, [(s, gross, {"deduction_freight": 100.0})])

    def test_one_line_with_the_slip_reference_is_matched(self):
        rem = self._remittance("BM-SLIP-1")
        line = self._bank("IBFT COURIER BM-SLIP-1 COD", 900.0)
        self._bank("UNRELATED 900", 900.0)                      # same amount, no reference: never used
        rem.with_user(self.fin).action_match_bank()
        self.assertEqual(rem.bank_line_id, line)
        self.assertAlmostEqual(rem.bank_amount, 900.0)
        self.assertAlmostEqual(rem.amount_bank_variance, 0.0)

    def test_the_bank_figure_is_taken_as_it_is(self):
        rem = self._remittance("BM-SLIP-2")
        self._bank("BM-SLIP-2", 850.0)                           # the courier paid 50 short
        rem.with_user(self.fin).action_match_bank()
        self.assertAlmostEqual(rem.bank_amount, 850.0)
        self.assertAlmostEqual(rem.amount_bank_variance, -50.0)

    def test_nothing_is_guessed(self):
        none = self._remittance("BM-SLIP-3")
        none.with_user(self.fin).action_match_bank()
        self.assertFalse(none.bank_line_id)
        two = self._remittance("BM-SLIP-4")
        self._bank("BM-SLIP-4 part 1", 400.0)
        self._bank("BM-SLIP-4 part 2", 500.0)
        two.with_user(self.fin).action_match_bank()
        self.assertFalse(two.bank_line_id)
        self.assertFalse(two.bank_amount)

    def test_a_bank_line_serves_one_remittance_only(self):
        first, second = self._remittance("BM-SLIP-5"), self._remittance("BM-SLIP-5B")
        self._bank("BM-SLIP-5 and BM-SLIP-5B", 900.0)
        first.with_user(self.fin).action_match_bank()
        self.assertTrue(first.bank_line_id)
        second.with_user(self.fin).action_match_bank()
        self.assertFalse(second.bank_line_id)

    def test_matched_amount_cannot_be_typed_over_and_unmatch_clears_it(self):
        rem = self._remittance("BM-SLIP-6")
        self._bank("BM-SLIP-6", 900.0)
        rem.with_user(self.fin).action_match_bank()
        with self.assertRaises(UserError):
            rem.with_user(self.fin).write({"bank_amount": 950.0})
        rem.with_user(self.fin).action_unmatch_bank()
        self.assertFalse(rem.bank_line_id)
        self.assertFalse(rem.bank_amount)
        rem.with_user(self.fin).write({"bank_amount": 950.0})    # typing works again when there is no bank line

    def test_guards(self):
        rem = self._remittance("BM-SLIP-7")
        self._bank("BM-SLIP-7", 900.0)
        with self.assertRaises(UserError):
            rem.with_user(self.ops).action_match_bank()           # not Finance
        rem.with_user(self.fin).action_match_bank()
        rem.with_user(self.fin).action_reconcile()
        with self.assertRaises(UserError):
            rem.with_user(self.fin).action_unmatch_bank()         # already reconciled
        draft = self._remit("BM-SLIP-8", [(self._ship("BM-SLIP-8-P", declared=500), 500.0, {})], post=False)
        with self.assertRaises(UserError):
            draft.with_user(self.fin).action_match_bank()         # not posted yet
