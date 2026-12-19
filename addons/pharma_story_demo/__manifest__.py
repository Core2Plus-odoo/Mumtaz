{
    "name": "Pharma DEMO Story (fictional)",
    "summary": "FICTIONAL end-to-end demo story. NEVER install on a production database.",
    "description": "Walks the fictional demo company through the whole chain so every screen has something to show: "
                   "three sales channels, orders at every settlement stage (courier cash, marketplace payout, direct "
                   "payment), marketplace statements in each state, couriers and the marketplace as legal entities for "
                   "the withholding register, material lots in quarantine, under test, released and rejected, a "
                   "purchase order, a manufacturing order and the month-end close. Uses the real business methods "
                   "as the demo users. Idempotent.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": [
        "pharma_courier_cod_demo", "pharma_channel_settlement_accounting", "pharma_order_settlement",
        "pharma_pk_withholding", "pharma_period_close", "pharma_quality_release", "pharma_manufacturing",
        "purchase", "mrp", "sale_stock",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
