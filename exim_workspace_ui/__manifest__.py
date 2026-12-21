{
    "name": "Exim Export Workspace",
    "summary": "Role-based export desk and commercial decision workspace.",
    "version": "20.0.0.1.9",
    "category": "Sales/Sales",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_structured_costing", "exim_export_order", "web"],
    "data": ["views/workspace.xml", "views/dialogs.xml", "views/developer_contact.xml"],
    "assets": {"web.assets_backend": [
      "exim_workspace_ui/static/src/workspace.js",
      "exim_workspace_ui/static/src/workspace.xml",
      "exim_workspace_ui/static/src/workspace.scss",
    ]},
    "installable": True,
}
