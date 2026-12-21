{
    "name": "Exim Quote Review",
    "summary": "Review export quote costs and request internal Finance review.",
    "version": "20.0.0.3.2",
    "category": "Sales/Sales",
    "author": "Exim",
    "license": "LGPL-3",
    "depends": ["sale_management", "mail"],
    "data": [
        "security/exim_security.xml",
        "security/ir.access.csv",
        "data/activity_type.xml",
        "views/sale_order_views.xml",
        "views/res_company_views.xml",
    ],
    "demo": ["demo/quote_demo.xml"],
    "assets": {
        "web.assets_backend": [
            "exim_quote_review/static/src/quote_review.js",
            "exim_quote_review/static/src/quote_review.xml",
            "exim_quote_review/static/src/quote_review.scss",
        ],
    },
    "application": False,
    "installable": True,
}
