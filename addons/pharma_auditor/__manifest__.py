{
    "name": "Pharma Auditor",
    "summary": "Read-only Auditor role for every pharma record, kept separate from every acting role",
    "description": "An Auditor can open every pharma record and menu and can change nothing. The role is exclusive: a user "
                   "cannot be an Auditor and also hold an operations, finance, tax, quality or administrator role.",
    "version": "19.0.1.2.1",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": [
        "pharma_core", "pharma_pk_tax_core", "pharma_reconciliation_hub", "pharma_partner_stock",
        "pharma_courier_cod", "pharma_quality_release", "pharma_channel_hub", "pharma_command_centre",
        "pharma_period_close", "pharma_order_settlement", "pharma_pk_withholding",
    ],
    "data": [
        "security/pharma_auditor_security.xml",
        "security/ir.model.access.csv",
        "data/pharma_auditor_menus.xml",
    ],
    "installable": True,
}
