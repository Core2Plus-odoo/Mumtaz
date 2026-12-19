{
    "name": "Pharma Quality Release",
    "summary": "Batch quarantine, QC test results and QA release; blocks delivery of unreleased lots",
    "description": "Every lot of a QC-required product starts in quarantine. A QC Analyst records test results; a "
                   "different QA Approver releases or rejects it. Outgoing deliveries of a QC-required lot are refused "
                   "unless the lot has a released batch record. Odoo Community has no Quality app; this fills that gap.",
    "version": "19.0.1.3.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_core", "stock", "mail"],
    "data": [
        "security/pharma_quality_security.xml",
        "security/ir.model.access.csv",
        "security/pharma_company_rules.xml",
        "data/pharma_quality_data.xml",
        "data/pharma_return_quarantine.xml",
        "views/pharma_qc_views.xml",
    ],
    "installable": True,
    "application": True,
}
