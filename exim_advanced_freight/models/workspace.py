from odoo import _, api, models
from odoo.exceptions import AccessError
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld

from .advanced import MODES, STATES, FIN, BILLING

LIST, CASE = "advanced_freight", "advanced_freight_case"
STEPS = {
    "af_book": ("draft", "Mark Booked", "action_book"),
    "af_depart": ("booked", "Record Departure", "action_depart"),
    "af_arrive": ("transit", "Record Arrival", "action_arrive"),
    "af_deliver": ("arrived", "Record Delivery", "action_deliver"),
    "af_submit": ("delivered", "Submit to Finance", "action_submit_review"),
}


class AdvancedFreightWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _af_reviewer(self):
        u = self.env.user
        return u.has_group(FIN) and u.has_group(BILLING) and self.env.company.sudo().exim_finance_user_id == u

    def _af_pick(self, ident):
        if type(ident) is not int or ident < 1:
            raise AccessError(_("Select a freight file in the active company."))
        row = self.env["exim.advanced.freight"].search(
            [("id", "=", ident), ("company_id", "=", self.env.company.id)], limit=1)
        if not row:
            raise AccessError(_("This freight file is unavailable."))
        return row

    def _af_action(self, model, view, name, rid=False, defaults=None):
        return self._overlay({"type": "ir.actions.act_window", "name": name, "res_model": model,
                              "res_id": rid, "views": [[self.env.ref("exim_advanced_freight." + view).id, "form"]],
                              "context": defaults or {}})

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        roles = self._roles()
        reviewer = self._af_reviewer()
        allowed = roles["ops"] or reviewer
        if page not in (LIST, CASE):
            result = super().get_screen(page, ident, term, payer)
            if allowed:
                result["nav"].append({"key": LIST, "label": "Advanced Freight"})
                if roles["ops"] and page in ("shipment", "actuals", "freight_case"):
                    linked = self.env["exim.advanced.freight"].search([
                        ("picking_id", "=", ident), ("company_id", "=", self.env.company.id)], limit=1)
                    result["actions"].append(btn("Open Advanced Freight" if linked else "Plan Advanced Freight", "af_from_picking", True))
            return result
        if not allowed:
            raise AccessError(_("Advanced Freight is for Operations and assigned Finance."))
        result = super().get_screen("desk")
        result["nav"].append({"key": LIST, "label": "Advanced Freight"})
        result.update(page=page, ident=ident, active=LIST, queue_view=False, detail=False, queue=[], actions=[],
                      main=[], side=[], metrics=[])
        if page == LIST:
            domain = [("company_id", "=", self.env.company.id)]
            if isinstance(term, str) and term.strip():
                t = term[:80].strip()
                domain += ["|", "|", ("name", "ilike", t), ("booking_reference", "ilike", t), ("picking_id.name", "ilike", t)]
            model = self.env["exim.advanced.freight"]
            rows = model.search(domain, limit=60)
            result.update(title="Advanced Freight", subtitle="Extend Freight Desk with routing, cargo, containers and cost review.",
                          queue_party_label="Transfer / Carrier", queue_view=True,
                          actions=[btn("New Freight File", "af_new"), btn("Record Sourced Location", "af_location", True)] if roles["ops"] else [],
                          queue=[{"target":CASE, "id":r.id, "ref":r.name,
                                  "partner":r.picking_id.sudo().name + " · " + (r.carrier_id.display_name or "No carrier"),
                                  "status":dict(STATES)[r.state], "owner":"Finance" if r.state == "review" else "Operations",
                                  "next":dict(MODES)[r.mode], "date":str(r.write_date.date())} for r in rows],
                          metrics=[["Nominal TEU", f"{sum(rows.mapped('nominal_teu')):,.2f}", "Planning · listed files"],
                                   ["Cargo volume", f"{sum(rows.mapped('cbm')):,.3f} CBM", "Listed files"],
                                   ["Late legs", sum(rows.mapped("late_legs")), "Past ETA or recorded late · listed files"]])
            return result
        r = self._af_pick(ident)
        p = r.picking_id.sudo()
        po = p.purchase_id if p.picking_type_code == "incoming" else self.env["purchase.order"]
        so = p.sale_id if p.picking_type_code == "outgoing" else self.env["sale.order"]
        amount = lambda n: f"{r.currency_id.name} {n:,.{r.currency_id.decimal_places}f}"
        actions = [btn("All Freight Files", "screen:advanced_freight", True)]
        if roles["ops"] and r.state not in ("review","closed"):
            actions.insert(0, btn("Manage Freight File","af_edit"))
            actions += [btn(label, key) for key,(state,label,method) in STEPS.items() if state == r.state]
        if reviewer and r.state == "review":
            actions.insert(0,btn("Finance Decision","af_review"))
        warning = ("Actual charges are pending." if not r.actual_recorded else
                   _("Actual costs exceed the estimate; verify evidence before closing.") if r.variance > 0 else "")
        if r.state == "closed":
            warning = ""
        result.update(title=f"{dict(MODES)[r.mode]} Freight", subtitle="Manually recorded route and financial evidence.",
                      ref=r.name, detail=True, actions=actions,
                      metrics=[["Cargo volume",f"{r.cbm:,.3f} CBM","Dimensions × pieces"],
                               ["Gross weight",f"{r.gross_kg:,.2f} kg","Manifest"],
                               ["Chargeable weight",f"{r.chargeable_kg:,.2f} kg","Air uses greater of gross and volumetric"]],
                      main=[
                          block("Booking & Shipment", pill=dict(STATES)[r.state],
                                pairs=[fld("Native transfer",p.name),fld("Commercial order",so.name or po.name),
                                       fld("Carrier",r.carrier_id.display_name),fld("Booking",r.booking_reference),
                                       fld("Freight Desk booking",r.desk_reference),fld("Transport reference",r.transport_document),
                                       fld("Vessel",r.vessel_name),fld("IMO",r.imo_number),fld("Voyage",r.voyage),fld("Owner",r.owner_id.name)]),
                          block("Route & Transshipment",heads=["Leg","Route","Planned ETD / ETA","Actual departed / arrived","Service"],
                                rows=[[str(l.sequence),l.from_id.code + " → " + l.to_id.code,
                                       str(l.planned_departure)[:16] + " / " + str(l.planned_arrival)[:16],
                                       str(l.actual_departure or "—")[:16] + " / " + str(l.actual_arrival or "—")[:16],
                                       l.service_reference or "—"] for l in r.leg_ids],
                                text="Times are shown in UTC; Operations records events manually."),
                          block("Cargo Manifest",heads=["Cargo","Pieces","CBM","Gross kg","Container"],
                                rows=[[c.name,str(c.pieces),f"{c.volume_cbm:,.3f}",f"{c.total_kg:,.2f}",c.container_id.number or "—"] for c in r.cargo_ids]),
                          block("Containers & Free Time",heads=["Container","Size","Seal","CBM used / capacity","kg used / payload","Est. demurrage","Est. detention"],
                                rows=[[c.number,c.size+" ft",c.seal or "—",f"{c.used_cbm:g} / {c.capacity_cbm:g}",
                                       f"{c.used_kg:g} / {c.payload_kg:g}",amount(c.demurrage) if c.discharge_on and c.gate_out_on else "Pending",
                                       amount(c.detention) if c.gate_out_on and c.empty_return_on else "Pending"] for c in r.container_ids],
                                text="Calendar days between actual events minus configured free days. Estimated only; rates use the file currency."),
                          block("Freight Charge Evidence",heads=["Stage","Charge","Reference","Amount"],
                                rows=[[l.stage.title(),dict(l._fields["kind"].selection)[l.kind],l.reference,amount(l.amount)] for l in r.cost_ids],
                                text="The selected cost source avoids double-counting Freight Desk and local charges.")
                      ],
                      side=[block("Marine & Route Indicators",
                                  pairs=[fld("Nominal TEU", f"{r.nominal_teu:,.2f}"),
                                         fld("Legs later than ETA", str(r.late_legs))],
                                  text="TEU factors 20 ft = 1, 40 ft = 2, 45 ft = 2.25 (nominal planning only). Late means arrived after ETA, or ETA passed without actual arrival."),
                            block("Freight Cost Review",warning=warning,
                                  pairs=[fld("Estimated",amount(r.estimated_cost)),fld("Actual",amount(r.actual_cost) if r.actual_recorded else "Pending"),
                                         fld("Variance",amount(r.variance) if r.actual_recorded else "Pending"),
                                         fld("Container free-time estimate",amount(r.dd_exposure)),
                                         fld("Currency",r.currency_id.name),fld("Rate reference",r.rate_source)],
                                  text="No accounting entries or carrier instructions are created."),
                            block("Finance Decision",pairs=[fld("Reviewer",r.reviewed_by.name),fld("Decision time (UTC)",r.reviewed_at)],
                                  text=r.review_note or "No decision recorded.")])
        return result

    @api.model
    def run_step(self,page,ident,key,data=None):
        if key not in ("af_new","af_location","af_from_picking","af_edit","af_review",*STEPS):
            return super().run_step(page,ident,key,data)
        roles = self._roles()
        if key in ("af_new", "af_location", "af_from_picking"):
            if not roles["ops"]:
                raise AccessError(_("Only Operations can start a freight file."))
            if key == "af_location" and page == LIST:
                return self._af_action("exim.freight.location","location_form","Record Sourced Location")
            if key == "af_new" and page == LIST:
                return self._af_action("exim.advanced.freight","advanced_form","New Freight File")
            if key == "af_from_picking" and page in ("shipment","actuals","freight_case"):
                p = self.env["exim.advanced.freight"]._checked_picking(ident)
                r = self.env["exim.advanced.freight"].search([
                    ("picking_id","=",p.id),("company_id","=",self.env.company.id)],limit=1)
                return self._af_action("exim.advanced.freight","advanced_form","Freight File", r.id or False,
                                       {"default_picking_id":p.id} if not r else {})
            raise AccessError(_("This freight action is unavailable."))
        if page != CASE:
            raise AccessError(_("Open the Advanced Freight file first."))
        r = self._af_pick(ident)
        if key == "af_review":
            r._check_reviewer()
            if r.state != "review":
                raise AccessError(_("The freight file is not in Finance review."))
            return self._af_action("exim.advanced.freight.review","review_form","Finance Freight Decision",
                                   defaults={"default_freight_id":r.id})
        if not roles["ops"]:
            raise AccessError(_("Only Operations can manage freight."))
        if key == "af_edit" and r.state not in ("review","closed"):
            return self._af_action("exim.advanced.freight","advanced_form","Manage Freight File",r.id)
        if key in STEPS:
            getattr(r,STEPS[key][2])()
            return True
        raise AccessError(_("The freight file is not editable."))
