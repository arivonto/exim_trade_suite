{
    "name": "Exim IDR Exchange",
    "summary": "On-demand IDR supplier conversion and Indonesian tax exchange worksheet without changing posted records.",
    "version": "20.0.0.1.0", "author": "AIRIV", "category": "Accounting/Accounting", "license": "LGPL-3",
    "depends": ["exim_export_suite"],
    "assets": {"web.assets_backend": ["exim_idr_exchange/static/src/exchange.xml",
                                      "exim_idr_exchange/static/src/exchange.js"]},
    "application": False, "installable": True,
}
