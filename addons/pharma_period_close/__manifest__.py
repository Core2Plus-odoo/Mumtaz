{
    "name": "Pharma: Month-End Close",
    "summary": "One record per month: checks what is still open, then locks the month with Odoo's own lock date",
    "description": "Months are closed in order. A month cannot be closed while it holds draft journal entries. "
                   "Closing sets Odoo's standard lock date, so nothing can be posted into the month afterwards. "
                   "Reopening needs a reason and a different Finance Controller from the one who closed it.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_core", "pharma_reconciliation_hub", "account", "mail"],
    "data": ["security/ir.model.access.csv", "security/pharma_company_rules.xml", "views/pharma_period_close_views.xml"],
    "installable": True,
}
