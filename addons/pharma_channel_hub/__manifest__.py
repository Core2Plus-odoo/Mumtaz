{
    "name": "Pharma Sales Channels",
    "summary": "One order intake for every sales channel, one master SKU, and marketplace settlement checks",
    "description": "Channels (online store, website, marketplace dropship and express, B2B) each map their own SKUs to the "
                   "master product. Orders are ingested idempotently as draft quotations; an unmapped SKU blocks the order "
                   "and raises an intake issue instead of guessing. Marketplace settlements compare expected and received "
                   "net cash; commission and fee amounts are entered per statement, never assumed.",
    "version": "19.0.1.1.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_core", "sale_management", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/pharma_company_rules.xml",
        "data/pharma_channel_data.xml",
        "views/pharma_channel_views.xml",
    ],
    "installable": True,
    "application": True,
}
