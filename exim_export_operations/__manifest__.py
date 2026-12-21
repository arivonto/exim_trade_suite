{
    "name": "Exim Export Operations",
    "summary": "Connect approved export orders with native delivery, costs, and receivables.",
    "version": "20.0.0.1.0",
    "category": "Sales/Sales",
    "author": "Exim",
    "license": "LGPL-3",
    "depends": ["exim_buyer_intake", "sale_stock"],
    "data": ["security/exim_operations.xml", "views/delivery_views.xml", "views/order_and_invoice_views.xml"],
    "installable": True,
}
