{
    "name": "EXIM Trade Control Tower",
    "summary": "Monitor stock, transfer milestones, document readiness and bottlenecks in EXIM.",
    "version": "20.0.0.1.3",
    "category": "Hidden",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_workspace_ui", "exim_advanced_freight", "exim_trade_documents", "exim_import_desk"],
    "data": ["views/stock_monitor.xml"],
    "assets": {"web.assets_backend": [
        "exim_trade_control_tower/static/src/tower.js",
        "exim_trade_control_tower/static/src/tower.xml",
        "exim_trade_control_tower/static/src/tower.scss",
    ]},
    "installable": True,
}
