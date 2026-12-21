{
    "name": "Exim Data Transfer",
    "summary": "Validated CSV draft import and role-scoped trade exports.",
    "version": "20.0.0.1.0",
    "category": "Hidden",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_import_desk", "exim_buyer_intake"],
    "data": ["security/ir.access.csv", "views/transfer.xml"],
    "installable": True, "application": False,
}
