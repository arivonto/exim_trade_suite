from odoo import Command, fields
from odoo.addons.exim_export_operations.tests.test_shipment_and_payment import TestEximShipmentAndPayment
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install","-at_install")
class TestFreightDesk(TestEximShipmentAndPayment):
    def _wiz(self,mode,pick=None,**vals):
        picking=pick or self.order.picking_ids
        return self.env["exim.freight.wizard"].with_user(self.exim_ops).create({
            "picking_id":picking.id,"mode":mode,**vals})

    def _offer(self,ref,currency,values=None):
        pick=self.order.picking_ids
        carrier=self.env["res.partner"].create({"name":"G03 Fictional " + ref,"company_id":pick.company_id.id})
        vals={"reference":ref,"scope":"base","source_currency_id":currency.id,"amount":1000,
              "valid_until":fields.Date.context_today(pick),"forwarder_id":carrier.id}
        vals.update(values or {})
        self._wiz("offer",**vals).action_apply()
        return self.env["exim.freight.offer"].with_user(self.exim_ops).search([("picking_id","=",pick.id),("reference","=",ref)],limit=1)

    def test_comparison_and_booking_snapshot_with_append_only_actuals(self):
        pick=self.order.picking_ids
        cur=self.order.currency_id
        other=self.env.ref("base.EUR") if cur!=self.env.ref("base.EUR") else self.env.ref("base.USD")
        today=fields.Date.context_today(pick)
        local=self._offer("G03-DIRECT",cur,{"amount":1150})
        foreign=self._offer("G03-FX",other,{"fx_rate":1.2,"fx_date":today})
        self._offer("G03-OTHER-SCOPE",cur,{"amount":700,"scope":"origin"})
        self.assertEqual(local._comparison(today,cur),(1150,"Ready"))
        self.assertEqual(foreign._comparison(today,cur),(1200,"Ready"))
        screen=self.env["exim.workspace.ui"].with_user(self.exim_ops).get_screen("freight_case",pick.id)
        self.assertIn(["Main freight only","2 comparable offer(s)"],screen["main"][1]["pairs"])
        self.assertIn(["Main freight + origin handling","1 comparable offer(s)"],screen["main"][1]["pairs"])
        self._wiz("booking",reference="G03-MANUAL",offer_id=local.id).action_apply()
        booking=self.env["exim.freight.booking"].with_user(self.exim_ops).search([("picking_id","=",pick.id)])
        self.assertEqual(booking.agreed_total,1150)
        self.assertEqual(pick.with_user(self.exim_ops).exim_milestone,"planned")
        self._wiz("actual",reference="G03-INV",amount=1200,memo="Carrier charge",charge_on=today).action_apply()
        self.assertEqual(local.amount,1150)
        screen=self.env["exim.workspace.ui"].with_user(self.exim_ops).get_screen("freight_case",pick.id)
        self.assertIn(["Variance vs. booked",f"{cur.name} 50.00"],screen["main"][2]["pairs"])
        self.assertFalse(pick.with_user(self.exim_ops).exim_actual_seller_cost)
        with self.assertRaises(AccessError):
            local.with_user(self.exim_ops).write({"amount":1})

    def test_expiry_missing_fx_and_company_denial(self):
        pick=self.order.picking_ids
        cur=self.order.currency_id
        other=self.env.ref("base.EUR") if cur!=self.env.ref("base.EUR") else self.env.ref("base.USD")
        today=fields.Date.context_today(pick)
        missing=self._offer("G03-MISSING",other)
        old=self._offer("G03-EXPIRED",cur,{"valid_until":fields.Date.subtract(today,days=1)})
        self.assertEqual(missing._comparison(today,cur),(False,"Dated FX required"))
        self.assertEqual(old._comparison(today,cur),(False,"Expired"))
        for offer in (missing,old):
            with self.assertRaises(UserError):
                self._wiz("booking",reference="G03-BLOCKED",offer_id=offer.id).action_apply()
        foreign_company=self.env["res.company"].create({"name":"G03 other company"})
        outsider=self.env["res.users"].create({"name":"Other freight operator","login":"g03-other-ops",
            "company_id":foreign_company.id,"company_ids":[Command.set(foreign_company.ids)],
            "group_ids":[Command.set((self.env.ref("base.group_user") |
                self.env.ref("exim_export_operations.group_exim_operations")).ids)]})
        for user in (self.exim_sales,outsider):
            with self.assertRaises(AccessError):
                self.env["exim.workspace.ui"].with_user(user).get_screen("freight_case",pick.id)
            with self.assertRaises(AccessError):
                missing.with_user(user).read(["amount"])
