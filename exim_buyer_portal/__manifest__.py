{
    "name": "Exim Buyer Portal",
    "version": "20.0.0.1.3",
    "author": "AIRIV",
    "category": "Hidden",
    "license": "LGPL-3",
    "depends": ["exim_trade_documents", "web", "portal", "exim_workspace_ui"],
    "data": ["security/groups.xml", "security/ir.access.csv",
             "views/shares.xml", "views/portal.xml"],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
