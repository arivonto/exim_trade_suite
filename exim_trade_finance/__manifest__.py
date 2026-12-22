{
    "name": "Exim Trade Finance",
    "summary": "Internal documentary credit register for Indonesian importers and exporters.",
    "version": "20.0.0.1.0",
    "category": "Hidden",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_workspace_ui", "exim_import_desk", "exim_trade_documents",
                "exim_export_margin", "exim_import_resale_margin", "exim_idr_exchange", "account"],
    "data": ["security/ir.access.csv", "data/sequence.xml", "views/finance.xml"],
    "application": False,
    "installable": True,
}
