{
    "name": "Pharma Command Centre",
    "summary": "Manage by exception: one screen of what needs a decision today, each line drilling to its records",
    "description": "Counts what is waiting across Quality, Sales Channels, Courier COD and Reconciliation using the "
                   "current user's own access rights. Only items with something waiting are shown, and every line opens "
                   "the exact records behind its count.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": [
        "pharma_core",
        "pharma_quality_release",
        "pharma_channel_hub",
        "pharma_reconciliation_hub",
        "pharma_courier_cod",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/pharma_command_centre_views.xml",
    ],
    "installable": True,
    "application": True,
}
