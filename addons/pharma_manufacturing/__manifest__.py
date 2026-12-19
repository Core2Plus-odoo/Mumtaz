{
    "name": "Pharma: Manufacturing Controls",
    "summary": "Odoo Manufacturing with batch discipline: released, unexpired materials only; finished lots start in "
               "quarantine; recall trace follows a lot through production",
    "description": "Bills of materials, orders and work centres are Odoo's own Manufacturing app. This module adds "
                   "only the controls: a manufacturing order cannot be completed with a material lot that Quality "
                   "has not released or that has expired; the finished lot gets a quarantine batch record "
                   "(pharma_quality_release); the recall trace shows what a lot was made from and what was made "
                   "from it.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["mrp", "pharma_lot_control"],
    "data": ["views/pharma_manufacturing_views.xml"],
    "installable": True,
}
