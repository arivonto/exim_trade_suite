{
    "category": "Hidden",
    "name": "Exim Buyer CRM",
    "summary": "Qualified buyer pipeline, internal follow-up and native quotation handoff.",
    "version": "20.0.0.1.0",
    "author": "AIRIV",
    "license": "LGPL-3",
    "depends": ["exim_export_suite"],
    "data": ["security/ir.access.csv", "views/followup.xml"],
    "assets": {"web.assets_backend": ["exim_buyer_crm/static/src/workspace.xml"]},
    "installable": True,
    "application": False,
}

