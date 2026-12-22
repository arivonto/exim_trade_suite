{
    "name": "Exim Export Profitability",
    "summary": "IDR-first export estimates, Incoterm cost allocation, margin and cash-flow planning before quotation review.",
    "version": "20.0.0.1.1", "author": "AIRIV", "category": "Hidden", "license": "LGPL-3",
    "depends": ["exim_structured_costing", "exim_workspace_ui", "exim_idr_exchange"],
    "assets": {"web.assets_backend": [
        "exim_export_profitability/static/src/profitability.xml",
        "exim_export_profitability/static/src/profitability.js",
        "exim_export_profitability/static/src/profitability.scss",
    ]},
    "application": False, "installable": True,
}
