from datetime import timedelta

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestTradeFinanceWorkspace(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company=cls.env.company
        cls.partner=cls.env["res.partner"].create({"name":"Trade Finance QA counterparty"})
        cls.bank=cls.env["res.partner"].create({"name":"Fictional QA Bank"})
        def employee(name, groups):
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name":name,"login":name,"company_id":cls.company.id,"company_ids":[Command.set(cls.company.ids)],
                "group_ids":[Command.set([cls.env.ref(g).id for g in (["base.group_user"]+groups)])],
            })
        cls.finance=employee("g12-workspace-finance",["exim_quote_review.group_exim_finance","account.group_account_invoice"])
        cls.unassigned=employee("g12-workspace-other",["exim_quote_review.group_exim_finance","account.group_account_invoice"])
        cls.sales=employee("g12-workspace-sales",["sales_team.group_sale_salesman"])
        cls.ops=employee("g12-workspace-ops",["exim_export_operations.group_exim_operations"])
        cls.company.exim_finance_user_id=cls.finance
        cls.order=cls.env["sale.order"].with_user(cls.sales).create({"partner_id":cls.partner.id,"company_id":cls.company.id,
            "exim_trade_term":"FOB Jakarta","exim_route":"Jakarta to fictional destination",
            "order_line":[Command.create({"product_id":cls.product_a.id,"product_uom_qty":1,"price_unit":1000,"tax_ids":[Command.clear()]})]})
        cls.rec=cls.env["exim.trade.finance"].with_user(cls.finance).create({
            "partner_id":cls.partner.id,"bank_id":cls.bank.id,"amount":1000,"expiry_date":fields.Date.today()+timedelta(days=30),
            "sale_id":cls.order.id,"direction":"export","instrument":"lc"})
        cls.workspace=cls.env["exim.workspace.ui"]
    def test_workspace_navigation_and_linked_order(self):
        w=self.workspace.with_user(self.finance)
        data=w.get_screen("desk")
        self.assertEqual(sum(x["key"]=="trade_finance" for x in data["nav"]),1)
        queue=w.get_screen("trade_finance")
        self.assertTrue(any(x["id"]==self.rec.id for x in queue["queue"]))
        detail=w.get_screen("trade_finance_case",self.rec.id)
        self.assertEqual(detail["metrics"][0][0],"Face Value")
        self.assertEqual(detail["metrics"][1][0],"Utilized")
        self.assertTrue(any(b["title"]=="Bank Charges & FX" for b in detail["main"]))
        form=w.run_step("trade_finance_case",self.rec.id,"tf_edit")
        self.assertEqual(form["res_id"],self.rec.id)
        self.assertTrue(any(b["title"]=="Trade Finance / LC" for b in w.get_screen("quote",self.order.id)["main"]))
        action=w.run_step("quote",self.order.id,"tf_new_linked")
        self.assertEqual(action["context"]["default_sale_id"],self.order.id)
        self.assertEqual(action["context"]["default_direction"],"export")
        self.assertEqual(w.run_step("quote",self.order.id,"tf_related")["params"]["ident"],self.rec.id)
    def test_workspace_roles_and_native_read(self):
        for user in (self.sales,self.ops,self.unassigned):
            w=self.workspace.with_user(user)
            self.assertFalse(any(x["key"]=="trade_finance" for x in w.get_screen("desk")["nav"]))
            with self.assertRaises(AccessError):
                w.get_screen("trade_finance_case",self.rec.id)
            with self.assertRaises(AccessError):
                w.run_step("trade_finance",None,"tf_new")
            with self.assertRaises(AccessError):
                self.rec.with_user(user).check_access("read")
