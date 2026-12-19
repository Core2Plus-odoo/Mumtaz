{
    "name": "Pharma: Pakistan Chart of Accounts Setup",
    "summary": "Applies Odoo's own Pakistan chart (l10n_pk) to a company that has no accounting entries yet",
    "description": "Uses Odoo's standard Pakistan localization. Nothing statutory is coded here: accounts and "
                   "default taxes come from l10n_pk and must be reviewed by the accountant before go-live. "
                   "A company that already has journal entries is never switched.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_core", "account", "l10n_pk"],
    "data": ["security/ir.model.access.csv", "views/pharma_pk_chart_views.xml"],
    "installable": True,
}
