from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestImportResale(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        idr = cls.env.ref("base.IDR")
        account_data = cls.setup_other_company(name="G10 Indonesia QA", currency_id=idr.id)
        cls.company = account_data["company"]
        cls.E = cls.env["res.company"].sudo().with_company(cls.company).env
        cls.today = fields.Date.today()
        def staff(label, refs):
            groups = cls.E.ref("base.group_user") | cls.E["res.groups"].browse([cls.E.ref(x).id for x in refs])
            return cls.E["res.users"].with_context(no_reset_password=True).create({
                "name":label,"login":label.replace(" ","-").lower(),"company_id":cls.company.id,
                "company_ids":[Command.set(cls.company.ids)],"group_ids":[Command.set(groups.ids)]})
        cls.fin = staff("G10 Finance Receiver",["exim_quote_review.group_exim_finance","account.group_account_invoice"])
        cls.sales = staff("G10 Sales User",["sales_team.group_sale_salesman"])
        cls.company.exim_finance_user_id = cls.fin
        category = cls.E["product.category"].create({"name":"G10 Imported Lots","property_cost_method":"fifo",
            "property_account_expense_categ_id":account_data["default_account_expense"].id,
            "property_account_income_categ_id":account_data["default_account_revenue"].id})
        cls.item = cls.E["product.product"].create({"name":"G10 Fictional Imported Goods","type":"consu",
            "is_storable":True,"tracking":"lot","purchase_method":"receive","invoice_policy":"delivery",
            "categ_id":category.id,"taxes_id":[Command.clear()],"supplier_taxes_id":[Command.clear()]})
        cls.cost_service = cls.E["product.product"].create({"name":"G10 Synthetic Clearance","type":"service",
            "landed_cost_ok":True,"categ_id":category.id,"taxes_id":[Command.clear()],
            "supplier_taxes_id":[Command.clear()]})
        cls.vendor = cls.E["res.partner"].create({"name":"G10 Fictional Supplier"})
        cls.buyer = cls.E["res.partner"].create({"name":"G10 Fictional Indonesian Buyer"})
        cls.misc_journal = account_data["default_journal_misc"]
        cls.expense_account = account_data["default_account_expense"]

    def _transfer(self, p, qty, lot):
        m = p.move_ids
        m.move_line_ids.unlink()
        self.E["stock.move.line"].create({"move_id":m.id,"picking_id":p.id,"product_id":self.item.id,
            "uom_id":self.item.uom_id.id,"quantity":qty,"lot_id":lot.id,
            "location_id":m.location_id.id,"location_dest_id":m.location_dest_id.id,
            "company_id":self.company.id,"picked":True})
        m.picked = True
        p.with_context(skip_backorder=True).button_validate()
        self.assertEqual(p.state,"done")

    def _fixture(self, landed=True, sold=30):
        E = self.E
        lot = E["stock.lot"].create({"name":"G10-INDONESIA-LOT-001","product_id":self.item.id,
                                    "company_id":self.company.id})
        po = E["purchase.order"].create({"partner_id":self.vendor.id,"company_id":self.company.id,
            "order_line":[Command.create({"product_id":self.item.id,"product_qty":100,
                "price_unit":100000,"uom_id":self.item.uom_id.id,"tax_ids":[Command.clear()]})]})
        po.button_confirm()
        case = E["exim.import.case"].create({"purchase_id":po.id,"created_by":self.fin.id})
        receipt=po.picking_ids
        self._transfer(receipt,100,lot)
        po.action_create_invoice()
        bill = po.invoice_ids
        bill.invoice_date = self.today
        bill.action_post()
        if landed:
            charge_bill=E["account.move"].create({"move_type":"in_invoice","partner_id":self.vendor.id,
                 "company_id":self.company.id,"invoice_date":self.today,"invoice_line_ids":[Command.create({
                    "product_id":self.cost_service.id,"quantity":1,"price_unit":2_000_000,
                    "is_landed_costs_line":True,"account_id":self.expense_account.id,"tax_ids":[Command.clear()]})]})
            charge_bill.action_post()
            charge_bill.button_create_landed_costs()
            lc=charge_bill.landed_costs_ids
            lc.write({"picking_ids":[Command.set(receipt.ids)],"account_journal_id":self.misc_journal.id})
            lc.compute_landed_cost()
            lc.button_validate()
        inv=E["account.move"].browse()
        if sold:
            so=E["sale.order"].create({"partner_id":self.buyer.id,"company_id":self.company.id,
                "order_line":[Command.create({"product_id":self.item.id,"product_uom_qty":sold,
                    "price_unit":200000,"tax_ids":[Command.clear()]})]})
            so.action_confirm()
            self._transfer(so.picking_ids,sold,lot)
            inv=so._create_invoices()
            inv.invoice_date=self.today
            inv.action_post()
        return case,inv

    def test_idr_reports_only_units_sold_and_ignores_manual_estimates(self):
        case,_=self._fixture()
        self.E["exim.import.charge"].create({"case_id":case.id,"currency_id":self.company.currency_id.id,
            "stage":"actual","category":"freight","amount":2_000_000,"reference":"NOT-BOOKED",
            "cost_on":self.today,"recorded_by":self.fin.id})
        w=self.E["exim.workspace.ui"].with_user(self.fin).with_context(allowed_company_ids=self.company.ids)
        out,unknown=w._resale_case_rows(case)
        self.assertFalse(unknown)
        self.assertEqual(len(out),1)
        row=out[0]
        self.assertEqual(row["currency"],"IDR")
        self.assertEqual(row["status"],"Verified",row)
        self.assertEqual((row["received"],row["delivered"],row["on_hand"]),(100,30,70))
        self.assertEqual((row["base"],row["landed"],row["sales"],row["sold_cost"],row["margin"]),
                         (10_000_000,2_000_000,6_000_000,3_600_000,2_400_000))
        detail=w.get_screen("import_resale_case",case.id)
        self.assertEqual(detail["metrics"][-1][1],w._resale_money(self.company.currency_id,2_400_000))

    def test_missing_landed_source_and_roles(self):
        case,_=self._fixture(landed=False)
        w=self.E["exim.workspace.ui"].with_user(self.fin).with_context(allowed_company_ids=self.company.ids)
        rows,_=w._resale_case_rows(case)
        self.assertEqual(rows[0]["status"],"Pending Landed Cost",rows)
        self.assertIsNone(rows[0]["margin"])
        with self.assertRaises(AccessError):
            w.with_user(self.sales).with_context(allowed_company_ids=self.company.ids).get_screen("import_resale_margin")
        foreign_po=self.env["purchase.order"].sudo().create({"partner_id":self.vendor.id,
            "company_id":self.env.company.id})
        other=self.env["exim.import.case"].sudo().create({"purchase_id":foreign_po.id,"created_by":self.fin.id})
        with self.assertRaises(AccessError):
            w.get_screen("import_resale_case",other.id)

    def test_posted_customer_credit_note_flags_case(self):
        case,invoice=self._fixture()
        refund=invoice._reverse_moves([{"date":self.today}])
        if refund.state!="posted":
            refund.action_post()
        row=self.E["exim.workspace.ui"]._resale_case_rows(case)[0][0]
        self.assertEqual(row["status"],"Review Credit Notes")
        self.assertIsNone(row["margin"])
