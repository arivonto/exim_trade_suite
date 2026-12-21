from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestEximShipmentAndPayment(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company = cls.env.company
        internal = cls.env.ref("base.group_user")
        def user(name, *group_refs):
            groups = internal | cls.env["res.groups"].union(*(cls.env.ref(x) for x in group_refs))
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name": name, "login": name.lower().replace(" ", "_"), "company_id": company.id,
                "company_ids": [Command.set(company.ids)], "group_ids": [Command.set(groups.ids)],
            })
        cls.exim_sales = user("Exim QA Order Sales", "sales_team.group_sale_salesman")
        cls.exim_finance = user("Exim QA Invoice Finance", "exim_quote_review.group_exim_finance", "account.group_account_invoice")
        cls.exim_ops = user("Exim QA Shipment Operator", "exim_export_operations.group_exim_operations")
        company.exim_finance_user_id = cls.exim_finance
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        if not cls.warehouse:
            cls.warehouse = cls.env["stock.warehouse"].create({"name": "Exim QA Warehouse", "code": "EXQA", "company_id": company.id})
        cls.export_product = cls.env["product.product"].create({
            "name": "Exim QA Coffee", "type": "consu", "is_storable": True, "invoice_policy": "order",
            "list_price": 250, "categ_id": cls.product_category.id,
            "taxes_id": [Command.clear()], "supplier_taxes_id": [Command.clear()],
        })
        cls.env["stock.quant"]._update_available_quantity(cls.export_product, cls.warehouse.lot_stock_id, 10)
        cls.inquiry = cls.env["crm.lead"].with_user(cls.exim_sales).with_context(tracking_disable=True).create({
            "name": "Exim QA Inquiry", "type": "opportunity", "partner_id": cls.partner_a.id,
            "company_id": company.id, "user_id": cls.exim_sales.id,
            "exim_is_buyer_inquiry": True, "exim_contact_verified": True,
            "exim_inquiry_reference": "EXIM-QA-OPS-01", "exim_commodity_interest": "Coffee",
            "email_from": "exim-buyer@example.invalid",
        })
        cls.inquiry.action_exim_qualify_inquiry()
        cls.order = cls.env["sale.order"].with_user(cls.exim_sales).with_context(tracking_disable=True).create({
            "partner_id": cls.partner_a.id, "company_id": company.id, "user_id": cls.exim_sales.id,
            "opportunity_id": cls.inquiry.id, "warehouse_id": cls.warehouse.id,
            "exim_trade_term": "FOB Jakarta", "exim_route": "Jakarta to Singapore",
            "exim_goods_cost": 1300, "exim_freight_cost": 0, "exim_insurance_cost": 0,
            "exim_origin_cost": 200, "exim_other_cost": 0, "exim_costs_complete": True,
            "order_line": [Command.create({
                "product_id": cls.export_product.id, "product_uom_qty": 10, "price_unit": 250,
                "tax_ids": [Command.clear()],
            })],
        })
        cls.order.with_user(cls.exim_sales).action_exim_submit_review()
        cls.order.with_user(cls.exim_finance).action_exim_finance_approve()
        cls.order.with_user(cls.exim_sales).action_confirm()

    def test_linked_shipment_and_actual_costs(self):
        picking = self.order.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing")
        self.assertEqual(len(picking), 1)
        ops = picking.with_user(self.exim_ops)
        self.assertTrue(ops.exim_is_export_delivery)
        self.assertEqual(ops.exim_inquiry_reference, "EXIM-QA-OPS-01")
        self.assertEqual(ops.exim_trade_term, "FOB Jakarta")
        with self.assertRaises(AccessError):
            picking.with_user(self.exim_sales).action_exim_book_shipment()
        with self.assertRaises(UserError):
            ops.action_exim_book_shipment()
        ops.exim_transport_reference = "EXIM-QA-SEA-001"
        ops.action_exim_book_shipment()
        with self.assertRaises(UserError):
            ops.action_exim_dispatch_shipment()
        ops.with_context(skip_backorder=True).button_validate()
        self.assertEqual(ops.state, "done")
        ops.action_exim_dispatch_shipment()
        ops.action_exim_deliver_shipment()
        ops.exim_actual_seller_cost = 1550
        self.assertFalse(self.order.exim_actual_costs_complete)
        ops.exim_actual_costs_confirmed = True
        self.assertTrue(self.order.exim_actual_costs_complete)
        self.assertEqual(self.order.exim_approved_contribution, 1000)
        self.assertEqual(self.order.exim_actual_contribution, 950)
        self.assertTrue(ops.exim_booked_at and ops.exim_dispatched_at and ops.exim_delivered_at)

    def test_native_partial_and_final_reconciliation(self):
        with self.assertRaises(AccessError):
            self.order.with_user(self.exim_sales)._create_invoices()
        finance_order = self.order.with_user(self.exim_finance)
        invoice = finance_order._create_invoices()
        self.assertEqual(invoice.exim_inquiry_references, "EXIM-QA-OPS-01")
        invoice.action_post()
        self.assertAlmostEqual(invoice.amount_residual, 2500)
        journal = self.company_data["default_journal_bank"]
        for amount, expected_residual in ((1000, 1500), (1500, 0)):
            wizard = self.env["account.payment.register"].with_user(self.exim_finance).with_context(
                active_model="account.move", active_ids=invoice.ids,
            ).create({
                "journal_id": journal.id, "payment_date": fields.Date.today(), "amount": amount,
                "payment_method_line_id": self.inbound_payment_method_line.id,
            })
            payments = wizard._create_payments()
            self.assertEqual(len(payments), 1)
            self.assertAlmostEqual(invoice.amount_residual, expected_residual)
        self.assertTrue(invoice.line_ids.filtered(lambda line: line.account_type == "asset_receivable").reconciled)
        self.assertIn(invoice.payment_state, ("paid", "in_payment"))
