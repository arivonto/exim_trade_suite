{
    "name": "Exim Customs Tariff",
    "summary": "Versioned HS tariff and NDPBM review with separate landed-cost and cash estimates.",
    "version": "20.0.0.1.1", "category": "Hidden", "author": "AIRIV", "license": "LGPL-3",
    "depends": ["exim_import_desk", "stock_landed_costs"],
    "data": ["security/ir.access.csv", "views/tariff.xml", "report/estimate_report.xml"],
    "installable": True, "application": False,
}
