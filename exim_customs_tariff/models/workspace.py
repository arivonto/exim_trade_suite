from odoo import _, api, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld
from .tariff import BUY, _finance

PAGE, DETAIL = "customs_tariff", "tariff_case"


class TariffWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _tariff_roles(self):
        return (_finance(self.env, self.env.company),
                self.env.user.has_group("base.group_user") and self.env.user.has_group(BUY))

    def _tariff_case(self, ident):
        if type(ident) is not int or ident < 1:
            raise AccessError(_("Select a customs estimate in the active company."))
        case = self.env["exim.customs.tariff.estimate"].search(
            [("company_id","=",self.env.company.id),("id","=",ident)], limit=1)
        if not case:
            raise AccessError(_("The customs estimate is unavailable in the active company."))
        return case

    def _tariff_rows(self, domain):
        return self.env["exim.customs.tariff.estimate"].search(
            [("company_id","=",self.env.company.id)] + domain, limit=60)

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        finance, buy = self._tariff_roles()
        if page not in (PAGE, DETAIL):
            result = super().get_screen(page, ident, term, payer)
            if finance or buy:
                result["nav"].append({"key": PAGE, "label": "Customs & Tariff"})
            if page == "import_case" and (finance or buy):
                imported = self._import_case(ident)
                approved_rows = self._tariff_rows([("purchase_id","=",imported.purchase_id.id)])
                links = [btn(row.name, f"ct_open:{row.id}", True) for row in approved_rows[:10]]
                if finance:
                    links.append(btn("New Tariff Estimate", "ct_new_import", True))
                if links:
                    result["main"].append(block("Customs & Tariff Estimates",
                        text="Reviewed Indonesian customs assumptions remain separate from native landed costs.", actions=links))
            return result
        if not (finance or buy):
            raise AccessError(_("Customs & Tariff requires assigned Finance or Purchasing access."))
        result = super().get_screen("desk")
        result["nav"].append({"key": PAGE, "label": "Customs & Tariff"})
        result.update(page=page, ident=ident, active=PAGE, title="Customs & Tariff",
                      subtitle="Internal Indonesian import-for-use estimates; no official filing or posting.",
                      detail=page==DETAIL, queue_view=page==PAGE, actions=[], queue=[], metrics=[], main=[], side=[], ref="")
        if page == PAGE:
            domain = ["|",("name","ilike",str(term)[:80]),("purchase_id.name","ilike",str(term)[:80])] if term else []
            result["queue"] = [dict(id=row.id,target=DETAIL,ref=row.name,partner=row.approved_supplier_name or row.supplier_id.display_name,
                                  status=("Fictional " if row.fictional else "")+row.state.title(),
                                  owner="Finance",next="Open estimate",date=str(row.write_date.date()))
                                  for row in self._tariff_rows(domain)]
            result["queue_party_label"] = "Estimate / Supplier"
            if finance:
                result["actions"] = [btn("New Estimate","ct_new"),btn("BTKI Tariff Rules","ct_rules",True),
                                     btn("Fiscal NDPBM Rates","ct_rates",True)]
            return result
        row = self._tariff_case(ident)
        result.update(ref=row.name, title="Customs Estimate")
        if finance and row.state=="draft":
            result["actions"] = [btn("Approve Estimate","ct_approve"),btn("Edit Estimate","ct_edit",True)]
            try:
                values = row._calculate()
            except (ValidationError, UserError) as err:
                result["main"].append(block("Review required", warning=str(err)))
                return result
        else:
            values = {key:row[key] for key in ("cif_idr","duty_idr","ppn_idr","ppnbm_idr","pph22_idr",
                       "recoverable_idr","cash_idr","landed_idr","unit_idr","estimate_hs","fictional")}
        if finance and row.state == "approved":
            result["actions"] = [btn("Print Worksheet","ct_print",True)]
        money = lambda val:self._amount("IDR",val)
        if values["fictional"]:
            result["subtitle"] = "Fictional training estimates. Do not use these rates for live shipments."
        result["metrics"] = [
            ["Cash Requirement",money(values["cash_idr"]),"Includes gross import taxes"],
            ["Estimated Landed Cost",money(values["landed_idr"]),"Excludes explicitly recoverable amounts"],
            ["Estimated Unit Cost",money(values["unit_idr"]),row.approved_uom_name or row.uom_id.name],
        ]
        result["main"].append(block("Customs Estimate Breakdown", heads=["Item","IDR"], rows=[
            ["Customs CIF",money(values["cif_idr"])],["Bea Masuk",money(values["duty_idr"])],
            ["Other duties / excise",money(row.additional_duty+row.excise)],["PPN",money(values["ppn_idr"])],
            ["PPnBM",money(values["ppnbm_idr"])],["PPh 22",money(values["pph22_idr"])],
            ["Other landed costs",money(row.other_landed)],["Potentially recoverable",money(values["recoverable_idr"])],
        ], text="Amounts and recoverability are manually reviewed assumptions, not legal or accounting determinations."))
        result["side"].append(block("Estimate Basis",pairs=[fld("PO",row.purchase_id.name),fld("Commodity",row.approved_product_name or row.product_id.display_name),
            fld("BTKI HS",values["estimate_hs"]),fld("Origin",row.origin_id.name),fld("Assessment date",row.assessed_on),
            fld("Quantity",row.quantity),fld("Transaction currency",row.currency_id.name),fld("State",row.state.title())]))
        if finance:
            actual = row._actual_native()
            result["side"].append(block("Native Landed Cost Comparison",pairs=[
                fld("Estimated landed cost",money(values["landed_idr"])),
                fld("Native allocated valuation",money(actual) if actual is not None else "Pending / not unambiguous"),
                fld("Actual minus estimate",money(actual-values["landed_idr"]) if actual is not None else "Not available")],
                text="Comparison only. No posting or tax adjustment; non-comparable receipts, returns, currencies or allocations remain pending."))
        if row.state=="approved":
            matches=self._tariff_rows([("id","!=",row.id),("state","=","approved"),("comparison_key","=",row.comparison_key),("estimate_hs","=",row.estimate_hs),("assessed_on","=",row.assessed_on),("fictional","=",row.fictional)])
            result["main"].append(block("Supplier Comparison",heads=["Supplier","Purchase order","Assessed on","Landed / unit"],
                 rows=[[rec.approved_supplier_name,rec.purchase_id.name,str(rec.assessed_on),money(rec.unit_idr)]
                       for rec in (row | matches).sorted(lambda rec:rec.unit_idr)],
                 text="Same company, commodity, HS, assessment date, unit, quantity and transaction currency, using only records you can access."))
        return result

    @api.model
    def run_step(self, page, ident, key, data=None):
        finance,buy=self._tariff_roles()
        if key.startswith("ct_open:") and page=="import_case" and (finance or buy):
            try:
                case=self._tariff_case(int(key.split(":",1)[1]))
            except ValueError:
                raise AccessError(_("Invalid customs estimate reference.")) from None
            imported=self._import_case(ident)
            if case.purchase_id!=imported.purchase_id:
                raise AccessError(_("This estimate does not belong to the selected import case."))
            return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen","params":{"page":DETAIL,"ident":case.id}}
        allowed={"ct_new","ct_new_import","ct_edit","ct_approve","ct_print","ct_rules","ct_rates"}
        if key not in allowed:
            return super().run_step(page,ident,key,data)
        if not finance:
            raise AccessError(_("Only the assigned Finance reviewer may change customs data."))
        if key in ("ct_edit","ct_approve","ct_print") and page==DETAIL:
            case=self._tariff_case(ident)
            if key=="ct_approve":
                return case.action_approve()
            if key=="ct_print":
                return case.action_print_worksheet()
            return self._tariff_form("exim.customs.tariff.estimate","estimate_form",case.id)
        if key=="ct_new" and page==PAGE:
            return self._tariff_form("exim.customs.tariff.estimate","estimate_form")
        if key=="ct_new_import" and page=="import_case":
            imported=self._import_case(ident)
            po=imported.purchase_id
            normal=po.order_line.filtered(lambda ln:ln.product_id and not ln.display_type and not ln.is_downpayment)
            return self._tariff_form("exim.customs.tariff.estimate","estimate_form",context={
                "default_purchase_id":po.id,"default_currency_id":po.currency_id.id,
                **({"default_purchase_line_id":normal.id,"default_quantity":normal.product_qty,
                    "default_origin_id":po.partner_id.country_id.id} if len(normal)==1 else {})})
        if key in ("ct_rules","ct_rates") and page==PAGE:
            model, prefix=("exim.customs.tariff.rule","rule") if key=="ct_rules" else ("exim.customs.fx","fx")
            return self._overlay({"type":"ir.actions.act_window","name":_("BTKI Tariff Rules") if key=="ct_rules" else _("Fiscal NDPBM Rates"),
                                  "res_model":model,"views":[[self.env.ref(f"exim_customs_tariff.{prefix}_list").id,"list"],
                                                              [self.env.ref(f"exim_customs_tariff.{prefix}_form").id,"form"]]})
        raise AccessError(_("This customs action is unavailable from the selected page."))

    def _tariff_form(self, model, xml_id, ident=False, context=None):
        return self._overlay({"type":"ir.actions.act_window","name":_("Customs Estimate"),"res_model":model,
             "res_id":ident,"views":[[self.env.ref(f"exim_customs_tariff.{xml_id}").id,"form"]],
             "context":{**(context or {}),"default_company_id":self.env.company.id}})
