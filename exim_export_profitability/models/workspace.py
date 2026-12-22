import hashlib
import json
import re
from decimal import Decimal, ROUND_HALF_UP, ROUND_CEILING, localcontext

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_workspace_ui.models.workspace import btn
from .calculator import (TERMS, MODES, UNITS, ORIGIN, EXTRAS, LOGISTICS, PAYMENTS, TAX_EXTRAS,
                         ENUMS, EstimateError, calculate, defaults, example)

PAGE = "export_profitability"
TITLE = "Export Costing & Profitability"


def field(key, label, unit="", kind="decimal", choices=None):
    return dict(key=key, label=label, unit=unit, kind=kind, choices=choices or [])


def numeric(items):
    return [field(k, label, unit) for k, label, unit in items]


def select(k, label):
    return field(k, label, kind="select", choices=ENUMS[k])


SECTIONS = [
    dict(number="01", title="Transaction assumptions", note="Indonesia-first costing. Local charges in IDR; quote in USD or IDR.", fields=[
        field("quantity","Order quantity","quantity"),select("unit","Unit"),
        field("price","Buyer price per unit","quote currency"),select("currency","Buyer currency"),
        field("fx","USD to IDR reference rate","IDR / USD"),field("fx_date","Valuation / FX date",kind="date"),
        field("fx_reference","FX evidence / source",kind="text"),select("incoterm","Incoterm"),
        field("evidence","Cost evidence reference",kind="text"),
    ]),
    dict(number="02", title="Indonesia-origin costs", note="Enter supplier quotations, packing, domestic transport and export handling.", fields=numeric(ORIGIN)),
    dict(number="03", title="International logistics", note="FCL = containers, LCL = CBM, Air = chargeable kg. A documented port quote overrides rate × units.", fields=[
        select("mode","Transport mode"),*numeric(LOGISTICS),
        field("origin_port","Origin port or place",kind="text"),field("destination_port","Destination port or place",kind="text"),
        field("freight_reference","Verified carrier / port quote reference",kind="text"),
    ]),
    dict(number="04", title="Tax, payments & down payments", note="Use reviewed non-recoverable cost assumptions only. Deposits affect cash exposure, not profit.", fields=[
        *numeric(PAYMENTS[:6]),select("provider","Payment provider"),*numeric(PAYMENTS[6:]),select("supplier_base_mode","Supplier advance basis"),
    ]),
    dict(number="05", title="Export compliance & extra costs", note="Enter reviewed duty assessment bases explicitly. Confirm applicability, HS classification, permits and charges before a binding quote.", fields=numeric(EXTRAS+TAX_EXTRAS)),
]


class WorkspaceExportProfitability(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _profit_roles(self):
        roles=self._roles()
        sales=roles["sales"]
        finance=roles["finance"] and self.env.company.sudo().exim_finance_user_id == self.env.user
        if not (sales or finance):
            raise AccessError(_("Only Exim Sales and assigned Finance may access export profitability."))
        return sales, finance

    def _profit_available(self):
        try:
            return any(self._profit_roles())
        except AccessError:
            return False

    def _profit_today(self):
        return fields.Date.context_today(self.with_context(tz="Asia/Jakarta"))

    def _profit_native_quote(self, ident):
        if type(ident) is not int or ident < 1:
            raise AccessError(_("Select an accessible quotation."))
        order=self._pick("quote",ident,self._roles())
        if order.company_id != self.env.company or order.state not in ("draft","sent"):
            raise AccessError(_("Only quotations in the current company can be selected."))
        return order

    def _profit_unit(self, name):
        u=(name or "").lower()
        return "kg" if u in ("kg","kilogram","kilograms") else "ton" if u in ("ton","tonne","tonnes","t") else "pcs" if u in ("unit","units","pcs","pieces") else "pack" if u=="pack" else "other"

    def _profit_quote_basis(self, order):
        # Normal record ACL checked via _pick first. Only scoped structured sheet metadata is read.
        o=order.sudo()
        rows=o.order_line.filtered(lambda ln:not ln.display_type and not ln.is_downpayment and ln.product_id)
        one=rows if len(rows)==1 else self.env["sale.order.line"]
        native_quantity=Decimal(str(one.product_uom_qty)) if one else Decimal(0)
        native_total=Decimal(str(o.currency_id.round(o.amount_untaxed)))
        price=(native_total/native_quantity).quantize(Decimal("0.0000000001"),rounding=ROUND_HALF_UP) if native_quantity>0 else Decimal(0)
        term=(o.exim_trade_term or "").strip().upper().split(" ")[0]
        saved=(o.exim_cost_sheet or {}).get("profitability")
        return dict(id=o.id,reference=o.name,currency=o.currency_id.name,quantity=str(native_quantity),price=format(price,"f"),unit=one.product_uom_id.name if one else "",
                    term=term if term in TERMS else "",raw_term=bool(term),amount=str(native_total),single=bool(one and native_quantity>0),
                    has_sheet=bool(o.exim_cost_sheet),pending=o.exim_review_status=="pending",
                    revision=hashlib.sha256(json.dumps([str(o.write_date),o.exim_cost_sheet,o.currency_id.name,str(native_quantity),str(native_total),term],sort_keys=True,default=str).encode()).hexdigest(),
                    saved=saved.get("inputs") if isinstance(saved,dict) and isinstance(saved.get("inputs"),dict) else None)

    @api.model
    def get_screen(self,page="desk",ident=None,term="",payer=""):
        if page != PAGE:
            result=super().get_screen(page,ident,term,payer)
            if self._profit_available():
                result["nav"].insert(1,{"key":PAGE,"label":TITLE})
                if page in ("quote","cost","approval") and type(ident) is int:
                    result["actions"].append(btn(TITLE,"screen:"+PAGE,True))
            return result
        sales,finance=self._profit_roles()
        result=super().get_screen("desk")
        result["nav"].insert(1,{"key":PAGE,"label":TITLE})
        today=self._profit_today()
        f=defaults(today)
        basis=None
        if ident:
            order=self._profit_native_quote(ident)
            basis=self._profit_quote_basis(order)
            if basis["saved"]:
                f=defaults(today)|{k:v for k,v in basis["saved"].items() if k in defaults(today)}
            elif basis["single"] and basis["currency"] in ("USD","IDR"):
                u=self._profit_unit(basis["unit"])
                f.update(quantity=basis["quantity"],price=basis["price"],currency=basis["currency"],unit=u,incoterm=basis["term"] or "FOB")
        quote_options=[{"id":o.id,"name":o.name,"currency":o.currency_id.name} for o in self._list("quotes")]
        result.update(page=PAGE,active=PAGE,ident=ident,title=TITLE,
                      subtitle="Estimate deal economics and cash exposure before the quotation is released.",
                      queue_view=False,detail=False,actions=[],metrics=[],main=[],side=[],queue=[],
                      profitability=dict(sections=SECTIONS,terms=TERMS,defaults=f,example=example(today),
                                         quotes=quote_options,quote=basis,can_apply=bool(sales),is_finance=bool(finance)))
        return result

    @api.model
    def profitability_preview(self, inputs):
        self._profit_roles()
        try:
            f,r=calculate(inputs,self._profit_today())
        except EstimateError as exc:
            raise UserError(str(exc)) from None
        def money(n,currency="IDR"):
            if n is None:return "N/A"
            return f"{currency} {n:,.0f}" if currency=="IDR" else f"{currency} {n:,.4f}".rstrip("0").rstrip(".")
        target_display="N/A"
        if r["target_price"] is not None:
            with localcontext() as ctx:
                ctx.prec=80
                rounded=r["target_price"].quantize(Decimal("1") if f["currency"]=="IDR" else Decimal("0.0001"),rounding=ROUND_CEILING)
                target_display=money(rounded,f["currency"])
        # All values are generated from the exact same server-side decimal calculation.
        out={
            "primary":[
                {"label":"Contract revenue","value":money(r["revenue"]),"detail":money(r["foreign_revenue"],f["currency"])+" commercial view","tone":""},
                {"label":"Seller cost ("+f["incoterm"]+")","value":money(r["seller_cost"]),"detail":money(r["unit_cost"])+" / "+f["unit"],"tone":""},
                {"label":"Freight + insurance","value":money(r["freight_insurance"]),"detail":"Seller allocation","tone":""},
                {"label":"Modeled net profit","value":money(r["profit"]),"detail":f"{r['margin']:.2f}% contribution margin","tone":"negative" if r["profit"]<0 else "positive"},
            ],
            "secondary":[
                {"label":"Target offer price / "+f["unit"],"value":target_display,"tone":""},
                {"label":"Supplier DP","value":money(r["supplier_dp"]),"tone":""},
                {"label":"Buyer DP","value":money(r["buyer_dp"]),"tone":""},
                {"label":"Required buyer DP","value":money(r["required_buyer_dp"]),"tone":""},
                {"label":"Net cash exposure","value":money(r["cash_exposure"]),"tone":"negative" if r["cash_exposure"]>0 else "positive"},
                {"label":"Break-even quantity","value":f"{r['break_even']:,} {f['unit']}" if r["break_even"] is not None else "N/A","tone":""},
            ],
            "rows":[{"key":row["code"],"label":row["label"],"amount":money(row["amount"]),"party":row["party"].title(),"behavior":row["behavior"].title()} for row in r["rows"] if row["amount"] or row["code"]=="cogs"],
            "freight":money(r["freight_calculated"]),
            "guide":TERMS[f["incoterm"]],
            "cash_note":"Positive exposure is cash to fund before production. Advance basis = "+f["supplier_base_mode"]+". Break-even assumes entered non-fixed costs scale linearly; container and freight step costs require a new scenario.",
            "target_note":"Target infeasible with the entered revenue-linked fees and margin." if r["target_price"] is None else "Target price holds entered duty bases and other non-revenue-linked charges constant. Recalculate if they change.",
        }
        return out

    @api.model
    def profitability_stored_fx(self, on):
        self._profit_roles()
        try:
            day=fields.Date.to_date(on)
            if not day or day>self._profit_today():raise ValueError()
        except (ValueError,TypeError):raise UserError(_("Select a valid historical valuation date.")) from None
        Cur=self.env["res.currency"].sudo().with_context(active_test=False)
        usd=Cur.search([("name","=","USD")],limit=1)
        idr=Cur.search([("name","=","IDR")],limit=1)
        a,ad=self._rate_on(usd,day) if usd else (None,None)
        b,bd=self._rate_on(idr,day) if idr else (None,None)
        if not a or not b or not ad or not bd:
            raise UserError(_("No recorded Odoo USD/IDR rate is available. Enter a manual dated reference."))
        rate=(Decimal(str(b))/Decimal(str(a))).quantize(Decimal("0.0000000001")).normalize()
        if not Decimal(0)<rate<=Decimal("1000000"):raise UserError(_("Recorded rate is outside supported range."))
        stamp=min(ad,bd);note=f"Recorded Odoo rate ({stamp}); not a live FX feed."
        if (day-stamp).days>7:note+=" Older than 7 days."
        return dict(rate=format(rate,"f"),reference=note)

    @api.model
    def profitability_apply(self, ident, revision, inputs, replace=False):
        sales,_finance=self._profit_roles()
        if not sales:raise AccessError(_("Only Sales can apply an estimate to a quotation."))
        order=self._profit_native_quote(ident)
        order._exim_check_cost_editable()
        order._exim_lock()
        order._exim_check_cost_editable()
        basis=self._profit_quote_basis(order)
        if revision!=basis["revision"]:raise UserError(_("Quotation or cost sheet changed. Reopen it before applying."))
        if basis["has_sheet"] and replace is not True:raise UserError(_("Explicitly confirm replacing the existing cost sheet."))
        try:
            f,r=calculate(inputs,self._profit_today())
        except EstimateError as exc:raise UserError(str(exc)) from None
        if not basis["single"] or f["currency"]!=basis["currency"] or Decimal(f["quantity"])!=Decimal(basis["quantity"]):
            raise UserError(_("Select a single-line quotation and use its actual quantity and currency."))
        if not order.currency_id.is_zero(float(r["foreign_revenue"]-Decimal(basis["amount"]))):
            raise UserError(_("Buyer price must match the quotation untaxed total. Revise the quotation first."))
        if f["unit"]!=self._profit_unit(basis["unit"]):
            raise UserError(_("The estimate unit must match the native quotation unit."))
        if basis["raw_term"] and not basis["term"]:
            raise UserError(_("The quotation has an unsupported trade term. Revise it before applying."))
        if basis["term"] and basis["term"]!=f["incoterm"]:
            raise UserError(_("Incoterm differs from the quotation. Revise the quotation or use its trade term."))
        if not f["evidence"] or (f["currency"]=="USD" and not f["fx_reference"]):
            raise UserError(_("Enter the cost evidence and dated FX reference before applying."))
        # No payment posting or Finance approval. Use the existing protected cost-sheet format.
        rate=(Decimal(1)/Decimal(f["fx"])) if f["currency"]=="USD" else Decimal(1)
        rows=[]
        for comp in r["rows"]:
            if not comp["amount"] and comp["code"]!="cogs":continue
            reference=f["freight_reference"] if comp["code"]=="freight" and Decimal(f["verified_freight"])>0 else f["evidence"]
            rows.append(dict(code=comp["label"],amount_text=format(comp["amount"],"f"),source_currency="IDR",
                             stage=comp["stage"],party=comp["party"],behavior=comp["behavior"],
                             evidence_reference=reference,evidence_type="estimated",expires_on=None,
                             fx_rate_text=format(rate,"f") if f["currency"]=="USD" else "",
                             fx_reference=f["fx_reference"] if f["currency"]=="USD" else "",
                             fx_effective_on=f["fx_date"] if f["currency"]=="USD" else None))
        sheet=dict(version=1,currency=basis["currency"],valuation_on=f["fx_date"],rows=rows,
                   profitability={"version":1,"inputs":f})
        results=order._exim_calculate_sheet(sheet)
        if not order.currency_id.is_zero(float(results["seller_cost"]-r["seller_cost"]*rate)):
            raise UserError(_("Structured costs did not reconcile. No changes applied."))
        vals={"exim_cost_sheet":sheet,"exim_costs_complete":False}
        if not order.exim_trade_term:vals["exim_trade_term"]=f["incoterm"]
        order.sudo().write(vals)
        return {"id":order.id,"reference":order.name}
