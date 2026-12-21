from odoo import fields
from odoo.addons.exim_export_operations.tests import test_shipment_and_payment
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestExportOrderWorkspace(test_shipment_and_payment.TestEximShipmentAndPayment):

    def test_workspace_shipment_and_receivables_handoff(self):
        order = self.order.with_user(self.exim_finance)
        self.assertTrue(order.exim_workspace)
        sales = self.order.with_user(self.exim_sales)
        self.assertEqual(sales._exim_workspace_step()[:2], ("Shipment", "Planned"))
        self.assertFalse(sales._exim_workspace_step()[-1])
        with self.assertRaises(UserError):
            sales.action_exim_workspace_next()
        delivery = self.order.picking_ids.with_user(self.exim_ops)
        delivery.exim_transport_reference = "WORKSPACE-QA"
        delivery.action_exim_book_shipment()
        self.assertEqual(sales._exim_workspace_step()[1], "Booked")
        delivery.with_context(skip_backorder=True).button_validate()
        delivery.action_exim_dispatch_shipment()
        self.assertEqual(sales._exim_workspace_step()[1], "In Transit")
        delivery.action_exim_deliver_shipment()
        self.assertEqual(order.action_exim_workspace_next()["res_model"], "sale.advance.payment.inv")
        invoice = order._create_invoices()
        self.assertEqual(order._exim_workspace_step()[1], "Draft Invoice")
        self.assertEqual(order.action_exim_workspace_next()["res_id"], invoice.id)
        self.assertFalse(sales._exim_workspace_step()[-1])
        invoice.action_post()
        self.assertEqual(order._exim_workspace_step()[1], "Awaiting Payment")
        journal = self.company_data["default_journal_bank"]
        for amount, expected in ((1000, "Partially Paid"), (1500, None)):
            wizard = self.env["account.payment.register"].with_user(self.exim_finance).with_context(
                active_model="account.move", active_ids=invoice.ids,
            ).create({
                "journal_id": journal.id, "payment_date": fields.Date.today(), "amount": amount,
                "payment_method_line_id": self.inbound_payment_method_line.id,
            })
            wizard._create_payments()
            if expected:
                self.assertEqual(order._exim_workspace_step()[1], expected)
        self.assertEqual(invoice.amount_residual, 0)
        self.assertIn(order._exim_workspace_step()[1], ("Paid", "Payment in Progress"))
        if invoice.payment_state == "paid":
            self.assertEqual(order._exim_workspace_step()[3], "Operations")
            delivery.exim_actual_costs_confirmed = True
            self.assertEqual(order._exim_workspace_step()[2], "Workflow complete.")
