{
    "name": "Exim Export Orders",
    "summary": "One export order, one next step.",
    "version": "20.0.0.1.1",
    "category": "Sales/Sales",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_export_operations"],
    "data": ["views/export_order.xml"],
    "assets": {"web.assets_backend": ["exim_export_order/static/src/export_order.scss"]},
    "installable": True,
}
