{
    "name": "Exim Advanced Freight",
    "summary": "Operational freight file with marine, air and road routing and cost review.",
    "version": "20.0.0.1.0",
    "category": "Hidden",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_freight_desk", "exim_import_desk", "stock", "mail", "exim_buyer_portal"],
    "data": ["security/ir.access.csv", "data/sequence.xml", "views/freight.xml", "views/buyer_tracking.xml"],
    "installable": True,
    "application": False,
}
