{
    "name": "Pharma Pakistan: Withholding Register",
    "summary": "Every tax withheld from the business (by couriers, marketplaces, customers) and by the business (from "
               "vendors), by authority, with its certificate or deposit evidence and the return it was reported in",
    "description": "No rate is coded. Amounts withheld from the business are recorded as the courier slip or "
                   "marketplace statement shows them. Where the Tax department has approved a rule for the case, the "
                   "register also shows what the law expects and the difference. Tax identity of partners (NTN, STRN, "
                   "provincial numbers, Active Taxpayers List status) is recorded with the date it was checked.",
    "version": "19.0.1.0.0",
    "category": "Pharma",
    "author": "C2P Consultants",
    "license": "LGPL-3",
    "depends": ["pharma_pk_tax_core", "pharma_courier_cod", "pharma_channel_hub", "account", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "security/pharma_company_rules.xml",
        "data/pharma_wht_data.xml",
        "views/pharma_wht_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
