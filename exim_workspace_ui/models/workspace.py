from copy import deepcopy

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_export_operations.models.shipment import FINANCE, OPS, SALES
from odoo.addons.exim_structured_costing.models.costing import CostError
from odoo.addons.exim_quote_review.models.quote_review import can_run_exim_sales

ACCOUNT = "account.group_account_invoice"
ADMIN = "base.group_system"

TITLES = {
    "desk": "Export Desk", "inquiries": "Buyer Inquiries", "quotes": "Quotations",
    "review": "Finance Review", "orders": "Export Orders", "shipping": "Shipments",
    "payments": "Invoice & Payment", "settings": "Trade Settings",
}
SPECS = {
    "inquiries": ("crm.lead", [("exim_is_buyer_inquiry", "=", True)]),
    "quotes": ("sale.order", [("state", "in", ["draft", "sent"])]),
    "review": ("sale.order", [("state", "in", ["draft", "sent"]), ("exim_review_requested_at", "!=", False)]),
    "orders": ("sale.order", [("state", "=", "sale")]),
    "shipping": ("stock.picking", [("picking_type_code", "=", "outgoing"), ("state", "!=", "cancel"),
                                           ("exim_workspace_shipping", "=", True)]),
    "payments": ("account.move", [("move_type", "=", "out_invoice"), ("state", "!=", "cancel"),
                                 ("invoice_line_ids.sale_line_ids.order_id.exim_finance_decision", "=", "approved")]),
}
ORDER_SCOPE = ["|", "|", "|", ("opportunity_id.exim_is_buyer_inquiry", "=", True),
               ("exim_trade_term", "!=", False), ("exim_route", "!=", False), ("exim_review_requested_at", "!=", False)]
QUOTE_DETAIL = ("quote", "cost", "approval", "order", "complete")


def fld(label, value):
    return [str(label), str(value) if value not in (None, False, "") else "—"]


def block(title, *, pairs=(), heads=(), rows=(), text="", actions=(), pill="", warning="", feature=""):
    return dict(title=title, pairs=list(pairs), heads=list(heads), rows=list(rows),
                text=text, actions=list(actions), pill=pill, warning=warning, feature=feature)


def btn(label, key, secondary=False):
    return dict(label=label, key=key, secondary=secondary)


class Workspace(models.AbstractModel):
    _name = "exim.workspace.ui"
    _description = "EXIM TRADE SUITE workspace presentation"

    def _roles(self):
        u = self.env.user
        roles = {k: u.has_group(g) for k,g in
                 (("sales",SALES),("finance",FINANCE),("ops",OPS),("account",ACCOUNT),("admin",ADMIN))}
        roles["sales"] = can_run_exim_sales(u)
        roles["billing"] = roles["finance"] and roles["account"]
        if not u.has_group("base.group_user") or not any(roles[k] for k in ("sales","finance","ops","admin")):
            raise AccessError(_("An Exim workspace role is required."))
        return roles

    def _allow(self, key, roles):
        if key == "shipping":
            return roles["ops"]
        if key == "payments":
            return roles["billing"]
        if key == "review":
            return roles["finance"]
        if key == "settings":
            return roles["admin"]
        return roles["sales"] or key == "desk" or (roles["finance"] and key in ("quotes", "orders"))

    def _scope(self, key):
        model, domain = SPECS[key]
        if not self.env[model].has_access("read"):
            raise AccessError(_("You cannot read records in this workspace."))
        domain = domain + [("company_id", "=", self.env.company.id)]
        if model == "sale.order":
            domain += ORDER_SCOPE
        return self.env[model], domain

    def _list(self, key, term=""):
        model, domain = self._scope(key)
        if term:
            domain += [("name", "ilike", term)]
        return model.search(domain, limit=45, order="write_date desc, id desc")

    def _pick(self, page, ident, roles):
        base = {"inquiry":"inquiries","quote":"quotes","cost":"quotes","approval":"review",
                "order":"orders","complete":"orders","shipment":"shipping","actuals":"shipping",
                "invoice":"payments","payment":"payments"}.get(page)
        if not base or not self._allow(base, roles):
            raise AccessError(_("This view is not available for your Exim role."))
        model, domain = self._scope(base)
        # The same case link stays valid after a state transition.
        if page in QUOTE_DETAIL:
            domain = ORDER_SCOPE + [("company_id", "=", self.env.company.id)]
        record = model.search(domain + [("id","=",ident)],limit=1)
        if not record:
            raise AccessError(_("This record is not accessible in the current company."))
        record.check_access("read")
        return record

    def _amount(self, currency, value):
        return f"{currency} {float(value or 0):,.2f}"

    def _caption(self, record, key):
        if key == "inquiries":
            return ("Qualified" if record.exim_qualified_at else "Needs Qualification", "Sales",
                    "Open Inquiry", "inquiry", record.partner_id.display_name or record.name)
        if key in ("quotes","review","orders"):
            stage, status, desc, owner, _ = record._exim_workspace_step()
            target = "approval" if key=="review" else ("complete" if status=="Paid" and not owner else "order") if key=="orders" else "quote"
            return (status, owner or "Complete", desc, target, record.partner_id.display_name)
        if key == "shipping":
            val = record.exim_milestone
            return (dict(record._fields["exim_milestone"].selection)[val], "Operations",
                    "Continue Shipment", "actuals" if val=="delivered" else "shipment", record.partner_id.display_name)
        return (dict(record._fields["payment_state"]._description_selection(self.env)).get(record.payment_state,"Draft"),
                "Finance", "Open Invoice", "invoice" if record.state=="draft" else "payment", record.partner_id.display_name)

    def _queue(self,key,term,roles):
        rows=[]
        keys=[k for k in SPECS if self._allow(k,roles)] if key=="desk" else [key]
        if key=="desk" and "review" in keys:
            keys.remove("review")
            keys.insert(0,"review")
        seen=set()
        for k in keys:
            for r in self._list(k,term):
                if key=="desk" and k=="review" and r.exim_review_status!="pending":
                    continue
                status,owner,next_text,target,partner=self._caption(r,k)
                record_key=(r._name,r.id)
                if key=="desk" and (record_key in seen or (
                        roles["finance"] and not roles["sales"] and not roles["ops"] and owner!="Finance")):
                    continue
                seen.add(record_key)
                rows.append({"id":r.id,"target":target,"ref":r.name,"partner":partner,
                             "status":status,"owner":owner,"next":next_text,
                             "date":str(r.write_date.date()) if r.write_date else ""})
        return rows[:60]

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        roles=self._roles()
        nav=[{"key":k,"label":v} for k,v in TITLES.items() if self._allow(k,roles) and (k!="quotes" or roles["sales"])]
        base=dict(nav=nav,is_sales=roles["sales"],role="Finance" if roles["finance"] else "Operations" if roles["ops"] else "Sales" if roles["sales"] else "Admin",
                  company=self.env.company.display_name, page=page, ident=ident, developer_support=self.env.company._exim_support_links(),
                  main=[], side=[], metrics=[], actions=[], queue=[], subtitle="", title="", step=0,ref="", detail=False, active=page)
        if page in SPECS or page=="desk":
            if not self._allow(page,roles):
                raise AccessError(_("Your role cannot open this Exim queue."))
            rows=self._queue(page,str(term or "")[:80],roles)
            base.update(title=TITLES[page],subtitle="See who needs to act next without switching Odoo apps.",
                        queue=rows,queue_view=True)
            if page=="desk":
                base["metrics"]=[["Sales work",sum(r["owner"]=="Sales" for r in rows),"In the current view"],
                                 ["Finance work",sum(r["owner"]=="Finance" for r in rows),"Approvals and receivables"],
                                 ["Operations work",sum(r["owner"]=="Operations" for r in rows),"Shipments and actuals"]]
            if page in ("desk","inquiries") and roles["sales"]:
                base["actions"]=[btn("New Buyer Inquiry","new_inquiry")]
            return base
        if page=="settings":
            if not roles["admin"]:
                raise AccessError(_("Only system administrators may view Exim setup."))
            c=self.env.company
            reviewer=c.exim_finance_user_id
            wh=self.env["stock.warehouse"].search_count([("company_id","=",c.id)])
            journals={k:self.env["account.journal"].search_count([("company_id","=",c.id),("type","=",k)]) for k in ("sale","bank")}
            base.update(title="Trade Settings",subtitle="Set up once, then verify the company prerequisites.",detail=True)
            base["main"]=[block("Company configuration",pairs=[fld("Company",c.name),fld("Finance reviewer",reviewer.name),
                             fld("Outbound warehouses",str(wh)),fld("Sales journals",str(journals["sale"])),
                             fld("Bank journals",str(journals["bank"]))],actions=[btn("Open Odoo Setup","settings_native")]),
                          block("Role matrix",heads=["Role","Workflow responsibilities"],rows=[
                             ["Sales","Qualify, quote, request approval and confirm"],["Finance","Review, invoice and reconcile"],
                             ["Operations","Book, validate, dispatch and close actuals"]])]
            base["side"]=[block("Setup Check",pairs=[fld("Reviewer","Ready" if reviewer and reviewer.active and not reviewer.share and reviewer.has_group(FINANCE) and c in reviewer.company_ids else "Needs setup"),
                                fld("Outbound routing","Warehouse configured" if wh else "Needs setup"),
                                fld("Sales journal","Present" if journals["sale"] else "Needs setup"),
                                fld("Bank journal","Present" if journals["bank"] else "Needs setup")],
                                text="Warehouse existence is not a validation of every product’s routes. Live gateways are not required.",
                                actions=[btn("Run Setup Check","screen:settings",True)])]
            return base
        if type(ident) is not int or ident < 1:
            raise UserError(_("Select an export record."))
        rec=self._pick(page,ident,roles)
        base.update(detail=True,ref=rec.name)
        if page=="inquiry":
            return self._inquiry(base,rec)
        if page in QUOTE_DETAIL:
            return self._order_screen(base,rec,page,roles,payer)
        if page in ("shipment","actuals"):
            return self._shipment(base,rec,page)
        return self._invoice(base,rec,page)

    def _inquiry(self,b,k):
        qualified=bool(k.exim_qualified_at)
        b.update(title="Buyer Inquiry",active="inquiries",step=1,subtitle="Verify the buyer and the request before creating a quotation.")
        b["main"]=[block("Buyer & Contact",pairs=[fld("Buyer company",k.partner_id.display_name),fld("Country / destination",k.country_id.name),
                       fld("Business email",k.email_from),fld("Business WhatsApp",k.exim_whatsapp),
                       fld("Contact checked","Yes" if k.exim_contact_verified else "Not checked"),
                       fld("Inquiry source",k.exim_inquiry_source_note)]),
                   block("Trade Request",pairs=[fld("Inquiry reference",k.exim_inquiry_reference),
                       fld("Commodity",k.exim_commodity_interest),fld("Sales owner",k.user_id.display_name),
                       fld("Requested volume",f"{k.exim_request_quantity:g} {k.exim_request_uom.name or ''}" if k.exim_request_quantity else None),
                       fld("Preferred term",k.exim_preferred_term),fld("Route",k.exim_request_route),
                       fld("Availability window",k.exim_availability_on)],
                       actions=[btn("Edit Inquiry","native",True)])]
        b["side"]=[block("Qualification Checklist",pill="Qualified" if qualified else "Needs Qualification",
             text="Use at least one verified business contact. The qualification action checks for duplicates.",
             actions=[btn("Create Quotation","new_quote")] if qualified else [btn("Qualify Buyer Inquiry","qualify")])]
        return b

    def _order_screen(self,b,o,page,roles,payer):
        cur=o.currency_id.name
        money=lambda v:self._amount(cur,v)
        stage,status,next_step,owner,cta=o._exim_workspace_step()
        perm_write=o.has_access("write")
        structured=o.exim_cost_sheet
        main_button={"submit":"Request Approval","approve":"Approve Revision","confirm":"Confirm Sales Order",
                     "shipment":"Open Shipment","invoice_create":"Create Invoice","invoice_open":"Open Invoice",
                     "invoice_post":"Open Invoice to Post","payment":"Open Invoice for Payment"}
        act=[]
        if cta and cta in main_button and (perm_write or cta.startswith("invoice_") or cta in ("payment","shipment")):
            act.append(btn(main_button[cta],"next"))
        if cta=="approve":
            act.append(btn("Request Changes","changes",True))
        if page=="approval" and not o.exim_can_decide:
            act=[a for a in act if a["key"]!="next"]
        b.update(active={"quote":"quotes","cost":"quotes","approval":"review","order":"orders","complete":"orders"}[page],
                 step={"quote":2,"cost":2,"approval":3,"order":4 if stage=="Shipment" else 5 if stage=="Payment" else 3,"complete":5}[page],
                 subtitle="One export case, its current status and its next action.")
        quote_nav=[btn("Quote Review","screen:quote",True),btn("Cost Sheet","screen:cost",True)]
        if roles["finance"]:
            quote_nav.append(btn("Finance Review","screen:approval",True))
        if o.state=="sale":
            quote_nav.append(btn("Export Order","screen:order",True))
        b["actions"]=quote_nav
        if page in ("order","complete"):
            closed=(status=="Paid" and not owner)
            if page=="order" and closed:
                page="complete"
            b.update(title="Completed Export File" if page=="complete" else "Export Order")
            b["metrics"]=[["Quoted amount",money(o.amount_untaxed),"Before taxes"],
                          ["Actual seller cost",money(o.exim_actual_cost_total) if o.exim_actual_costs_complete else "Incomplete","Confirmed at delivery"],
                          ["Actual contribution",money(o.exim_actual_contribution) if o.exim_actual_costs_complete else "Pending","Before tax"]]
            pick, inv=o._exim_workspace_related()
            b["main"]=[block("Linked Case Records",pairs=[fld("Buyer inquiry",o.exim_inquiry_reference),
                       fld("Buyer",o.partner_id.display_name),fld("Sales order",o.name),fld("Trade term",o.exim_trade_term),
                       fld("Shipments",str(len(pick))),fld("Customer invoices",str(len(inv)))],
                       actions=[btn("Open Native Sales Order","native",True)] if roles["sales"] else []),
                       block("Decision History",text=o.exim_review_decision_log or "No finance decisions recorded.")]
            if page=="complete" and roles["billing"] and inv:
                act.append(btn("Open Invoice","related_invoice",True))
            b["side"]=[block("Current Status",pill=status,text=f"Next: {owner or 'Complete'}. {next_step}",actions=act),
                       block("Quoted vs Actual",pairs=[fld("Approved seller cost",money(o.exim_approved_seller_cost)),
                               fld("Approved contribution",money(o.exim_approved_contribution)),
                               fld("Actual costs confirmed","Yes" if o.exim_actual_costs_complete else "Not yet")])]
            return b
        try:
            payload=o.get_exim_quote_review()
            warning=""
        except UserError as err:
            payload={}
            warning=str(err)
        if structured:
            try:
                calculated=o._exim_calculate_sheet(structured)
            except (CostError,ArithmeticError,KeyError):
                calculated=None
        else:
            calculated=None
        if page=="approval":
            revision=len(o.exim_finance_history or [])+(1 if o.exim_review_status=="pending" else 0)
            b.update(title="Finance Review",ref=f"{o.name} · REV {max(revision,1):02d}",
                     subtitle="Approve the recorded snapshot, or return it to Sales with a reason.")
            snap=o.exim_review_snapshot or {}
            earlier=next((x.get("snapshot") for x in reversed(o.exim_finance_history or [])
                          if x.get("decision")=="approved" and x.get("snapshot")),None)
            def num(d,k):
                x=(d or {}).get(k)
                return "—" if x is None else (f"{x:.1f}%" if k=="margin" else money(x))
            rows=[[l,num(earlier,k),num(snap,k),num(payload,k)] for l,k in
                  [("Quote value","selling"),("Seller cost","seller_cost"),("Contribution","contribution"),("Margin","margin")]]
            def landed(d):
                sheet=(d or {}).get("structured_cost_sheet") or {}
                return ", ".join(f"{r['code']}: {r['party'].title()}" for r in sheet.get("rows",[])
                                 if r.get("stage")=="landed") or "—"
            rows.insert(0,["Destination payer",landed(earlier),landed(snap),landed({"structured_cost_sheet":structured})])
            b["main"]=[block("Snapshot Comparison",heads=["Measure","Prior approved","Submitted","Current"],rows=rows,
                             warning=warning),block("Decision History",text=o.exim_review_decision_log or "No decisions yet.")]
            b["side"]=[block("Finance Decision",pill=status,warning="Only the assigned reviewer may approve. Sales must then confirm to create the delivery.",
                             pairs=[fld("Reviewer",o.exim_requested_reviewer_id.display_name),
                                    fld("Submitted by",o.exim_review_requester_id.display_name),
                                    fld("Submitted at",o.exim_review_requested_at)],actions=act)]
            return b
        if page=="cost":
            b.update(title="Export Cost Sheet",subtitle="Compare who bears a charge without changing the approved snapshot.")
            options=[]
            scenario=[]
            selected=None
            rows=[]
            if calculated:
                for i,(component,value,fx) in enumerate(calculated["components"]):
                    rows.append([component.code,(component.stage or "Outside benchmark").upper(),
                                 component.party.title(),component.reference,
                                 f"{component.currency} {component.amount}" + (f" · FX {fx.rate}" if fx else ""),money(value)])
                    if component.stage=="landed" and component.party in ("buyer","seller"):
                        options.append((i,component.code))
                try:
                    selected=int(payer)
                except (ValueError,TypeError):
                    selected=options[0][0] if options else None
                if any(i==selected for i,_ in options):
                    alternative=[]
                    for who in ("buyer","seller"):
                        clone=deepcopy(structured)
                        clone["rows"][selected]["party"]=who
                        alternative.append(o._exim_calculate_sheet(clone))
                    a,z=alternative
                    scenario=[[name,money(a[field]),money(z[field])] for name,field in
                              [("Seller cost","seller_cost"),("Contribution","modeled_profit")]]
                    scenario.insert(0,["Landed benchmark",money(a["stage_totals"]["landed"]),money(z["stage_totals"]["landed"])])
                    scenario.append(["Margin",*(f"{x['margin_pct']:.1f}%" if x["margin_pct"] is not None else "Unavailable" for x in alternative)])
            choices=[btn(label,"compare:"+str(i),i!=selected) for i,label in options]
            ready=roles["sales"] and perm_write and o.state in ("draft","sent") and o.exim_review_status!="pending"
            if ready and scenario and selected is not None:
                for who in ("buyer","seller"):
                    if structured["rows"][selected]["party"]!=who:
                        choices.append(btn("Apply "+who.title()+" as Payer",f"apply_payer:{selected}:{who}",True))
            b["main"]=[block("Cost Lines",heads=["Charge","Stage","Payer","Evidence","Source / FX","Effective"],rows=rows,
                             pairs=[fld("Valuation date",(structured or {}).get("valuation_on")),fld("Quotation currency",cur)],
                             text="No structured costs yet. Open the editor to add amounts, dated FX and evidence." if not rows else "",
                             actions=([btn("Confirm Cost Inputs","confirm_cost"),btn("Edit Export Cost Sheet","edit_cost",True)]
                                       if ready and calculated and not o.exim_costs_complete
                                       else [btn("Edit Export Cost Sheet","edit_cost")] if ready else []))]
            if scenario:
                b["metrics"]=[["Buyer pays duty",scenario[-1][1],scenario[-2][1]+" estimated contribution"],
                              ["Seller pays duty",scenario[-1][2],scenario[-2][2]+" estimated contribution"],
                              ["Landed benchmark",scenario[0][1],"Unchanged in both scenarios"]]
            b["side"]=[block("Compare Payer Scenarios",heads=["Measure","Buyer pays","Seller pays"],rows=scenario,
                             text="Select a destination charge to compare both payers." if options else "Add a seller- or buyer-paid Landed charge to try the comparison.",
                             actions=choices, warning="Simulation only; edits to approved inputs require reapproval.")]
            return b
        b.update(title="Quote Review",subtitle="Review the trade details, seller cost and finance decision together.")
        b["main"]=[block("Trade Details",pairs=[fld("Buyer",o.partner_id.display_name),fld("Trade term",o.exim_trade_term),
                   fld("Route",o.exim_route),fld("Currency",cur),fld("Quote validity",o.validity_date),
                   fld("Cost valuation",(structured or {}).get("valuation_on"))],actions=[btn("Edit Odoo Quotation","native",True)] if roles["sales"] else []),
                   block("Quoted Products",heads=["Product","Quantity","Unit price","Total"],
                         rows=[[l.product_id.display_name,f"{l.product_uom_qty:g} {l.product_uom_id.name or ''}",money(l.price_unit),money(l.price_subtotal)]
                               for l in o.order_line if not l.display_type][:40]),
                   block("Seller Cost Breakdown",heads=["Charge","Payer","Stage","Amount"],
                     rows=([[x.code,x.party.title(),(x.stage or "Outside benchmark").upper(),money(v)]
                           for x,v,_fx in calculated["components"] if x.party=="seller"] if calculated else
                           [[item["name"],"Seller","Manual",money(item["amount"])] for item in payload.get("costs",[])]),
                           actions=[btn("Open Export Cost Sheet","screen:cost",True)])]
        margin=(f"{o.exim_quoted_margin:.1f}%" if o.exim_margin_available else
                f"{calculated['margin_pct']:.1f}%" if calculated and calculated["margin_pct"] is not None else "Not available")
        desc=warning or next_step
        if calculated and not o.exim_costs_complete:
            desc="Cost estimate is visible; confirm the inputs on the Cost Sheet before requesting approval."
        quick=[]
        if structured and calculated:
            target=next((n for n,r in enumerate(structured["rows"])
                         if r.get("stage")=="landed" and r.get("party") in ("buyer","seller")),None)
            if target is not None:
                for who in ("buyer","seller"):
                    compare=deepcopy(structured)
                    compare["rows"][target]["party"]=who
                    result=o._exim_calculate_sheet(compare)
                    quick.append([who.title()+" pays "+structured["rows"][target]["code"].lower(),
                                  f"{result['margin_pct']:.1f}%" if result["margin_pct"] is not None else "Unavailable"])
        b["side"]=[block("Quote Summary",pill=status,
                   pairs=[fld("Selling price",money(o.amount_untaxed)),fld("Total seller cost",money(o.exim_total_seller_cost)),
                          fld("Estimated contribution",money(o.exim_quoted_contribution) if o.exim_margin_available else "Not available")],
                          feature=margin,warning=desc,actions=act),
                   block("Compare Payer Scenarios",heads=["Payer","Margin"],rows=quick,
                         text="Test buyer-paid vs seller-paid destination charges without changing Odoo records." if not quick else "",
                         actions=[btn("Compare Cost Scenarios","screen:cost",True)])]
        return b

    def _shipment(self,b,p,page):
        mark=p.exim_milestone
        role_state=dict(p._fields["exim_milestone"].selection)[mark]
        shipping=page=="shipment"
        next_key={"planned":("Mark Booked","book"),"booked":("Confirm Dispatch","dispatch") if p.state=="done" else ("Validate Delivery","validate"),
                  "in_transit":("Mark Delivered","deliver"),"delivered":("Confirm Actual Costs","save_actuals")}[mark]
        b.update(title="Shipment Workspace" if shipping else "Delivery & Actual Costs",active="shipping",step=4,
                 subtitle="Track the commercial milestone alongside the native inventory transfer.")
        act=[btn(*next_key)] if not(p.exim_actual_costs_confirmed and mark=="delivered") else []
        if mark=="delivered" and shipping:
            act=[btn("Review Actual Costs","screen:actuals")]
        pcur=p.exim_currency_id.name or ""
        b["main"]=[block("Outbound Delivery",pairs=[fld("Sales order",p.exim_order_reference),fld("Buyer",p.partner_id.display_name),
                  fld("Trade term",p.exim_trade_term),fld("Inventory state",p.state.replace("_"," ").title()),
                  fld("Transport reference",p.exim_transport_reference),fld("Scheduled date",p.scheduled_date)],
                  actions=[btn("Open Inventory Transfer","native",True)]),
                  block("Milestone Timeline",heads=["Step","Time"],
                        rows=[[k,str(v or "Pending")] for k,v in [("Booked",p.exim_booked_at),("In Transit",p.exim_dispatched_at),("Delivered",p.exim_delivered_at)]]),
                  block("Shipment Documents",heads=["Document","Status"],rows=[
                        [doc.name,"Available"] for doc in self.env["ir.attachment"].search([
                            ("res_model","=","stock.picking"),("res_id","=",p.id)],limit=12)
                        ] if self.env["ir.attachment"].has_access("read") else [],
                        text="Packing lists and delivery evidence stay attached to the native transfer.",
                        actions=[btn("Open Transfer Documents","native",True)])]
        if page=="actuals":
            b["main"][0]["pairs"] += [fld("Actual seller cost",self._amount(pcur,p.exim_actual_seller_cost)),
                                     fld("Costs confirmed","Yes" if p.exim_actual_costs_confirmed else "Not yet")]
            # A visible export transfer may show aggregate same-company cost context, never quote lines or invoices.
            order=p.sudo().sale_id
            if order.company_id==p.company_id and order.exim_finance_decision=="approved":
                approved=order.exim_approved_seller_cost
                b["metrics"]=[["Approved seller cost",self._amount(pcur,approved),"Whole order snapshot"],
                              ["Actual seller cost",self._amount(pcur,order.exim_actual_cost_total) if order.exim_actual_costs_complete else "Incomplete","All outbound transfers"],
                              ["Actual contribution",self._amount(pcur,order.exim_actual_contribution) if order.exim_actual_costs_complete else "Pending","At quoted revenue, before tax"]]
                if order.exim_actual_costs_complete:
                    b["main"].append(block("Quoted vs Actual",heads=["Measure","Approved","Actual","Variance"],rows=[
                        ["Seller cost",self._amount(pcur,approved),self._amount(pcur,order.exim_actual_cost_total),
                         self._amount(pcur,order.exim_actual_cost_total-approved)],
                        ["Contribution",self._amount(pcur,order.exim_approved_contribution),self._amount(pcur,order.exim_actual_contribution),
                         self._amount(pcur,order.exim_actual_contribution-order.exim_approved_contribution)]]))

        b["side"]=[block("Current Status",pill=role_state,actions=act,
                    warning="Validate the native inventory transfer before you confirm dispatch." if mark=="booked" and p.state!="done"
                    else "Keep the booking, dispatch and delivery evidence linked to this transfer.")]
        if mark=="planned":
            b["input"]={"name":"booking","label":"Transport reference","value":p.exim_transport_reference or ""}
        if page=="actuals" and mark=="delivered" and not p.exim_actual_costs_confirmed:
            b["input"]={"name":"actual","label":"Confirmed actual seller cost ("+pcur+")","value":str(p.exim_actual_seller_cost or "0")}
        return b

    def _invoice(self,b,i,page):
        d=self._amount
        cur=i.currency_id.name
        label={"not_paid":"Awaiting Payment","partial":"Partially Paid","in_payment":"In Payment",
               "paid":"Paid","reversed":"Reversed"}.get(i.payment_state,
                    dict(i._fields["payment_state"]._description_selection(self.env)).get(i.payment_state,"Awaiting Payment"))
        applied=[]
        for item in (i.invoice_payments_widget or {}).get("content",[]):
            currency=self.env["res.currency"].browse(item.get("currency_id") or i.currency_id.id)
            applied.append([str(item.get("date") or "—"),item.get("ref") or item.get("name") or "—",
                            "Exchange difference" if item.get("is_exchange") else "Refund" if item.get("is_refund") else "Applied",
                            d(currency.name,item.get("amount"))])
        status="Draft Invoice" if i.state=="draft" else label
        b.update(title="Invoice Workspace" if page=="invoice" else "Payment & Reconciliation",active="payments",step=5,
                 subtitle="Follow the native invoice state and amount due, from posting to reconciliation.")
        b["metrics"]=[["Invoice total",d(cur,i.amount_total),"Native Odoo invoice"],
                      ["Balance applied",d(cur,i.amount_total-i.amount_residual),"Difference from amount due"],
                      ["Amount due",d(cur,i.amount_residual),"Remaining receivable"]]
        b["main"]=[block("Customer Invoice",pairs=[fld("Customer",i.partner_id.display_name),fld("Currency",cur),
                      fld("Invoice date",i.invoice_date),fld("Due date",i.invoice_date_due),
                      fld("Payment terms",i.invoice_payment_term_id.display_name),fld("Inquiry reference",i.exim_inquiry_references)]),
                  block("Invoice Lines",heads=["Description","Quantity","Unit price","Amount"],
                  rows=[[l.name,str(l.quantity),d(cur,l.price_unit),d(cur,l.price_subtotal)] for l in i.invoice_line_ids if l.display_type=="product"][:35]),
                  block("Payment & Match History",heads=["Date","Reference","Type","Applied"],rows=applied,
                  text="Open the invoice to confirm bank matching." if applied else "No payments are applied yet.",
                  actions=[btn("Open Invoice & Payment History","native",True)])]
        b["side"]=[block("Current Status",pill=status,warning="Paid is based on Odoo’s reconciled payment state, not just a zero balance.",
                         actions=([btn("Post Invoice","post_invoice")] if i.state=="draft" and i.has_access("write")
                                  else [btn("Register Payment","register_payment")] if i.state=="posted" and i.payment_state in ("not_paid","partial") and i.amount_residual else [])
                                  + [btn("Return to Export Order","invoice_order",True)])]
        return b

    @api.model
    def run_step(self,page,ident,key,data=None):
        roles=self._roles()
        if type(key) is not str or len(key)>48 or (data is not None and type(data) is not dict):
            raise UserError(_("Invalid workspace action."))
        data=data or {}
        if key=="new_inquiry":
            if page not in ("desk","inquiries") or not roles["sales"] or not self.env["crm.lead"].has_access("create"):
                raise AccessError(_("You cannot create a buyer inquiry."))
            return self._form("crm.lead",context={"default_type":"opportunity","default_exim_is_buyer_inquiry":True,
                                                  "default_company_id":self.env.company.id})
        if key=="settings_native" and page=="settings" and roles["admin"]:
            return self._form("res.company",self.env.company.id)
        if type(ident) is not int or ident<1:
            raise UserError(_("Select a workflow record."))
        rec=self._pick(page,ident,roles)
        if key=="native":
            if page in QUOTE_DETAIL and not roles["sales"]:
                raise AccessError(_("Use the Exim review or invoicing screen. Sales edits the quotation."))
            return self._form(rec._name,rec.id)
        if page in ("invoice","payment") and key in ("post_invoice","register_payment"):
            rec.check_access("write")
            if key=="post_invoice" and rec.state=="draft":
                result=rec.action_post()
                return self._overlay(result) if isinstance(result,dict) else self._open_from("payment",rec.id)
            if key=="register_payment" and rec.state=="posted" and rec.payment_state in ("not_paid","partial") and rec.amount_residual:
                result=rec.with_context(dont_redirect_to_payments=True).action_register_payment()
                return self._overlay(result,{"dont_redirect_to_payments":True})
            raise UserError(_("Refresh this invoice to see its current payment state."))
        if key=="invoice_order" and page in ("invoice","payment"):
            orders=rec.invoice_line_ids.sale_line_ids.order_id
            visible=self.env["sale.order"].search([("id","in",orders.ids),("company_id","=",self.env.company.id)])
            if len(visible)==1:
                return self._open_from("order",visible.id)
            from odoo.addons.exim_export_order.models.export_order import window
            return self._overlay(window(visible,_("Linked Export Orders")))
        if page=="inquiry":
            if key=="qualify":
                return rec.action_exim_qualify_inquiry()
            if key=="new_quote":
                original=rec.action_new_quotation()
                return self._form("sale.order",context=original.get("context") or {})
        if page in QUOTE_DETAIL:
            if key=="next":
                step=rec._exim_workspace_step()[-1]
                if page=="approval" and (step!="approve" or not rec.exim_can_decide):
                    raise AccessError(_("Only the assigned Finance reviewer can approve here."))
                result=rec.action_exim_workspace_next()
                if step=="confirm" and rec.state=="sale":
                    return self._open_from("order",rec.id)
                if isinstance(result,dict) and result.get("type")=="ir.actions.act_window":
                    model=result.get("res_model")
                    if result.get("res_id") and model in ("account.move","stock.picking"):
                        if model=="account.move":
                            inv=self.env["account.move"].browse(result["res_id"])
                            inv.check_access("read")
                            return self._open_from("invoice" if inv.state=="draft" else "payment",inv.id)
                        p=self.env["stock.picking"].browse(result["res_id"])
                        p.check_access("read")
                        return self._open_from("actuals" if p.exim_milestone=="delivered" else "shipment",p.id)
                    return self._overlay(result,{"exim_embedded_invoice":True} if model=="sale.advance.payment.inv" else {})
                return result
            if key=="changes" and rec.exim_can_decide:
                return rec.action_exim_open_changes()
            if key=="edit_cost" and page=="cost":
                return rec.action_exim_edit_cost_sheet()
            if key.startswith("apply_payer:") and page=="cost":
                parts=key.split(":")
                if len(parts)!=3 or not parts[1].isdigit() or parts[2] not in ("buyer","seller"):
                    raise UserError(_("Select a valid payer scenario."))
                rec._exim_check_cost_editable()
                rec._exim_lock()
                sheet=(rec.exim_cost_sheet or {}).get("rows",[])
                index=int(parts[1])
                if index>=len(sheet) or sheet[index].get("stage")!="landed" or sheet[index].get("party") not in ("buyer","seller"):
                    raise UserError(_("Select a buyer- or seller-paid destination charge."))
                rec._exim_check_cost_editable()
                act=rec.action_exim_edit_cost_sheet()
                wizard=self.env["exim.cost.wizard"].browse(act["res_id"])
                row=wizard.line_ids.filtered(lambda line:line.code==sheet[index]["code"])
                if len(row)!=1:
                    raise UserError(_("The cost sheet changed. Open the current scenario again."))
                row.party=parts[2]
                wizard.action_apply()
                return True
            if key=="confirm_cost" and page=="cost":
                rec._exim_check_cost_editable()
                rec._exim_lock()
                rec._exim_check_cost_editable()
                if not rec.exim_cost_sheet:
                    raise UserError(_("Add a structured cost sheet before confirming inputs."))
                try:
                    rec._exim_calculate_sheet(rec.exim_cost_sheet)
                except (CostError,ArithmeticError,KeyError) as error:
                    raise UserError(_("Resolve the cost sheet before confirming inputs: %s", str(error))) from error
                rec.write({"exim_costs_complete":True})
                return True
            if key=="related_invoice" and page=="complete" and roles["billing"]:
                from odoo.addons.exim_export_order.models.export_order import window
                _p, invoices=rec._exim_workspace_related()
                visible=self.env["account.move"].search([("id","in",invoices.ids)])
                if len(visible)==1:
                    return self._open_from("invoice" if visible.state=="draft" else "payment",visible.id)
                return self._overlay(window(visible,_("Customer Invoice")))
        if page in ("shipment","actuals"):
            rec._check_exim_operator()
            if key=="book" and rec.exim_milestone=="planned":
                ref=data.get("booking")
                if type(ref) is not str or not ref.strip() or len(ref)>140:
                    raise UserError(_("Enter a transport reference between 1 and 140 characters."))
                rec.write({"exim_transport_reference":ref.strip()})
                return rec.action_exim_book_shipment()
            if key=="validate" and rec.exim_milestone=="booked" and rec.state not in ("done","cancel"):
                return rec.button_validate()
            if key=="dispatch":
                return rec.action_exim_dispatch_shipment()
            if key=="deliver":
                return rec.action_exim_deliver_shipment()
            if key=="save_actuals" and page=="actuals" and rec.exim_milestone=="delivered":
                from decimal import Decimal, InvalidOperation
                value=data.get("actual")
                if type(value) is not str or len(value)>24:
                    raise UserError(_("Enter a valid actual cost."))
                try:
                    amount=Decimal(value.strip())
                    if not amount.is_finite() or not 0<=amount<=Decimal("100000000000"):
                        raise ValueError()
                except (InvalidOperation,ValueError):
                    raise UserError(_("Enter a nonnegative finite actual cost.")) from None
                rec.write({"exim_actual_seller_cost":float(amount),"exim_actual_costs_confirmed":True})
                return True
        raise AccessError(_("This action is not available for your role or record."))

    def _overlay(self,result,context=None):
        if not isinstance(result,dict) or result.get("type")!="ir.actions.act_window":
            return result
        return dict(result,target="new",context={**(result.get("context") or {}),
                                               **(context or {}),"exim_embedded":True})

    def _form(self,model,ident=None,context=None):
        names={
            "crm.lead":("Buyer Inquiry","dialog_inquiry"),
            "sale.order":("Quotation Details","dialog_quote"),
            "stock.picking":("Inventory Transfer","dialog_shipment"),
            "account.move":("Invoice Details","dialog_invoice"),
            "res.company":("Trade Settings","dialog_company"),
        }
        if model not in names:
            raise AccessError(_("This form is outside the Exim workspace."))
        name,view=names[model]
        view_id=self.env.ref("exim_workspace_ui."+view).id
        return self._overlay({"type":"ir.actions.act_window","name":name,
                "res_model":model,"views":[[view_id,"form"]],"res_id":ident or False,
                "context":context if isinstance(context,dict) else {}})


class EximInvoiceWizard(models.TransientModel):
    _inherit = "sale.advance.payment.inv"

    def create_invoices(self):
        res=super().create_invoices()
        if self.env.context.get("exim_embedded_invoice"):
            # Leave the caller's Exim Sales Order mounted and reload its current status.
            return {"type":"ir.actions.act_window_close"}
        return res



class StockPicking(models.Model):
    _inherit = "stock.picking"

    exim_workspace_shipping = fields.Boolean(compute="_compute_exim_workspace_shipping",
        store=True, compute_sudo=True, groups=OPS)

    @api.depends("company_id", "picking_type_code", "sale_id.company_id", "sale_id.state", "sale_id.exim_finance_decision")
    def _compute_exim_workspace_shipping(self):
        for picking in self:
            order=picking.sale_id
            picking.exim_workspace_shipping=bool(picking.picking_type_code=="outgoing" and
                order.company_id==picking.company_id and order.state=="sale" and order.exim_finance_decision=="approved")

    def action_exim_ui_return(self):
        self.ensure_one()
        return self.env["exim.workspace.ui"]._open_from("actuals" if self.exim_milestone=="delivered" else "shipment",self.id)


class Lead(models.Model):
    _inherit = "crm.lead"

    exim_inquiry_source_note=fields.Char(string="Inquiry source",copy=False)
    exim_request_quantity=fields.Float(string="Requested volume",copy=False)
    exim_request_uom=fields.Many2one("uom.uom",string="Requested unit",copy=False)
    exim_preferred_term=fields.Char(string="Preferred trade term",copy=False)
    exim_request_route=fields.Char(string="Requested shipping route",copy=False)
    exim_availability_on=fields.Date(string="Requested availability date",copy=False)

    def action_new_quotation(self):
        result=super().action_new_quotation()
        if self.exim_is_buyer_inquiry and isinstance(result,dict) and isinstance(result.get("context"),dict):
            ctx=dict(result["context"])
            if self.exim_preferred_term:
                ctx.setdefault("default_exim_trade_term",self.exim_preferred_term)
            if self.exim_request_route:
                ctx.setdefault("default_exim_route",self.exim_request_route)
            result["context"]=ctx
        return result

    def action_exim_ui_return(self):
        self.ensure_one()
        return self.env["exim.workspace.ui"]._open_from("inquiry",self.id)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_exim_ui_return(self):
        self.ensure_one()
        self.check_access("read")
        return self.env["exim.workspace.ui"]._open_from("order" if self.state=="sale" else "quote",self.id)



class Invoice(models.Model):
    _inherit = "account.move"

    def action_exim_ui_return(self):
        self.ensure_one()
        self.check_access("read")
        return self.env["exim.workspace.ui"]._open_from("invoice" if self.state=="draft" else "payment",self.id)


class WorkspaceNavigation(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _open_from(self,page,ident):
        self._pick(page,ident,self._roles())
        return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen",
                "name":"EXIM TRADE SUITE","target":"current","params":{"page":page,"ident":ident}}
