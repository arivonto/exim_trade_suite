from odoo import Command, fields
from odoo.addons.exim_export_operations.tests.test_shipment_and_payment import TestEximShipmentAndPayment
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestMarginReport(TestEximShipmentAndPayment):
    def _workspace(self):
        return self.env["exim.workspace.ui"].with_user(self.exim_finance)

    def _new_order(self, price=2500):
        order = self.order.with_user(self.exim_sales).copy({
            "exim_goods_cost": 11000, "exim_freight_cost": 1500, "exim_insurance_cost": 200,
            "exim_origin_cost": 1875, "exim_other_cost": 0, "exim_costs_complete": True,
            "order_line": [Command.create({"product_id": self.export_product.id,
                "product_uom_qty": 10, "price_unit": price, "tax_ids": [Command.clear()]})],
        })
        order.action_exim_submit_review()
        order.with_user(self.exim_finance).action_exim_finance_approve()
        order.action_confirm()
        return order

    def _verified(self):
        order = self._new_order()
        self.assertEqual(order.exim_review_snapshot["seller_cost"], 14575)
        picking = order.sudo().picking_ids
        picking.action_assign()
        picking.move_ids.quantity = 10
        picking.move_ids.picked = True
        p = picking.with_user(self.exim_ops)
        p.exim_transport_reference = "G09-BOOKED"
        p.action_exim_book_shipment()
        p.with_context(skip_backorder=True).button_validate()
        p.action_exim_dispatch_shipment()
        p.action_exim_deliver_shipment()
        p.write({"exim_actual_seller_cost": 14900, "exim_actual_costs_confirmed": True})
        invoice = order.with_user(self.exim_finance)._create_invoices()
        invoice.invoice_date = fields.Date.today()
        invoice.action_post()
        return order, invoice

    def test_verified_variance_and_reference_filters(self):
        order, invoice = self._verified()
        w = self._workspace()
        ref = order.sudo().picking_ids.name
        q = {"reference": ref, "currency": order.currency_id.name,
             "from": str(order.date_order.date()), "to": str(order.date_order.date())}
        result = w.get_screen("margin_report", payer=q)
        self.assertEqual(result["margin_count"], 1)
        row = result["margin_rows"][0]
        code = order.currency_id.name
        self.assertEqual(row["status"], "Verified")
        self.assertEqual(row["quoted"], f"{code} 10,425.00")
        self.assertEqual(row["actual"], f"{code} 10,100.00")
        self.assertEqual(row["variance"], f"{code} -325.00")
        self.assertEqual(row["direction"], "Unfavorable")
        self.assertEqual(result["margin_totals"][0]["variance"], row["variance"])
        case = w.get_screen("margin_case", order.id)
        self.assertEqual(case["side"][0]["pairs"][1][1], invoice.name)
        self.assertEqual(case["main"][1]["rows"][0][0], ref)

    def test_pending_and_reversed_do_not_create_actual_profit(self):
        w = self._workspace()
        pending = w.get_screen("margin_report", payer={"reference": self.order.name})
        self.assertEqual(pending["margin_rows"][0]["status"], "Pending")
        self.assertEqual(pending["margin_rows"][0]["actual"], "—")
        self.assertEqual(pending["margin_totals"][0]["count"], 0)
        order, invoice = self._verified()
        refund = invoice.sudo()._reverse_moves([{"date": fields.Date.today()}])
        if refund.state != "posted":
            refund.action_post()
        result = w.get_screen("margin_report", payer={"reference": order.name})
        row = result["margin_rows"][0]
        self.assertEqual(row["status"], "Reversed / Review")
        self.assertEqual(row["actual"], "—")
        self.assertEqual(row["refund_refs"], refund.name)
        self.assertEqual(result["margin_totals"][0]["count"], 0)

    def test_roles_company_and_invalid_filters(self):
        w = self._workspace()
        for user in (self.exim_sales, self.exim_ops):
            with self.assertRaises(AccessError):
                w.with_user(user).get_screen("margin_report")
        outside = self.env["res.company"].create({"name": "G09 Outside Company"})
        self.exim_finance.sudo().write({"company_ids": [Command.link(outside.id)]})
        with self.assertRaises(AccessError):
            w.with_company(outside).get_screen("margin_report")
        foreign = self.env["sale.order"].sudo().create({
            "company_id": outside.id, "partner_id": self.order.partner_id.id,
            "exim_finance_decision": "approved", "state": "sale"})
        with self.assertRaises(AccessError):
            w.get_screen("margin_case", foreign.id)
        with self.assertRaises(UserError):
            w.get_screen("margin_report", payer={"from": "2026-12-31", "to": "2026-12-01"})
