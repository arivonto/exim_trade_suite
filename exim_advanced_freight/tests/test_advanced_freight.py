from datetime import timedelta

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.exim_advanced_freight.models.advanced import valid_container, valid_imo
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestAdvancedFreight(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        company=cls.env.company
        def staff(login, *groups):
            roles=[cls.env.ref(g).id for g in ("base.group_user",*groups)]
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name":login,"login":login,"company_id":company.id,
                "company_ids":[Command.set(company.ids)],"group_ids":[Command.set(roles)],
            })
        cls.exim_ops=staff("g14-ops","exim_export_operations.group_exim_operations")
        cls.exim_finance=staff("g14-fin","exim_quote_review.group_exim_finance","account.group_account_invoice")
        cls.exim_sales=staff("g14-sales","sales_team.group_sale_salesman")
        company.exim_finance_user_id=cls.exim_finance
        cls.warehouse=cls.env["stock.warehouse"].search([("company_id","=",company.id)],limit=1)
        if not cls.warehouse:
            cls.warehouse=cls.env["stock.warehouse"].create({"name":"G14 warehouse","code":"G14","company_id":company.id})
        cls.product=cls.env["product.product"].create({"name":"G14 fixture cargo","type":"consu","is_storable":True,
            "invoice_policy":"order","taxes_id":[Command.clear()],"supplier_taxes_id":[Command.clear()]})
        cls.env["stock.quant"]._update_available_quantity(cls.product,cls.warehouse.lot_stock_id,30)
        cls.order=cls.env["sale.order"].with_user(cls.exim_sales).create({
            "partner_id":cls.partner_a.id,"company_id":company.id,"warehouse_id":cls.warehouse.id,
            "exim_trade_term":"FOB Jakarta","exim_route":"Fictional G14 route","exim_goods_cost":300,
            "exim_origin_cost":100,"exim_costs_complete":True,
            "order_line":[Command.create({"product_id":cls.product.id,"product_uom_qty":1,
                                          "price_unit":2000,"tax_ids":[Command.clear()]})]})
        cls.order.action_exim_submit_review()
        cls.order.with_user(cls.exim_finance).action_exim_finance_approve()
        cls.order.action_confirm()
        cls.pick = cls.order.picking_ids.filtered(lambda r: r.picking_type_code == "outgoing")
        cls.today = fields.Date.today()
        cls.now = fields.Datetime.now()
        cls.carrier = cls.env["res.partner"].create({"name":"Fictional G14 carrier"})
        cls.location = cls.env["exim.freight.location"].with_user(cls.exim_ops)
        cls.a, cls.b, cls.c = cls.location.create([
            {"name":"Fictional Test Port " + suffix,"code":code,
             "country_id":cls.env.ref("base.id").id,"source_url":"https://unlocode.unece.org/publications/"}
            for suffix,code in (("A","IDTSA"),("B","IDTSB"),("C","IDTSC"))])
        cls.files = cls.env["exim.advanced.freight"].with_user(cls.exim_ops)

    def _freight(self, **overrides):
        vals = {"picking_id":self.pick.id,"mode":"fcl","carrier_id":self.carrier.id,
                "booking_reference":"QA-BK-G14","transport_document":"QA-BL-G14","rate_source":"QA carrier quotation",
                "rate_valid_until":self.today + timedelta(days=3),"rate_amount":1000}
        vals.update(overrides)
        return self.files.create(vals)

    def _leg(self, f, **overrides):
        vals = {"freight_id":f.id,"sequence":10,"from_id":self.a.id,"to_id":self.b.id,
                "planned_departure":self.now - timedelta(days=3),
                "planned_arrival":self.now - timedelta(days=2),"actual_departure":self.now - timedelta(days=3),
                "actual_arrival":self.now - timedelta(days=2)}
        vals.update(overrides)
        return self.env["exim.advanced.freight.leg"].with_user(self.exim_ops).create(vals)

    def _box(self, f, **overrides):
        vals = {"freight_id":f.id,"number":"CSQU3054383","size":"20","capacity_cbm":10,"payload_kg":500,
                "discharge_on":self.today-timedelta(days=10),"gate_out_on":self.today-timedelta(days=4),
                "empty_return_on":self.today,"demurrage_free_days":3,"detention_free_days":2,
                "demurrage_day_rate":100,"detention_day_rate":50}
        vals.update(overrides)
        return self.env["exim.advanced.freight.container"].with_user(self.exim_ops).create(vals)

    def _cargo(self, f, **overrides):
        vals = {"freight_id":f.id,"name":"Fictional test cargo","pieces":3,"length_cm":100,"width_cm":100,
                "height_cm":100,"gross_kg_piece":100}
        vals.update(overrides)
        return self.env["exim.advanced.freight.cargo"].with_user(self.exim_ops).create(vals)

    def _charge(self, f, **overrides):
        vals = {"freight_id":f.id,"kind":"handling","stage":"actual","reference":"QA-INV",
                "charge_on":self.today,"amount":1200}
        vals.update(overrides)
        return self.env["exim.advanced.freight.cost"].with_user(self.exim_ops).create(vals)

    def test_g14_container_checksum_duplicate_capacity_and_free_time(self):
        self.assertTrue(valid_container("csqu 3054383"))
        self.assertFalse(valid_container("CSQU3054384"))
        self.assertTrue(valid_imo("IMO 9074729"))
        self.assertFalse(valid_imo("IMO 9074720"))
        f = self._freight()
        c = self._box(f)
        self._cargo(f, container_id=c.id)
        self.assertEqual(c.used_cbm, 3)
        self.assertEqual(c.used_kg, 300)
        self.assertEqual(c.demurrage, 300)
        self.assertEqual(c.detention, 100)
        self.assertEqual(f.dd_exposure, 400)
        self.assertEqual(f.nominal_teu, 1)
        for overrides in ({"number":"CSQU3054384"},{"number":"csqu 3054383"},
                          {"gate_out_on":self.today-timedelta(days=12)}):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self._box(f, **overrides)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._cargo(f, container_id=c.id, pieces=3)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            c.payload_kg=200

    def test_g14_air_chargeable_units_and_rate_basis(self):
        f = self._freight(mode="air",rate_basis="kg",rate_amount=6)
        row = self._cargo(f, pieces=2, gross_kg_piece=100)
        self.assertEqual(f.cbm, 2)
        self.assertEqual(f.gross_kg, 200)
        self.assertAlmostEqual(f.chargeable_kg, 333.333333, places=5)
        self.assertEqual(f.estimated_cost, 2000)
        row.gross_kg_piece = 200
        self.assertEqual(f.chargeable_kg, 400)
        self.assertEqual(f.estimated_cost, 2400)

    def test_g14_routing_order_and_timestamps(self):
        f = self._freight(mode="road")
        first = self._leg(f)
        self._leg(f, sequence=20, from_id=self.b.id,to_id=self.c.id,
                  planned_departure=first.planned_arrival+timedelta(hours=2),
                  planned_arrival=first.planned_arrival+timedelta(hours=8),
                  actual_departure=first.actual_arrival+timedelta(hours=2),
                  actual_arrival=first.actual_arrival+timedelta(hours=8))
        self.assertEqual(f.late_legs, 0)
        first.actual_arrival = first.planned_arrival + timedelta(minutes=15)
        self.assertEqual(f.late_legs, 1)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            first.planned_arrival = first.planned_departure - timedelta(hours=1)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            f.leg_ids.filtered(lambda r:r.sequence==20).from_id=self.a
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            first.actual_arrival = self.now+timedelta(days=1)

    def test_g14_finance_review_cost_variance_readonly_snapshot(self):
        f = self._freight()
        self._leg(f)
        c = self._box(f)
        self._cargo(f,container_id=c.id)
        self._charge(f, stage="estimate", kind="surcharge", reference="QA-SUR", amount=100)
        self.assertEqual(f.currency_id,self.order.currency_id)
        self.assertEqual(f.estimated_cost,1100)
        self.assertFalse(f.actual_recorded)
        f.action_book(); f.action_depart(); f.action_arrive()
        with self.assertRaises(UserError):
            f.action_deliver()
        self.pick.with_user(self.exim_ops).with_context(skip_backorder=True).button_validate()
        self.assertEqual(self.pick.state,"done")
        f.action_deliver()
        with self.assertRaises(UserError):
            f.action_submit_review()
        self._charge(f)
        self.assertEqual(f.variance,100)
        f.action_submit_review()
        with self.assertRaises(AccessError):
            f._review(True,"This user cannot approve")
        with self.assertRaises(AccessError):
            f.write({"state":"closed"})
        f.with_user(self.exim_finance)._review(False,"Please check the signed carrier proof.")
        self.assertEqual(f.state,"delivered")
        self.assertEqual(f.reviewed_by,self.exim_finance)
        f.action_submit_review()
        f.with_user(self.exim_finance)._review(True,"Reviewed the actual freight amount.")
        self.assertEqual(f.state,"closed")
        self.assertEqual(f.approved_actual,1200)
        self.assertEqual(f.approved_estimate,1100)
        with self.assertRaises(AccessError):
            self._charge(f, reference="SHOULD-BLOCK")
        self.assertEqual(self.pick.with_user(self.exim_ops).exim_milestone,"planned")

    def test_g14_company_roles_and_linked_workspace(self):
        f = self._freight(mode="air")
        w = self.env["exim.workspace.ui"]
        ops = w.with_user(self.exim_ops)
        data = ops.get_screen("advanced_freight",term=f.name)
        self.assertTrue(any(r["id"]==f.id for r in data["queue"]))
        self.assertEqual(ops.get_screen("advanced_freight_case",f.id)["ref"],f.name)
        self.assertTrue(any(a["key"]=="af_from_picking"
                            for a in ops.get_screen("freight_case",self.pick.id)["actions"]))
        for u in (self.exim_sales,):
            with self.assertRaises(AccessError):
                w.with_user(u).get_screen("advanced_freight_case",f.id)
            with self.assertRaises(AccessError):
                f.with_user(u).read(["actual_cost"])
        other_company = self.env["res.company"].create({"name":"Fictional G14 other company"})
        outsider = self.env["res.users"].create({"name":"G14 outside operator","login":"g14_outside",
            "company_id":other_company.id,"company_ids":[Command.set(other_company.ids)],
            "group_ids":[Command.set((self.env.ref("base.group_user") |
                                    self.env.ref("exim_export_operations.group_exim_operations")).ids)]})
        with self.assertRaises(AccessError):
            w.with_user(outsider).get_screen("advanced_freight_case",f.id)
        with self.assertRaises(AccessError):
            f.with_user(outsider).write({"transport_document":"not allowed"})

    def test_g14_location_sources_and_historical_integrity(self):
        self.assertEqual(self.a.country_id.code,"ID")
        for code, source in (("SGTSA","https://unlocode.unece.org/publications/"),("IDTSD","https://example.invalid")):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self.location.create({"name":"Invalid fixture","code":code,"country_id":self.a.country_id.id,"source_url":source})
        with self.assertRaises(UserError):
            self.a.write({"code":"IDTSZ"})

    def test_g14_import_receipt_requires_linked_import_case(self):
        company=self.env.company
        purchase=self.env["purchase.order"].sudo().create({
            "partner_id":self.partner_a.id,"company_id":company.id,"picking_type_id":self.warehouse.in_type_id.id,
            "order_line":[Command.create({"product_id":self.product.id,"product_qty":2,
                                          "price_unit":50,"tax_ids":[Command.clear()]})],
        })
        purchase.button_confirm()
        incoming=purchase.picking_ids.filtered(lambda p:p.picking_type_code=="incoming")
        self.assertEqual(len(incoming),1)
        with self.assertRaises(ValidationError):
            self._freight(mode="road", picking_id=incoming.id)
        self.env["exim.import.case"].sudo().create({"purchase_id":purchase.id,"created_by":self.env.uid})
        f=self._freight(mode="road",picking_id=incoming.id)
        self.assertEqual(f.picking_id.id,incoming.id)
        self.assertEqual(f.currency_id,purchase.currency_id)
        vals=self.env["exim.workspace.ui"].with_user(self.exim_ops).get_screen("advanced_freight_case",f.id)
        self.assertIn(["Commercial order",purchase.name],vals["main"][0]["pairs"])
