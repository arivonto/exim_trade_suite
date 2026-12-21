{
    "name": "Exim Export Margin Report",
    "summary": "Compare approved export contribution with verified seller costs and posted net sales.",
    "version": "20.0.0.1.0", "author": "AIRIV", "category": "Sales/Sales", "license": "LGPL-3",
    "depends": ["exim_export_suite"],
    "assets": {"web.assets_backend": [
        "exim_export_margin/static/src/margin.xml",
        "exim_export_margin/static/src/margin.js",
        "exim_export_margin/static/src/margin.scss",
    ]},
    "application": False, "installable": True,
}
