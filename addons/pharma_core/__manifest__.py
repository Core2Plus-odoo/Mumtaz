{
    "name": "Pharma Core",
    "summary": "Pharma Demo Co: shared foundation (roles, immutable raw-event archive, menus)",
    "version": "19.0.1.1.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["base", "mail"],
    "data": [
        "security/pharma_security.xml",
        "security/pharma_departments.xml",
        "security/ir.model.access.csv",
        "security/pharma_company_rules.xml",
        "views/pharma_raw_event_views.xml",
        "views/pharma_menus.xml",
    ],
    "installable": True,
    "application": True,
}
