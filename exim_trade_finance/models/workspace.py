from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld

PAGE, DETAIL = "trade_finance", "trade_finance_case"
SALE_PAGES = ("quote", "cost", "approval", "order", "complete", "margin_case")
IMPORT_PAGES = ("import_case", "import_resale_case")


class TradeFinanceWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _tf_allowed(self):
        return self._roles()["billing"] and self.env.company.sudo().exim_finance_user_id.id == self.env.uid

    def _tf_model(self):
        return self.env["exim.trade.finance"]

    def _tf_domain(self):
        return [("company_id", "=", self.env.company.id)]

    def _tf_record(self, ident):
        if not self._tf_allowed() or type(ident) is not int or ident < 1:
            raise AccessError(_("Select a trade finance file in the active company."))
        record = self._tf_model().search(self._tf_domain() + [("id", "=", ident)], limit=1)
        if not record:
            raise AccessError(_("This trade finance file is unavailable."))
        return record

    def _tf_order_context(self, page, ident):
        """Resolve the workspace's native company-scoped case, never an arbitrary linked ID."""
        if type(ident) is not int or ident < 1:
            return {}
        if page in SALE_PAGES:
            order = self.env["sale.order"].search([("id", "=", ident), ("company_id", "=", self.env.company.id)], limit=1)
            if order:
                return {"direction": "export", "sale_id": order.id, "partner_id": order.partner_id.commercial_partner_id.id,
                        "currency_id": order.currency_id.id}
        if page in IMPORT_PAGES:
            case = self.env["exim.import.case"].search([("id", "=", ident), ("company_id", "=", self.env.company.id)], limit=1)
            if case:
                order = case.sudo().purchase_id
                if order.company_id == self.env.company:
                    return {"direction": "import", "purchase_id": order.id, "partner_id": order.partner_id.commercial_partner_id.id,
                            "currency_id": order.currency_id.id}
        return {}

    def _tf_status(self, rec):
        label = dict(rec._fields["state"]._description_selection(self.env)).get(rec.state, rec.state)
        if rec.evidence_needs_review:
            return "Review accounting evidence"
        if rec.state == "issued" and rec.expiry_date:
            today = fields.Date.context_today(rec)
            if rec.expiry_date < today:
                return "Expired — review"
            if rec.expiry_date <= today + timedelta(days=14):
                return "Expiring soon"
        return label

    def _tf_title(self, rec):
        if rec.instrument == "skbdn":
            return "Domestic Purchase SKBDN" if rec.direction == "import" else "Domestic Sale SKBDN"
        return f"{rec.direction.title()} LC"

    def _tf_money(self, currency, amount):
        return f"{currency.name} {amount:,.{currency.decimal_places}f}"

    def _tf_connected(self, res, page, ident):
        context = self._tf_order_context(page, ident)
        if not context:
            return
        key = "sale_id" if context["direction"] == "export" else "purchase_id"
        files = self._tf_model().search(self._tf_domain() + [(key, "=", context[key])], limit=11)
        rows = []
        for r in files[:10]:
            money = lambda v: self._tf_money(r.currency_id, v)
            rows.append([r.name, r.instrument.upper(), self._tf_status(r), money(r.amount), money(r.remaining_amount),
                         self._tf_money(r.company_id.currency_id, sum(r.charge_ids.mapped("company_amount")))])
        res["main"].append(block("Trade Finance / LC", heads=["Reference","Instrument","Status","Face value","Unutilized","Recorded bank fees"],
                        rows=rows, text="Linked documentary credit files. Recorded bank fees are shown in company currency to reconcile with actual costs; do not deduct fees twice.",
                        actions=[btn("View Trade Finance", "tf_related", True), btn("New Linked LC / SKBDN", "tf_new_linked")]))
        if len(files) > 10:
            res["main"][-1]["warning"] = "More linked files exist; open Trade Finance to search."

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        allowed = self._tf_allowed()
        if page not in (PAGE, DETAIL):
            result = super().get_screen(page, ident, term, payer)
            if allowed:
                if not any(n["key"] == PAGE for n in result["nav"]):
                    result["nav"].append({"key": PAGE, "label": "Trade Finance"})
                if page in SALE_PAGES + IMPORT_PAGES:
                    self._tf_connected(result, page, ident)
            return result
        if not allowed:
            raise AccessError(_("Assigned Finance reviewer with Billing access is required."))
        base = super().get_screen("desk")
        if not any(n["key"] == PAGE for n in base["nav"]):
            base["nav"].append({"key": PAGE, "label": "Trade Finance"})
        base.update(page=page, ident=ident, active=PAGE, title="Trade Finance",
                    subtitle="Import and export letters of credit, domestic SKBDN and banking evidence.",
                    actions=[], queue=[], queue_view=False, metrics=[], main=[], side=[], detail=True, ref="")
        if page == PAGE:
            domain = self._tf_domain()
            if isinstance(term, str) and term.strip():
                text = term.strip()[:80]
                domain += ["|", "|", ("name", "ilike", text), ("partner_id.name", "ilike", text), ("bank_reference", "ilike", text)]
            records = self._tf_model().search(domain, limit=61, order="write_date desc,id desc")
            tod = fields.Date.context_today(self)
            base["metrics"] = [
                ["Open instruments", self._tf_model().search_count(self._tf_domain() + [("state","not in",["closed","cancelled"])]), "LC and SKBDN"],
                ["Issued", self._tf_model().search_count(self._tf_domain() + [("state","=","issued")]), "Recorded bank issuance"],
                ["Expiring / expired", self._tf_model().search_count(self._tf_domain() + [("state","=","issued"),("expiry_date","<=",tod+timedelta(days=14))]), "Review bank deadlines"],
            ]
            base.update(queue=[dict(id=r.id,target=DETAIL,ref=r.name,partner=r.partner_id.display_name,
                       status=self._tf_status(r), owner="Finance",next=f"{self._tf_title(r)} · View file",
                       date=str(r.write_date.date())) for r in records[:60]],
                       queue_view=True,detail=False,queue_party_label="Instrument / Counterparty",
                       actions=[btn("New LC / SKBDN","tf_new")])
            if len(records)>60:
                base["subtitle"] += " Search to narrow the first 60 files."
            return base
        rec = self._tf_record(ident)
        money = lambda num: self._tf_money(rec.currency_id,num)
        base["ref"] = rec.name
        base["title"] = self._tf_title(rec)
        base["actions"] = [btn("Manage Instrument","tf_edit"),btn("All Trade Finance","screen:trade_finance",True)]
        base["metrics"] = [
            ["Face Value",money(rec.amount),"Recorded instrument value"],
            ["Utilized",money(rec.drawn_amount),"Confirmed drawings"],
            ["Unutilized",money(rec.remaining_amount),"Remaining instrument value"],
        ]
        order = (rec.sale_id if rec.direction == "export" else rec.purchase_id).sudo()
        pickings = order.picking_ids.filtered(lambda p:p.company_id==rec.company_id) if order else self.env["stock.picking"]
        base["main"] = [
            block("Instrument & Bank",pairs=[fld("Category",rec.instrument.upper()),fld("Direction",self._tf_title(rec)),
                  fld("Counterparty",rec.partner_id.display_name),fld("Bank",rec.bank_id.display_name),fld("Bank reference",rec.bank_reference),
                  fld("Issue date",rec.issue_date),fld("Expiry date",rec.expiry_date),fld("Latest shipment",rec.latest_shipment_date),
                  fld("Linked order",order.name),fld("Shipments / receipts",", ".join(pickings.mapped("name")))],
                  pill=self._tf_status(rec),text=rec.note or ""),
            block("Linked Shipments / Receipts",heads=["Reference","Transfer status"],
                  rows=[[p.name,dict(p._fields["state"]._description_selection(self.env)).get(p.state,p.state)] for p in pickings],
                  text="Native inventory transfers for the linked commercial order. Open the Operations workspace for shipment-document handling."),
            block("Document Checklist",heads=["Required document","Evidence reference","Status"],
                  rows=[[d.name,d.reference or "—",d.state.replace("_"," ").title()] for d in rec.document_ids],
                  text="Review requirements against the bank's received instrument and amendments; the bank determines acceptance."),
            block("Drawings / Utilization",heads=["Reference","Date","Amount","Invoice / bill","Drawing status","Accounting payment"],
                  rows=[[d.reference,str(d.date),money(d.amount),d.move_id.display_name or "—",d.state.title(),
                         dict(d.move_id._fields["payment_state"]._description_selection(self.env)).get(d.move_id.payment_state,"—") if d.move_id else "Not linked"] for d in rec.drawing_ids],
                  text="Confirmed drawings reduce available value; a drawing is not proof of bank settlement."),
            block("Bank Charges & FX",heads=["Reference","Date","Fee","Company currency","Accounting reference"],
                  rows=[[c.reference,str(c.date),self._tf_money(c.currency_id,c.amount),
                         self._tf_money(rec.company_id.currency_id,c.company_amount),c.move_id.display_name or "—"] for c in rec.charge_ids],
                  text="Recorded fees use Odoo's dated rate. Reconcile against native journals and actual margin costs; no automatic posting or duplicate deductions."),
        ]
        base["side"] = [block("Finance Review",pill=self._tf_status(rec),
             pairs=[fld("Checklist reviewed",f"{len(rec.document_ids.filtered(lambda d:d.state=='reviewed'))} / {len(rec.document_ids)}"),
                    fld("Bank settlement","Verify with bank statement and native Odoo invoice payment")],
             text="Use Manage Instrument to record real bank events and controlled amendments."),
             block("Accounting & Safety",text="Internal trade finance tracking only. No bank API, bank issuance, funds transfer, or automated legal compliance decision.")]
        return base

    @api.model
    def run_step(self, page, ident, key, data=None):
        if key not in ("tf_new","tf_edit","tf_new_linked","tf_related"):
            return super().run_step(page, ident, key, data)
        if not self._tf_allowed():
            raise AccessError(_("Assigned Finance reviewer required."))
        if key == "tf_related":
            defaults = self._tf_order_context(page, ident)
            if not defaults:
                raise AccessError(_("Linked trade case unavailable."))
            link = "sale_id" if defaults["direction"]=="export" else "purchase_id"
            records=self._tf_model().search(self._tf_domain()+[(link,"=",defaults[link])], limit=2)
            return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen",
                    "params":{"page":DETAIL if len(records)==1 else PAGE,"ident":records.id if len(records)==1 else None}}
        ctx = {"default_company_id":self.env.company.id}
        rec = self._tf_model()
        if key == "tf_edit":
            rec = self._tf_record(ident)
        elif key == "tf_new_linked":
            values = self._tf_order_context(page,ident)
            if not values:
                raise AccessError(_("Linked trade case unavailable."))
            ctx.update({"default_"+k:v for k,v in values.items()})
        return self._overlay({"type":"ir.actions.act_window","name":"Trade Finance Instrument",
                              "res_model":"exim.trade.finance","views":[[self.env.ref("exim_trade_finance.finance_form").id,"form"]],
                              "res_id":rec.id or False,"target":"new","context":ctx})
