{
    "name": "Exim Buyer Portal",
    "version": "20.0.0.1.1",
    "author": "AIRIV",
    "category": "Hidden",
    "license": "LGPL-3",
    "depends": ["exim_trade_documents", "web"],
    "data": ["security/groups.xml", "security/ir.access.csv",
             "views/shares.xml", "views/portal.xml"],
    "post_init_hook": "post_init_hook",
    "installable": True,
}
