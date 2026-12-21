from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.tests import tagged


@tagged("post_install","-at_install")
class TestImportDesk(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company=cls.env.company
        cls.company=company
        def staff(name,groups,company=company):
            return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name":name,"login":name.lower().replace(" ","-"),"company_id":company.id,
                "company_ids":[Command.set(company.ids)],"group_ids":[Command.set(
                    (cls.env.ref("base.group_user")|cls.env["res.groups"].browse([cls.env.ref(x).id for x in groups])).ids)]})
        cls.buyer=staff("G05 Purchasing",["purchase.group_purchase_user"])
        cls.ops=staff("G05 Operations",["exim_export_operations.group_exim_operations"])
        cls.finance=staff("G05 Finance",["exim_quote_review.group_exim_finance","account.group_account_invoice"])
        cls.sales=staff("G05 Sales",["sales_team.group_sale_salesman"])
        cls.outside=staff("G05 Other Operations",["exim_export_operations.group_exim_operations"],
                          cls.env["res.company"].sudo().create({"name":"G05 Other Company"}))
        cls.product=cls.env["product.product"].sudo().create({
            "name":"G05 Fictional Imported Coffee","type":"consu","is_storable":True,"purchase_ok":True,
            "purchase_method":"receive","categ_id":cls.product_category.id,"supplier_taxes_id":[Command.clear()]})
        cls.partner_a.supplier_rank=1

    def _work(self,u):
        return self.env["exim.workspace.ui"].with_user(u)

    def _record(self):
        w=self.env["exim.import.wizard"].with_user(self.buyer).create({
            "mode":"rfq","supplier_id":self.partner_a.id,"product_id":self.product.id,"quantity":10,"price":100,
            "expected_on":fields.Date.context_today(self.env["exim.import.wizard"])})
        w.action_apply()
        return self.env["exim.import.case"].with_user(self.buyer).search(
            [("purchase_id.partner_id","=",self.partner_a.id)],order="id desc",limit=1)

    def _charge(self,case,stage,value,ref):
        self.env["exim.import.wizard"].with_user(self.finance).create({
            "mode":"charge","case_id":case.id,"stage":stage,"category":"freight","amount":value,
            "reference":ref,"cost_on":fields.Date.context_today(case)}).action_apply()

    def test_native_partial_receipt_supplier_bill_and_landed_variance(self):
        case=self._record()
        po=case.purchase_id
        self.assertEqual(po.state,"draft")
        self._work(self.buyer).run_step("import_case",case.id,"im_confirm")
        self.assertEqual(po.state,"purchase")
        pick=po.sudo().picking_ids.with_user(self.ops)
        self.assertEqual(len(pick),1)
        pick.move_ids.quantity=4
        pick.move_ids.picked=True
        pick.with_context(skip_backorder=True).button_validate()
        self.assertEqual(po.order_line.qty_received,4)
        self.assertEqual(self._work(self.ops).get_screen("import_case",case.id)["side"][0]["pill"],"Partially Received")
        self.assertEqual(len(po.sudo().picking_ids),2)
        with self.assertRaises(AccessError):
            self._work(self.finance).run_step("import_case",case.id,"im_bill")
        back=po.sudo().picking_ids.filtered(lambda p:p.backorder_id==pick).with_user(self.ops)
        back.move_ids.quantity=6
        back.move_ids.picked=True
        back.with_context(skip_backorder=True).button_validate()
        self.assertEqual(po.order_line.qty_received,10)
        self._charge(case,"estimate",120,"G05-EST")
        self._charge(case,"actual",150,"G05-ACTUAL")
        self._work(self.finance).run_step("import_case",case.id,"im_bill")
        bill=po.sudo().invoice_ids.with_user(self.finance)
        self.assertEqual(len(bill),1)
        bill.invoice_date=fields.Date.context_today(bill)
        self._work(self.finance).run_step("import_case",case.id,f"im_post:{bill.id}")
        self.assertEqual(bill.state,"posted")
        screen=self._work(self.finance).get_screen("import_case",case.id)
        self.assertEqual(screen["side"][0]["pill"],"Receipt and Bill Matched")
        self.assertIn(["Operational landed total",f"{po.currency_id.name} 1,150.00"],screen["main"][-1]["pairs"])
        self.assertIn(["Estimated landed total",f"{po.currency_id.name} 1,120.00"],screen["main"][-1]["pairs"])
        bill._reverse_moves(default_values_list=[{"ref":"G05 Fictional reversal","invoice_date":fields.Date.context_today(bill)}],cancel=True)
        self.assertEqual(self._work(self.finance).get_screen("import_case",case.id)["side"][0]["pill"],"Review Bill Correction")

    def test_company_role_boundaries_and_no_po_confirmation_by_ops(self):
        case=self._record()
        for user in (self.sales,self.outside):
            with self.assertRaises(AccessError):
                self._work(user).get_screen("import_case",case.id)
        with self.assertRaises(AccessError):
            self._work(self.ops).run_step("import_case",case.id,"im_confirm")
        with self.assertRaises(AccessError):
            self._work(self.ops).run_step("import_case",case.id,"im_charge")
        with self.assertRaises(AccessError):
            self._work(self.buyer).run_step("import_case",case.id,"im_bill")
        self.assertEqual(case.purchase_id.state,"draft")

    def test_rfq_uses_explicit_idr_supplier_currency(self):
        idr = self.env.ref("base.IDR")
        idr.sudo().active = True
        wizard = self.env["exim.import.wizard"].with_user(self.buyer).create({
            "mode": "rfq", "supplier_id": self.partner_a.id, "product_id": self.product.id,
            "quantity": 5, "price": 150000, "rfq_currency_id": idr.id})
        wizard.action_apply()
        case = self.env["exim.import.case"].with_user(self.buyer).search(
            [("purchase_id.partner_id", "=", self.partner_a.id)], limit=1)
        self.assertEqual(case.purchase_id.currency_id, idr)
        self.assertEqual(case.purchase_id.order_line.price_unit, 150000)
