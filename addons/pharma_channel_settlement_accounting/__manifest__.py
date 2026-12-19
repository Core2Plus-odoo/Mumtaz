{
    "name": "Pharma: Channel Settlement Accounting",
    "summary": "Turns a confirmed marketplace settlement into a draft journal entry, applies it to the orders' "
               "invoices, and ties the payout to the bank statement line",
    "description": "Accounts are configured per sales channel; nothing is assumed. The entry is created as a draft "
                   "by a Finance Controller and posted by an accountant. Commission, fees and tax withheld are "
                   "booked as printed on the statement. Applying uses Odoo's own reconciliation.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_channel_hub", "account"],
    "data": ["views/pharma_channel_settlement_accounting_views.xml"],
    "installable": True,
}
