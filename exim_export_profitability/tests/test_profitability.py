from datetime import date
from decimal import Decimal as D

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from ..models.calculator import calculate, example, EstimateError, TERMS


@tagged("post_install","-at_install")
class TestExportProfitability(TransactionCase):
    def test_decimal_and_nine_terms(self):
        today=date(2026,12,22); f=example(today);_,r=calculate(f,today)
        self.assertEqual(r["revenue"],D("72000000"))
        self.assertEqual(r["seller_cost"],D("49760000"))
        self.assertEqual(r["profit"],D("22240000"))
        self.assertEqual(r["freight_insurance"],D("5400000"))
        self.assertEqual(r["supplier_base"],D("42500000"))
        for term in TERMS:
            q=f|{"incoterm":term};_,a=calculate(q,today)
            self.assertEqual(a["profit"],a["revenue"]-a["seller_cost"])
            _,b=calculate(q|{"supplier_dp":"10","buyer_dp":"90","cash_buffer":"0"},today)
            self.assertEqual(a["profit"],b["profit"])
            if term=="EXW":
                self.assertEqual(a["seller_origin"],D(f["cogs"])+D(f["packaging"]))
                self.assertEqual(a["freight_insurance"],D(0))
        q=f|{"export_duty":"5","export_duty_base":"48000000","target_margin":"20"};_,r=calculate(q,today)
        q["price"]=format(r["target_price"].quantize(D(".0000000001")),"f")
        _,r=calculate(q,today);self.assertLess(abs(r["margin"]-D(20)),D(".00001"))
        q=f|{"verified_freight":"8000000","freight_reference":"Fictional carrier quote"}
        self.assertEqual(calculate(q,today)[1]["freight_calculated"],D("8000000"))
        for bad in [f|{"mode":"Air freight"},f|{"fx":"0"},f|{"quantity":"0"},f|{"bank_fee":"101"},f|{"verified_freight":"1"},f|{"fx_date":"2026-12-23"}]:
            with self.assertRaises(EstimateError):calculate(bad,today)

    def test_independent_cost_allocation_and_break_even(self):
        today=date(2026,12,22);f=example(today)
        def result(**kw):return calculate(f|kw,today)[1]
        self.assertEqual(result(incoterm="EXW")["seller_origin"],D("39000000"))
        self.assertEqual(result(incoterm="FCA")["seller_origin"],D("41900000"))
        for term in ("FCA","CPT","CIP"):
            self.assertEqual(next(r for r in result(incoterm=term)["rows"] if r["code"]=="clearance")["party"],"seller")
        r=result(incoterm="DDP",destination_duty="10",destination_duty_base="60000000",destination_gst="11",destination_gst_base="66000000")
        self.assertEqual(next(x for x in r["rows"] if x["code"]=="destination_duty")["amount"],D("6000000"))
        self.assertEqual(next(x for x in r["rows"] if x["code"]=="destination_gst")["amount"],D("7260000"))
        with self.assertRaises(EstimateError):result(incoterm="DDP",destination_duty="10")
        self.assertEqual(next(r for r in result(incoterm="EXW",export_duty="5",export_duty_base="50000000")["rows"] if r["code"]=="export_duty")["party"],"buyer")
        r=result(provider_fixed="1000000")
        self.assertEqual(r["break_even"],106)
        self.assertEqual(result(fixed_costs="0")["break_even"],0)
        self.assertIsNone(result(price="0.01")["break_even"])

    def test_quote_link_and_role_enforcement(self):
        c=self.env.company
        usd=self.env.ref("base.USD");usd.active=True
        internal=self.env.ref("base.group_user")
        def make_user(login,groups):
            return self.env["res.users"].with_context(no_reset_password=True).create({"login":login,"name":login,"company_id":c.id,"company_ids":[Command.set(c.ids)],"group_ids":[Command.set((internal|groups).ids)]})
        sales=make_user("g16.synthetic.sales",self.env.ref("sales_team.group_sale_salesman"))
        finance=make_user("g16.synthetic.finance",self.env.ref("exim_quote_review.group_exim_finance"))
        other=make_user("g16.synthetic.other",internal)
        c.exim_finance_user_id=finance
        partner=self.env["res.partner"].create({"name":"Fictional G16 buyer"})
        product=self.env["product.product"].create({"name":"Fictional G16 commodity"})
        pricelist=self.env["product.pricelist"].create({"name":"Fictional G16 USD","currency_id":usd.id,"company_id":c.id})
        order=self.env["sale.order"].with_user(sales).create({"partner_id":partner.id,"user_id":sales.id,"company_id":c.id,"pricelist_id":pricelist.id,
            "exim_trade_term":"CIF fictional","exim_route":"Fictional port pair",
            "order_line":[Command.create({"product_id":product.id,"product_uom_qty":1000,"price_unit":4.5,"tax_ids":[Command.clear()]})]})
        ws=self.env["exim.workspace.ui"].with_user(sales)
        f=example(ws._profit_today())|{"unit":"pcs"}
        b=ws._profit_quote_basis(order)
        ws.profitability_preview(f)
        with self.assertRaises(UserError):ws.profitability_apply(order.id,b["revision"],f|{"unit":"ton"})
        with self.assertRaises(AccessError):self.env["exim.workspace.ui"].with_user(other).profitability_preview(f)
        with self.assertRaises(AccessError):self.env["exim.workspace.ui"].with_user(finance).profitability_apply(order.id,b["revision"],f)
        result=ws.profitability_apply(order.id,b["revision"],f)
        self.assertEqual(result["id"],order.id)
        self.assertFalse(order.exim_costs_complete)
        sheet=order.sudo().exim_cost_sheet
        self.assertEqual(sheet["profitability"]["inputs"]["incoterm"],"CIF")
        self.assertEqual(order._exim_calculate_sheet(sheet)["seller_cost"],D("3110.00"))
        with self.assertRaises(UserError):ws.profitability_apply(order.id,b["revision"],f)
        with self.assertRaises(UserError):ws.profitability_apply(order.id,ws._profit_quote_basis(order)["revision"],f)
