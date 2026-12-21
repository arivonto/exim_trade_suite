{
    "name": "EXIM TRADE SUITE",
    "summary": "Indonesian-focused export workflow with an optional Import Desk.",
    "version": "20.0.0.3.6",
    "category": "Sales/Sales",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_export_operations", "exim_structured_costing", "exim_export_order", "exim_workspace_ui"],
    "data": ["views/app_profile.xml"],
    "assets": {"web.assets_backend": ["exim_export_suite/static/src/app_profile.scss"]},
    "application": True,
    "installable": True,
}
