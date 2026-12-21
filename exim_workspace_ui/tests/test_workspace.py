from copy import deepcopy

from odoo import Command
from odoo.addons.exim_structured_costing.tests import test_structured_costing
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestEximWorkspace(test_structured_costing.TestStructuredCosting):

    def test_payer_comparison_and_reapproval_are_not_a_simulation_write(self):
        wizard = self._editor()
        inputs = []
        for code, value, stage, payer in (
            ("Goods and packing",11000,"fob","seller"),
            ("Freight and insurance",1700,"cif","seller"),
            ("Destination duty",1250,"landed","buyer"),
            ("Commercial overhead",625,"none","seller"),
        ):
            inputs.append(Command.create({
                "code":code, "amount_text":str(value), "stage":stage, "party":payer,
                "source_currency":self.order.currency_id.name, "evidence_reference":"Synthetic fixture",
                "evidence_type":"estimated",
            }))
        wizard.line_ids = inputs
        wizard.action_apply()
        self.order.exim_costs_complete = True
        sales = self.env["exim.workspace.ui"].with_user(self.sales)
        finance = self.env["exim.workspace.ui"].with_user(self.finance)
        original = deepcopy(self.order.exim_cost_sheet)
        comparison = sales.get_screen("cost",self.order.id)["side"][0]["rows"]
        self.assertEqual(comparison[-1],["Margin","46.7%","41.7%"])
        self.assertEqual(comparison[0][1],comparison[0][2])
        self.assertEqual(self.order.exim_cost_sheet,original)
        sales.run_step("quote",self.order.id,"next")
        finance.run_step("approval",self.order.id,"next")
        self.assertEqual(self.order.exim_review_status,"approved")
        editor=self._editor()
        editor.line_ids.filtered(lambda line:line.code=="Destination duty").party="seller"
        editor.action_apply()
        self.order.exim_costs_complete=True
        data=sales.get_screen("quote",self.order.id)
        self.assertEqual(data["side"][0]["pill"],"Reapproval Required")
        self.assertEqual(data["side"][0]["feature"],"41.7%")
        with self.assertRaises(UserError):
            self.order.action_confirm()
        self.assertEqual(self.order.exim_review_snapshot["structured_cost_sheet"],original)

    def test_workspace_recognizes_existing_company_and_role_permissions(self):
        within = self.env["exim.workspace.ui"].with_user(self.sales)
        outside = self.env["exim.workspace.ui"].with_user(self.outside)
        self.assertEqual(within.get_screen("quote",self.order.id)["title"],"Quote Review")
        with self.assertRaises(AccessError):
            outside.get_screen("quote",self.order.id)
        with self.assertRaises(AccessError):
            within.get_screen("payments")
        with self.assertRaises(AccessError):
            within.run_step("quote",self.order.id,"sudo")

    def test_workspace_record_editor_keeps_launching_context(self):
        work=self.env["exim.workspace.ui"].with_user(self.sales)
        action=work.run_step("quote",self.order.id,"native")
        self.assertEqual(action["target"],"new")
        self.assertEqual(action["views"],[[self.env.ref("exim_workspace_ui.dialog_quote").id,"form"]])
        self.assertTrue(action["context"]["exim_embedded"])
        self.assertEqual(action["res_id"],self.order.id)
        with self.assertRaises(AccessError):
            work.run_step("payment",1,"register_payment")

    def test_finance_cannot_execute_export_sales_actions_without_separate_assignment(self):
        self.order.exim_costs_complete = True
        finance = self.env["exim.workspace.ui"].with_user(self.finance)
        lead_model = self.env["crm.lead"].with_user(self.finance)
        self.assertNotIn("Buyer Inquiries", [item["label"] for item in finance.get_screen()["nav"]])
        self.assertNotIn("new_inquiry", [item["key"] for item in finance.get_screen()["actions"]])
        with self.assertRaises(AccessError):
            finance.run_step("desk",None,"new_inquiry")
        with self.assertRaises(AccessError):
            lead_model.with_context(default_exim_is_buyer_inquiry=True).create({"name":"Denied synthetic export"})
        with self.assertRaises(AccessError):
            self.order.with_user(self.finance).write({"exim_trade_term":"FOB"})
        with self.assertRaises(AccessError):
            self.order.order_line.with_user(self.finance).write({"price_unit":99})
        with self.assertRaises(AccessError):
            self.order.with_user(self.finance).action_exim_submit_review()
        self.order.action_exim_submit_review()
        finance.run_step("approval",self.order.id,"next")
        self.assertEqual(self.order.exim_review_status,"approved")
        with self.assertRaises(AccessError):
            self.order.with_user(self.finance).action_confirm()
        self.finance.group_ids = [Command.link(self.env.ref("exim_quote_review.group_exim_dual_sales_finance").id)]
        self.assertIn("new_inquiry", [item["key"] for item in finance.get_screen()["actions"]])

    def test_pending_quotation_appears_once_in_dual_role_export_desk(self):
        self.order.exim_costs_complete = True
        self.order.action_exim_submit_review()
        self.finance.group_ids = [Command.link(self.env.ref("exim_quote_review.group_exim_dual_sales_finance").id)]
        work = self.env["exim.workspace.ui"].with_user(self.finance)
        expected = [row for row in work.get_screen()["queue"] if row["ref"]==self.order.name]
        self.assertEqual(len(expected),1)
        self.assertEqual(expected[0]["target"],"approval")
        self.order.with_user(self.finance).action_exim_finance_approve()
        expected = [row for row in work.get_screen()["queue"] if row["ref"]==self.order.name]
        self.assertEqual(len(expected),1)
        self.assertEqual(expected[0]["target"],"quote")
