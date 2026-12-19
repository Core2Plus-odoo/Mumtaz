{
    "name": "Pharma: Order Settlement Board",
    "summary": "Every confirmed order on one line: delivery, cash collected, courier remittance, channel payout, "
               "invoice balance, and the one thing that is still missing",
    "description": "A read-only board built from the records that already exist (orders, parcels, remittances, "
                   "marketplace settlements, invoices). It changes nothing and holds no data of its own.",
    "version": "19.0.1.1.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_channel_hub", "pharma_courier_cod_accounting", "pharma_reconciliation_hub"],
    "data": ["security/ir.model.access.csv", "security/pharma_company_rules.xml",
             "views/pharma_order_settlement_views.xml", "views/pharma_journey_views.xml"],
    "assets": {
        "web.assets_backend": [
            "pharma_order_settlement/static/src/journey/journey.scss",
            "pharma_order_settlement/static/src/journey/journey.js",
            "pharma_order_settlement/static/src/journey/journey.xml",
        ],
    },
    "installable": True,
}
