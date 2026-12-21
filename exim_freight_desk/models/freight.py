import math
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld

LIST, CASE = "freight_desk", "freight_case"
SCOPES = (("base", "Main freight only"), ("origin", "Main freight + origin handling"),
          ("both", "Main freight + origin and destination handling"))
MODES = (("offer","Record Freight Offer"),("booking","Record Manual Booking"),("actual","Record Actual Charge"))


def clean(value, label, limit=120):
    value=(value or "").strip()
    if not value or len(value)>limit:
        raise UserError(_("%s is required and must be at most %s characters.",label,limit))
    return value


def amount_ok(value, cap=1000000000):
    if not math.isfinite(value) or not 0<value<=cap:
        raise UserError(_("Enter a positive amount within the supported range."))
    return value


class FreightOffer(models.Model):
    _name="exim.freight.offer"
    _description="Immutable manual forwarder quote for an Exim shipment"
    _order="id desc"

    picking_id=fields.Many2one("stock.picking",required=True,index=True,ondelete="restrict")
    company_id=fields.Many2one(related="picking_id.company_id",store=True,index=True)
    forwarder_id=fields.Many2one("res.partner",required=True,ondelete="restrict")
    reference=fields.Char(required=True)
    scope=fields.Selection(SCOPES,required=True)
    source_currency_id=fields.Many2one("res.currency",required=True)
    currency_id=fields.Many2one("res.currency",required=True)
    amount=fields.Monetary(currency_field="source_currency_id",required=True)
    fx_rate=fields.Float(digits=(16,8))
    fx_date=fields.Date()
    valid_until=fields.Date(required=True)
    recorded_by=fields.Many2one("res.users",required=True)
    _ref_once=models.Constraint("unique(picking_id,forwarder_id,reference)","This forwarder offer is already on this shipment.")

    def _comparison(self,today,target_currency):
        self.ensure_one()
        if not self.valid_until or self.valid_until<today:
            return False,"Expired"
        if not target_currency or self.currency_id!=target_currency:
            return False,"Comparison currency changed"
        if self.source_currency_id!=target_currency:
            if not self.fx_rate or not self.fx_date or self.fx_date>today:
                return False,"Dated FX required"
            total=self.currency_id.round(self.amount*self.fx_rate)
        else:
            total=self.currency_id.round(self.amount)
        if not 0<total<=1000000000:
            return False,"Amount outside comparison range"
        return total,"Ready"


class FreightBooking(models.Model):
    _name="exim.freight.booking"
    _description="Exim manual freight booking snapshot"
    _order="id desc"

    picking_id=fields.Many2one("stock.picking",required=True,index=True,ondelete="restrict")
    company_id=fields.Many2one(related="picking_id.company_id",store=True,index=True)
    offer_id=fields.Many2one("exim.freight.offer",required=True,ondelete="restrict")
    currency_id=fields.Many2one("res.currency",required=True)
    agreed_total=fields.Monetary(required=True)
    booking_reference=fields.Char(required=True)
    departure_on=fields.Date()
    arrival_on=fields.Date()
    booked_by=fields.Many2one("res.users",required=True)
    charge_ids=fields.One2many("exim.freight.charge","booking_id")
    _single_booking=models.Constraint("unique(picking_id)","A manual freight booking is already recorded.")


class FreightCharge(models.Model):
    _name="exim.freight.charge"
    _description="Append-only Exim actual freight charge"
    _order="charge_on desc,id desc"

    booking_id=fields.Many2one("exim.freight.booking",required=True,index=True,ondelete="restrict")
    company_id=fields.Many2one(related="booking_id.company_id",store=True,index=True)
    currency_id=fields.Many2one(related="booking_id.currency_id",store=True)
    amount=fields.Monetary(required=True)
    charge_on=fields.Date(required=True)
    reference=fields.Char(required=True)
    memo=fields.Char(required=True)
    recorded_by=fields.Many2one("res.users",required=True)
    _ref_once=models.Constraint("unique(booking_id,reference)","This charge reference has already been recorded.")


class FreightWorkspace(models.AbstractModel):
    _inherit="exim.workspace.ui"

    @api.model
    def get_screen(self,page="desk",ident=None,term="",payer=""):
        roles=self._roles()
        if page not in (LIST,CASE):
            result=super().get_screen(page,ident,term,payer)
            if roles["ops"]:
                result["nav"].append({"key":LIST,"label":"Freight Desk"})
                if page in ("shipment","actuals"):
                    result["actions"].append(btn("Freight Desk","screen:freight_case",True))
            return result
        if not roles["ops"]:
            raise AccessError(_("Freight Desk is for Operations."))
        result=super().get_screen("shipping")
        result["nav"].append({"key":LIST,"label":"Freight Desk"})
        result.update(page=page,ident=ident,active=LIST,owner_scoped=True,actions=[],metrics=[])
        booking_model=self.env["exim.freight.booking"]
        offer_model=self.env["exim.freight.offer"]
        if page==LIST:
            picks=self._list("shipping",str(term or "")[:80])
            booked=set(booking_model.search([("picking_id","in",picks.ids)]).picking_id.ids)
            result.update(title="Freight Desk",subtitle="Compare manual offers and track bookings by outbound shipment.",
                queue=[{"target":CASE,"id":p.id,"ref":p.name,"partner":p.partner_id.display_name,
                        "status":"Booking Recorded" if p.id in booked else "Not Booked",
                        "owner":"Operations","next":"Open Freight Workspace",
                        "date":str(p.write_date.date()) if p.write_date else ""} for p in picks])
            return result
        p=self._pick("shipment",ident,roles)
        booking=booking_model.search([("picking_id","=",p.id),("company_id","=",self.env.company.id)],limit=1)
        offers=offer_model.search([("picking_id","=",p.id),("company_id","=",self.env.company.id)],limit=60)
        currency=p.exim_currency_id
        today=fields.Date.context_today(self)
        rows=[]
        select=[]
        groups={}
        for offer in offers:
            normalized,status=offer._comparison(today,currency)
            raw=self._amount(offer.source_currency_id.name,offer.amount)
            fx=(f"{offer.fx_rate:g} on {offer.fx_date}" if offer.fx_rate and offer.fx_date else
                "Same currency" if offer.source_currency_id==currency else "Missing")
            rows.append([offer.forwarder_id.name,offer.reference,dict(SCOPES)[offer.scope],raw,fx,
                         str(offer.valid_until),self._amount(currency.name,normalized) if normalized else "—",status])
            if normalized:
                groups[offer.scope]=groups.get(offer.scope,0)+1
                if not booking:
                    select.append(btn(f"Book {offer.reference}","fr_book:"+str(offer.id),True))
        summary=[fld("Shipment",p.name),fld("Sales Order",p.exim_order_reference),fld("Comparison currency",currency.name)]
        result.update(title="Freight Workspace",ref=p.name,subtitle="Offers are per shipment. Compare amounts only within the same charge scope.",
            queue_view=False,queue=[],detail=True,
            actions=[btn("All Freight Shipments","screen:freight_desk",True),btn("Open Shipment","screen:shipment",True)],
            main=[block("Forwarder Offers",heads=["Forwarder","Reference","Charge Scope","Offered","Dated FX","Valid Through","Comparable Total","Status"],
                   rows=rows,text="Only non-expired offers with a usable exchange rate can be booked. Different charge scopes are not ranked together.",
                   actions=([btn("Add Freight Offer","fr_offer")]+select) if not booking else [btn("Add Freight Offer","fr_offer")]),
                  block("Scope Coverage",pairs=[fld(dict(SCOPES)[k],f"{n} comparable offer(s)") for k,n in groups.items()])],
            side=[block("Manual Booking",pairs=summary,pill="Not Booked",
                        text="Recording a booking does not contact the forwarder or change Inventory milestones.")])
        if booking:
            cur=booking.currency_id.name
            charges=booking.charge_ids
            total=sum(charges.mapped("amount"))
            result["side"]=[block("Manual Booking",pill="Booking Recorded",pairs=summary+[
                fld("Selected forwarder",booking.offer_id.forwarder_id.name),fld("Selected offer",booking.offer_id.reference),
                fld("Booking reference",booking.booking_reference),fld("Estimated departure",booking.departure_on),
                fld("Estimated arrival",booking.arrival_on),fld("Agreed freight",self._amount(cur,booking.agreed_total))],
                text="Manual freight booking only; use Shipment to update inventory or delivery status.")]
            result["main"].append(block("Actual Freight Charges",heads=["Date","Evidence Ref","Description","Amount"],
                rows=[[str(line.charge_on),line.reference,line.memo,self._amount(cur,line.amount)] for line in charges],
                pairs=[fld("Recorded actual",self._amount(cur,total) if charges else "Pending"),
                       fld("Variance vs. booked",self._amount(cur,total-booking.agreed_total) if charges else "Pending")],
                text="Freight tracking only. These charges do not post a vendor bill or overwrite the seller actual-cost record.",
                actions=[btn("Record Actual Charge","fr_actual")]))
        return result

    @api.model
    def run_step(self,page,ident,key,data=None):
        if page!=CASE:
            return super().run_step(page,ident,key,data)
        p=self._pick("shipment",ident,self._roles())
        p._check_exim_operator()
        if key=="fr_offer":
            mode="offer"
            extra={"source_currency_id":p.exim_currency_id.id}
        elif key=="fr_actual":
            mode="actual"
            extra={"charge_on":fields.Date.context_today(self)}
        elif type(key) is str and re.fullmatch(r"fr_book:[1-9][0-9]{0,10}",key):
            mode="booking"
            extra={"offer_id":int(key.split(":")[1])}
        else:
            raise AccessError(_("This Freight Desk action is not available."))
        wizard=self.env["exim.freight.wizard"].create({"picking_id":p.id,"mode":mode,**extra})
        return self._overlay({"type":"ir.actions.act_window","name":dict(MODES)[mode],
            "res_model":wizard._name,"res_id":wizard.id,
            "views":[[self.env.ref("exim_freight_desk.freight_wizard_form").id,"form"]]})


class FreightWizard(models.TransientModel):
    _name="exim.freight.wizard"
    _description="Capture Exim freight quote, booking or actual charge"

    picking_id=fields.Many2one("stock.picking",required=True,readonly=True,ondelete="cascade")
    mode=fields.Selection(MODES,required=True,readonly=True)
    company_id=fields.Many2one(related="picking_id.company_id")
    target_currency_id=fields.Many2one(related="picking_id.exim_currency_id")
    offer_id=fields.Many2one("exim.freight.offer",readonly=True)
    forwarder_id=fields.Many2one("res.partner")
    reference=fields.Char()
    scope=fields.Selection(SCOPES)
    source_currency_id=fields.Many2one("res.currency")
    amount=fields.Float(digits=(16,4))
    fx_rate=fields.Float(digits=(16,8))
    fx_date=fields.Date()
    valid_until=fields.Date()
    departure_on=fields.Date()
    arrival_on=fields.Date()
    charge_on=fields.Date()
    memo=fields.Char()

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        env=self.env
        work=env["exim.workspace.ui"]
        picking=work._pick("shipment",self.picking_id.id,work._roles())
        picking._check_exim_operator()
        picking.lock_for_update()
        picking.invalidate_recordset()
        picking=work._pick("shipment",picking.id,work._roles())
        picking._check_exim_operator()
        currency=picking.exim_currency_id
        if not currency:
            raise UserError(_("Set the export order currency before using Freight Desk."))
        domain=[("picking_id","=",picking.id),("company_id","=",env.company.id)]
        booking=env["exim.freight.booking"].search(domain,limit=1)
        today=fields.Date.context_today(self)
        ref=clean(self.reference,_("Reference"))
        if self.mode=="offer":
            partner=self.forwarder_id.exists()
            if not partner:
                raise UserError(_("Choose a forwarder contact."))
            partner.check_access("read")
            if not partner.active or (partner.company_id and partner.company_id!=env.company):
                raise AccessError(_("Choose a forwarder available to this company."))
            if not self.scope or not self.valid_until or not self.source_currency_id:
                raise UserError(_("Enter the charge scope, source currency and offer expiry date."))
            self.source_currency_id.check_access("read")
            value=amount_ok(self.amount)
            if self.fx_rate: amount_ok(self.fx_rate,100000)
            if bool(self.fx_rate) != bool(self.fx_date):
                raise UserError(_("Enter both FX rate and FX date, or leave both blank."))
            if self.fx_date and self.fx_date>today:
                raise UserError(_("The FX reference date cannot be in the future."))
            env["exim.freight.offer"].sudo().create({"picking_id":picking.id,"forwarder_id":partner.id,
                "reference":ref,"scope":self.scope,"source_currency_id":self.source_currency_id.id,
                "currency_id":currency.id,"amount":value,"fx_rate":self.fx_rate,"fx_date":self.fx_date,
                "valid_until":self.valid_until,"recorded_by":env.uid})
        elif self.mode=="booking":
            if booking:
                raise UserError(_("A freight booking already exists for this shipment."))
            offer=env["exim.freight.offer"].search(domain+[("id","=",self.offer_id.id)],limit=1)
            if not offer:
                raise AccessError(_("Choose an offer from the current shipment."))
            total,status=offer._comparison(today,currency)
            if not total:
                raise UserError(_("This offer cannot be booked: %s",status))
            if self.arrival_on and self.departure_on and self.arrival_on<self.departure_on:
                raise UserError(_("Arrival cannot be earlier than departure."))
            env["exim.freight.booking"].sudo().create({"picking_id":picking.id,"offer_id":offer.id,
                "currency_id":currency.id,"agreed_total":total,"booking_reference":ref,
                "departure_on":self.departure_on,"arrival_on":self.arrival_on,"booked_by":env.uid})
        elif self.mode=="actual":
            if not booking:
                raise UserError(_("Record a booking before entering its actual charges."))
            if not self.charge_on or self.charge_on>today:
                raise UserError(_("Enter an actual charge date of today or earlier."))
            value=booking.currency_id.round(amount_ok(self.amount))
            if not value: raise UserError(_("The charge rounds to zero in the booking currency."))
            env["exim.freight.charge"].sudo().create({"booking_id":booking.id,"amount":value,
                "charge_on":self.charge_on,"reference":ref,"memo":clean(self.memo,_("Description"),160),
                "recorded_by":env.uid})
        else:
            raise UserError(_("Choose a Freight Desk action."))
        self.unlink()
        return {"type":"ir.actions.act_window_close"}

