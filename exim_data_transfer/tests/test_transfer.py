import base64

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged

from ..models.transfer import BUYER, RFQ, HEADERS, make_csv


@tagged("post_install", "-at_install")
class TestTradeDataTransfer(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company=cls.env.company
        def user(login, refs):
            groups=cls.env.ref("base.group_user") | cls.env["res.groups"].browse([cls.env.ref(ref).id for ref in refs])
            return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name":login,"login":login,"company_id":cls.company.id,"company_ids":[Command.set(cls.company.ids)],
                "group_ids":[Command.set(groups.ids)]})
        cls.sales=user("data-transfer-sales",["sales_team.group_sale_salesman"])
        cls.buy=user("data-transfer-buy",["purchase.group_purchase_user"])
        cls.ops=user("data-transfer-ops",["exim_export_operations.group_exim_operations"])
        cls.buyer=cls.env["res.partner"].create({"name":"QA Buyer Import","ref":"BUYER-TEST","company_id":cls.company.id})
        cls.supplier=cls.env["res.partner"].create({"name":"QA Supplier Import","ref":"VENDOR-TEST","company_id":cls.company.id,"supplier_rank":1})
        cls.product=cls.env["product.product"].create({"name":"QA Imported Stock","default_code":"QA-CODE",
            "type":"consu","is_storable":True,"purchase_ok":True,"categ_id":cls.product_category.id,
            "supplier_taxes_id":[Command.clear()]})

    def _raw(self,mode,rows):
        # Tests exercise the actual CSV input (not the spreadsheet-neutralized download).
        return base64.b64encode((",".join(HEADERS[mode])+"\n"+ "\n".join(",".join(r) for r in rows)).encode()).decode()

    def _w(self,u,mode,rows):
        return self.env["exim.data.transfer.wizard"].with_user(u).with_context(allowed_company_ids=self.company.ids).create({
            "dataset":mode,"payload":self._raw(mode,rows),"filename":"incoming.csv"})

    def test_buyer_preview_draft_and_replay(self):
        row=("Q_A","Regional buyer request","BUYER-TEST","Coffee",""," +6281234567890".strip())
        w=self._w(self.sales,BUYER,[row])
        lead=self.env["crm.lead"].sudo()
        with self.assertRaises(ValidationError):
            w.action_import()
        w.action_validate()
        self.assertFalse(lead.search([("exim_inquiry_reference","=","Q_A")]))
        self.assertEqual(w.validated_rows,1)
        w.action_import()
        record=lead.search([("exim_inquiry_reference","=","Q_A")])
        self.assertEqual(record.partner_id,self.buyer)
        self.assertEqual(record.company_id,self.company)
        self.assertEqual(record.user_id,self.sales)
        self.assertFalse(record.exim_contact_verified or record.exim_qualified_at)
        with self.assertRaises(ValidationError):
            self._w(self.sales,BUYER,[row]).action_validate()
        similar=("QXA","Different key","BUYER-TEST","Coffee","user@example.invalid","")
        self._w(self.sales,BUYER,[similar]).action_validate()

    def test_import_rfq_uses_existing_workflow_and_exports(self):
        row=("RFC-10","VENDOR-TEST","QA-CODE","12.5","200",self.company.currency_id.name,"")
        w=self._w(self.buy,RFQ,[row])
        w.action_validate()
        w.action_import()
        trace=self.env["exim.data.transfer.receipt"].sudo().search([("reference","=","RFC-10")])
        po=trace.purchase_id
        self.assertEqual(po.partner_id,self.supplier)
        self.assertEqual(po.state,"draft")
        self.assertEqual(po.order_line.product_qty,12.5)
        self.assertEqual(po.order_line.price_unit,200)
        self.assertFalse(po.invoice_ids or po.picking_ids)
        self.assertTrue(self.env["exim.import.case"].sudo().search([("purchase_id","=",po.id)]))
        wks=self.env["exim.workspace.ui"].with_user(self.buy).with_context(allowed_company_ids=self.company.ids)
        out=wks._transfer_csv("import_orders").decode("utf-8-sig")
        self.assertIn(po.name,out)
        self.assertIn("QA Supplier Import",out)
        self.assertNotIn("bank",out.lower())

    def test_invalid_roles_files_and_preview_change(self):
        row=("Q-401","First","BUYER-TEST","Coffee","x@example.invalid","")
        w=self._w(self.sales,BUYER,[row])
        w.action_validate()
        w.payload=self._raw(BUYER,[("Q-402","Changed","BUYER-TEST","Tea","x@example.invalid","")])
        self.assertFalse(w.seal)
        with self.assertRaises(ValidationError):
            w.action_import()
        with self.assertRaises(AccessError):
            self._w(self.buy,BUYER,[row]).action_validate()
        with self.assertRaises(AccessError):
            self.env["exim.workspace.ui"].with_user(self.ops)._transfer_csv("export_orders")
        invalid=self._w(self.sales,BUYER,[("Q-403","Invalid","UNKNOWN","Tea","x@example.invalid","")])
        with self.assertRaises(ValidationError):
            invalid.action_validate()
        self.env["ir.config_parameter"].sudo().set_bool("exim_data_transfer.import_disabled",True)
        with self.assertRaises(AccessError):
            w.action_validate()
        self.assertNotIn("=CALL",make_csv(["Name"],[("safe",)]).decode())
        self.assertIn("'=1+1",make_csv(["Name"],[("=1+1",)]).decode())
        self.assertIn("'-@mock",make_csv(["Name"],[("-@mock",)]).decode())

    def test_company_scoping_and_atomic_rejection(self):
        extra=self.env["res.company"].sudo().create({"name":"QA different legal company"})
        self.env["res.partner"].sudo().create({"name":"Foreign Company Buyer","ref":"OTHER-BUYER","company_id":extra.id})
        rows=[("VALID-1","Good","BUYER-TEST","Coffee","ok@example.invalid",""),
              ("INVALID-2","Foreign","OTHER-BUYER","Tea","foreign@example.invalid","")]
        w=self._w(self.sales,BUYER,rows)
        with self.assertRaises(ValidationError):
            w.action_validate()
        self.assertFalse(self.env["crm.lead"].sudo().search([("exim_inquiry_reference","=","VALID-1")]))
        with self.assertRaises(AccessError):
            w.write({"company_id":extra.id})
