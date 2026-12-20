{
    "name": "Pharma Workspaces",
    "summary": "One working screen per department: its own queues, the record's key figures and the actions, done in place",
    "description": "Each department (Quality, Sales, Logistics, Finance, Tax) opens on its own workspace that lists only the "
                   "work waiting for it. Selecting an item shows its key figures and the actions the business rules allow; "
                   "the action runs in place with the user's own rights and the list refreshes. The full record opens in a "
                   "dialog, so the user never leaves the queue. Management gets the overview. Also gives the backend a "
                   "cleaner enterprise look.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": [
        "pharma_command_centre", "pharma_quality_release", "pharma_channel_settlement_accounting",
        "pharma_courier_cod_accounting", "pharma_pk_withholding", "pharma_period_close", "pharma_order_settlement",
        "sale_stock",
    ],
    "data": ["views/pharma_workspace_views.xml"],
    "assets": {
        "web._assets_primary_variables": [
            ("prepend", "pharma_workspace/static/src/theme/primary_variables.scss"),
        ],
        "web.assets_backend": [
            "pharma_workspace/static/src/theme/theme.scss",
            "pharma_workspace/static/src/workspace/workspace.scss",
            "pharma_workspace/static/src/workspace/workspace.js",
            "pharma_workspace/static/src/workspace/workspace.xml",
        ],
    },
    "installable": True,
}
