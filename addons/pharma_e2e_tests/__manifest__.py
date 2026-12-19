{
    "name": "Pharma End-to-End Process Tests",
    "summary": "Executable proof that the pharma process chain works as one flow (tests only, no models)",
    "description": "Runs the business chain on a throwaway database: purchase, partial receipt, quarantine, vendor bill and "
                   "payment, channel order, blocked delivery, QC release, delivery, customer invoice, recall trace and "
                   "Command Centre. Install on test databases only.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": [
        "purchase", "sale_management", "account", "stock", "product_expiry",
        "pharma_quality_release", "pharma_lot_control", "pharma_channel_hub", "pharma_command_centre",
        "pharma_pk_tax_core", "pharma_auditor", "pharma_manufacturing", "pharma_courier_cod_accounting",
        "pharma_period_close", "pharma_order_settlement", "pharma_channel_settlement_accounting",
    ],
    "installable": True,
}
