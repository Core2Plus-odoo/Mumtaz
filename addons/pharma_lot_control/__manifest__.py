{
    "name": "Pharma Lot Control",
    "summary": "FEFO stock rotation, hard block on expired lots, and recall trace by lot",
    "description": "Uses Odoo's own expiry dates and FEFO removal strategy. Adds what Community leaves optional: an expired "
                   "lot can never be delivered (the standard warning can be confirmed past), and a recall trace that "
                   "answers, for any lot, how much was shipped, to whom, and how much is still on hand.",
    "version": "19.0.1.0.1",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_quality_release", "product_expiry"],
    "data": [
        "security/ir.model.access.csv",
        "data/pharma_lot_control_data.xml",
        "views/pharma_lot_recall_views.xml",
    ],
    "installable": True,
}
