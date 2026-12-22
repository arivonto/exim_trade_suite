from datetime import timedelta

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestAdvancedBuyerTracking(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        c = cls.env.company
        def staff(login, group_refs):
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name":login,"login":login,"company_id":c.id,"company_ids":[Command.set(c.ids)],
                "group_ids":[Command.set([cls.env.ref(x).id for x in ["base.group_user",*group_refs]])]})
        cls.ops=staff("g14-portal-ops",["exim_export_operations.group_exim_operations"])
        cls.fin=staff("g14-portal-finance",["exim_quote_review.group_exim_finance","account.group_account_invoice"])
        cls.sales=staff("g14-portal-sales",["sales_team.group_sale_salesman"])
        c.exim_finance_user_id=cls.fin
        prod=cls.env["product.product"].create({"name":"QA portal cargo","type":"consu","is_storable":True,
            "invoice_policy":"order","taxes_id":[Command.clear()],"supplier_taxes_id":[Command.clear()]})
        wh=cls.env["stock.warehouse"].search([("company_id","=",c.id)],limit=1)
        cls.env["stock.quant"]._update_available_quantity(prod,wh.lot_stock_id,10)
        cls.order=cls.env["sale.order"].with_user(cls.sales).create({"partner_id":cls.partner_a.id,"company_id":c.id,
            "warehouse_id":wh.id,"exim_trade_term":"FOB Jakarta","exim_route":"QA portal shipment",
            "exim_goods_cost":100,"exim_origin_cost":20,"exim_costs_complete":True,
            "order_line":[Command.create({"product_id":prod.id,"product_uom_qty":1,"price_unit":1000,"tax_ids":[Command.clear()]})]})
        cls.order.action_exim_submit_review();cls.order.with_user(cls.fin).action_exim_finance_approve();cls.order.action_confirm()
        cls.pick=cls.order.picking_ids.filtered(lambda p:p.picking_type_code=="outgoing").with_user(cls.ops)
        cls.pick.exim_transport_reference="QA-PORTAL-ONLY"
        cls.pick.action_exim_book_shipment()
        country=cls.env["res.country"].search([("code","=","ID")],limit=1)
        locs=cls.env["exim.freight.location"].with_user(cls.ops).create([
            {"name":"Fictional QA origin","code":"IDQAA","country_id":country.id,"source_url":"https://unlocode.unece.org/publications/"},
            {"name":"Fictional QA destination","code":"IDQAB","country_id":country.id,"source_url":"https://unlocode.unece.org/publications/"}])
        cls.carrier=cls.env["res.partner"].create({"name":"QA carrier secret"})
        cls.file=cls.env["exim.advanced.freight"].with_user(cls.ops).create({
            "picking_id":cls.pick.id,"carrier_id":cls.carrier.id,"booking_reference":"QA-PORTAL-BOOK",
            "mode":"road","rate_amount":200,"rate_source":"QA fictional flat quote","rate_valid_until":fields.Date.today()+timedelta(days=5)})
        now=fields.Datetime.now()
        cls.leg=cls.env["exim.advanced.freight.leg"].with_user(cls.ops).create({
            "freight_id":cls.file.id,"sequence":10,"from_id":locs[0].id,"to_id":locs[1].id,
            "planned_departure":now-timedelta(days=2),"planned_arrival":now-timedelta(days=1)})
        cls.env["exim.advanced.freight.cargo"].with_user(cls.ops).create({
            "freight_id":cls.file.id,"name":"QA Cargo","pieces":1,"length_cm":100,"width_cm":50,"height_cm":50,"gross_kg_piece":10})
        def buyer(login):
            p=cls.env["res.partner"].create({"name":login,"parent_id":cls.order.partner_id.commercial_partner_id.id})
            return cls.env["res.users"].with_context(no_reset_password=True).create({"name":login,"login":login,
                "partner_id":p.id,"company_id":c.id,"company_ids":[Command.set(c.ids)],
                "group_ids":[Command.set(cls.env.ref("exim_buyer_portal.group_buyer_portal").ids)]})
        cls.buyer=buyer("g14-portal-buyer"); cls.other=buyer("g14-portal-other")
        cls.share=cls.env["exim.buyer.case.share"].create({"order_id":cls.order.id,"buyer_id":cls.buyer.id})

    def test_only_explicit_buyer_gets_closed_safe_projection(self):
        share_model=self.env["exim.buyer.case.share"]
        projection=lambda:share_model.with_user(self.buyer)._visible_to(self.buyer,self.share.id)._buyer_projection()
        self.assertNotIn("advanced_tracking",projection())
        self.file.action_book()
        now=fields.Datetime.now()
        self.leg.actual_departure=now-timedelta(days=2)
        self.file.action_depart()
        self.leg.actual_arrival=now-timedelta(days=1)
        self.file.action_arrive()
        self.pick.with_context(skip_backorder=True).button_validate()
        self.pick.action_exim_dispatch_shipment();self.pick.action_exim_deliver_shipment()
        self.file.transport_document="QA-HIDDEN-TRANSPORT"
        self.file.action_deliver()
        self.env["exim.advanced.freight.cost"].with_user(self.ops).create({
            "freight_id":self.file.id,"kind":"base","stage":"actual","reference":"QA-HIDDEN-BILL","amount":210})
        self.file.action_submit_review()
        self.assertNotIn("advanced_tracking",projection())
        self.file.with_user(self.fin)._review(True,"QA verified freight")
        rows=projection()["advanced_tracking"]
        self.assertEqual(len(rows),1)
        self.assertEqual(set(rows[0]),{"mode","status","departed","arrived"})
        self.assertEqual(rows[0]["mode"],"Road")
        self.assertNotIn("QA-HIDDEN",str(rows))
        self.assertNotIn("QA carrier secret",str(rows))
        self.assertFalse(share_model.with_user(self.other)._visible_to(self.other,self.share.id))
        with self.assertRaises(AccessError):
            self.file.with_user(self.buyer).read(["actual_cost"])
        self.share.action_revoke()
        self.assertFalse(share_model.with_user(self.buyer)._visible_to(self.buyer,self.share.id))
