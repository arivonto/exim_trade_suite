import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.binary import BinaryBytes
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld
from odoo.addons.exim_trade_documents.models.trade_documents import CORE_KINDS

LIST,CASE="customs_list","customs_case"
REVIEW="exim_customs_readiness.group_customs_reviewer"
EVIDENCE="customs_evidence"


class CustomsHandoff(models.Model):
    _name="exim.customs.handoff"
    _description="Exim internal customs handoff and review log"

    picking_id=fields.Many2one("stock.picking",required=True,index=True,ondelete="restrict")
    company_id=fields.Many2one(related="picking_id.company_id",store=True,index=True)
    hs_reference=fields.Char(required=True)
    broker_id=fields.Many2one("res.partner",required=True,ondelete="restrict")
    broker_instruction=fields.Char()
    prepared_by=fields.Many2one("res.users",required=True,readonly=True)
    prepared_at=fields.Datetime(required=True,readonly=True)
    review_log=fields.Json(default=lambda self:[],readonly=True,copy=False)
    _one_per_transfer=models.Constraint("unique(picking_id)","Only one active handoff is allowed per shipment.")

    @api.model
    def _doc_map(self,picking,lock=False):
        docs=self.env["exim.trade.document"].search([("picking_id","=",picking.id),
                                                   ("company_id","=",self.env.company.id)])
        if lock and docs:
            docs.sorted("id").lock_for_update()
            docs.invalidate_recordset(["current_version_id"])
            docs.current_version_id.invalidate_recordset(["reviewed_at"])
        return {doc.kind:doc for doc in docs}

    @api.model
    def _input_state(self,picking,handoff,docs):
        missing=[]
        if not handoff:
            missing.append("HS reference and broker details")
        for code,name in CORE_KINDS:
            current=docs.get(code) and docs[code].current_version_id
            if not current or not current.reviewed_at:
                missing.append(name)
        proof=(docs.get(EVIDENCE) and docs[EVIDENCE].current_version_id) or self.env["exim.trade.document.version"]
        versions={code:docs[code].current_version_id.id for code,_label in CORE_KINDS if docs.get(code)}
        versions[EVIDENCE]=proof.id
        events=handoff.review_log or [] if handoff else []
        last=next((e for e in reversed(events) if e.get("event")=="external_confirmation"),{})
        if last:
            status="Review Required · Documents Changed" if missing or not proof.reviewed_at or last["versions"]!=versions else "External Confirmation Recorded"
        else:
            status="Not Ready" if missing else "Ready for Internal Handoff"
        return missing,proof,versions,last,status

    def _build_handoff_text(self,docs):
        self.ensure_one()
        missing,_proof,_versions,last,status=self._input_state(self.picking_id,self,docs)
        items=[f"{name}: "+(f"v{docs[code].current_version_id.number} reviewed"
                 if code in docs and docs[code].current_version_id.reviewed_at else "Missing or unreviewed")
               for code,name in CORE_KINDS]
        return "\n".join(["EXIM INTERNAL HANDOFF - NOT A CUSTOMS FILING",
            f"Shipment: {self.picking_id.name}",f"HS reference supplied by Operations: {self.hs_reference}",
            f"Broker: {self.broker_id.name}",f"Internal note: {self.broker_instruction or '—'}",
            f"Local status: {status}",*items,
            f"Open checklist items: {', '.join(missing) or 'None'}",
            f"External reference recorded manually: {last.get('reference','—')}",
            "This file was not sent to any external party and does not prove official clearance."])


class CustomsWorkspace(models.AbstractModel):
    _inherit="exim.workspace.ui"

    @api.model
    def get_screen(self,page="desk",ident=None,term="",payer=""):
        roles=self._roles()
        if page not in (LIST,CASE):
            result=super().get_screen(page,ident,term,payer)
            if roles["ops"]:
                result["nav"].append({"key":LIST,"label":"Customs Readiness"})
                if page in ("shipment","actuals","td_shipment","freight_case"):
                    result["actions"].append(btn("Customs Readiness","screen:customs_case",True))
            return result
        if not roles["ops"]:
            raise AccessError(_("Customs Readiness is for Operations."))
        result=super().get_screen("shipping")
        result["nav"].append({"key":LIST,"label":"Customs Readiness"})
        result.update(page=page,ident=ident,active=LIST,owner_scoped=True,actions=[],metrics=[])
        model=self.env["exim.customs.handoff"]
        if page==LIST:
            picks=self._list("shipping",str(term or "")[:80])
            cases=model.search([("picking_id","in",picks.ids),("company_id","=",self.env.company.id)])
            by_pick={c.picking_id.id:c for c in cases}
            rows=[]
            for p in picks:
                docs=model._doc_map(p)
                status=model._input_state(p,by_pick.get(p.id),docs)[-1]
                rows.append({"target":CASE,"id":p.id,"ref":p.name,"partner":p.partner_id.display_name,
                    "status":status,"owner":"Operations","next":"Open Customs Handoff",
                    "date":str(p.write_date.date()) if p.write_date else ""})
            result.update(title="Customs Readiness",subtitle="Internal readiness by shipment. Nothing is filed or sent externally.",queue=rows)
            return result
        p=self._pick("shipment",ident,roles)
        case=model.search([("picking_id","=",p.id),("company_id","=",self.env.company.id)],limit=1)
        docs=model._doc_map(p)
        missing,proof,_versions,last,status=model._input_state(p,case,docs)
        actions=[btn("Edit Handoff Details","cu_edit")] if not last else []
        if case:
            actions.append(btn("Download Internal Handoff","cu_export",True))
        if EVIDENCE not in docs:
            actions.append(btn("Add Customs Evidence Item","cu_evidence",True))
        if (self.env.user.has_group(REVIEW) and case and case.prepared_by!=self.env.user
            and not missing and proof.reviewed_at and status!="External Confirmation Recorded"):
            actions.append(btn("Record External Confirmation","cu_confirm"))
        main=[block("Broker Handoff",pairs=[fld("Shipment",p.name),fld("Reference supplied by Operations",case.hs_reference),
                     fld("Broker / PPJK",case.broker_id.name),fld("Prepared by",case.prepared_by.name)],
                     text=case.broker_instruction or "Internal preparation only. The reference is not validated or classified by Exim."),
              block("Shipment Checklist",heads=["Checklist item","Current status"],
                    rows=[[name,docs[code]._status_label() if code in docs else "Not Started"] for code,name in CORE_KINDS]+
                         [["Customs Evidence",docs[EVIDENCE]._status_label() if EVIDENCE in docs else "Not Started"]])]
        if case.review_log:
            main.append(block("Review History",heads=["Event","Recorded by","UTC","Reference"],
                rows=[[row.get("event","").replace("_"," ").title(),row.get("actor",""),row.get("at",""),row.get("reference","")]
                    for row in reversed(case.review_log[-30:])]))
        result.update(title="Customs Workspace",ref=p.name,
            subtitle="Build a broker handoff, then have a separate reviewer record verified external evidence.",
            queue_view=False,queue=[],detail=True,actions=[
                btn("All Customs Shipments","screen:customs_list",True),
                btn("Open Trade Documents","screen:td_shipment",True)],
            main=main,side=[block("Readiness",pill=status,actions=actions,pairs=[
                fld("External reference",last.get("reference")),fld("Recorded reviewer",last.get("actor")),
                fld("Current evidence",proof.filename)],
                warning="Still needed: " + ", ".join(missing) if missing else "",
                text="A recorded external confirmation is an internal evidence record, not official clearance.")])
        return result

    @api.model
    def run_step(self,page,ident,key,data=None):
        if page!=CASE:
            return super().run_step(page,ident,key,data)
        p=self._pick("shipment",ident,self._roles())
        p._check_exim_operator()
        model=self.env["exim.customs.handoff"]
        case=model.search([("picking_id","=",p.id),("company_id","=",self.env.company.id)],limit=1)
        attrs={"picking_id":p.id}
        if key=="cu_edit":
            attrs.update(mode="prepare",hs_reference=case.hs_reference,broker_id=case.broker_id.id,
                         broker_instruction=case.broker_instruction)
            title="Prepare Broker Handoff"
        elif key=="cu_evidence":
            p.lock_for_update()
            p._check_exim_operator()
            doc_model=self.env["exim.trade.document"]
            if not doc_model.search_count([("picking_id","=",p.id),("kind","=",EVIDENCE)]):
                doc_model.sudo().create({"picking_id":p.id,"kind":EVIDENCE,"owner_id":self.env.uid,"required_item":False})
            return True
        elif key=="cu_confirm":
            if not self.env.user.has_group(REVIEW):
                raise AccessError(_("An Exim Customs Reviewer is required."))
            attrs.update(mode="confirm"); title="Record External Confirmation"
        elif key=="cu_export" and case:
            packet=case._build_handoff_text(model._doc_map(p))
            name=f"Exim-Internal-Handoff-{re.sub(r'[^A-Za-z0-9_-]','-',p.name)}.txt"
            return self._open_customs_wizard({**attrs,"mode":"export","packet":BinaryBytes(packet.encode(),filename=name),
                                              "filename":name},"Internal Handoff")
        else:
            raise AccessError(_("This customs action is not available."))
        return self._open_customs_wizard(attrs,title)

    def _open_customs_wizard(self,attrs,title):
        wizard=self.env["exim.customs.wizard"].create(attrs)
        return self._overlay({"type":"ir.actions.act_window","name":title,"res_model":wizard._name,"res_id":wizard.id,
            "views":[[self.env.ref("exim_customs_readiness.customs_wizard_form").id,"form"]]})


class CustomsWizard(models.TransientModel):
    _name="exim.customs.wizard"
    _description="Prepare or review an internal Exim customs handoff"

    picking_id=fields.Many2one("stock.picking",required=True,readonly=True,ondelete="cascade")
    company_id=fields.Many2one(related="picking_id.company_id")
    mode=fields.Selection([("prepare","Prepare Handoff"),("confirm","External Confirmation"),("export","Internal Handoff")],required=True)
    hs_reference=fields.Char()
    broker_id=fields.Many2one("res.partner")
    broker_instruction=fields.Char()
    external_reference=fields.Char()
    packet=fields.Binary(attachment=False,readonly=True)
    filename=fields.Char(readonly=True)

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        env=self.env
        work=env["exim.workspace.ui"]
        p=work._pick("shipment",self.picking_id.id,work._roles())
        p._check_exim_operator()
        p.lock_for_update()
        p.invalidate_recordset()
        p=work._pick("shipment",p.id,work._roles())
        p._check_exim_operator()
        model=env["exim.customs.handoff"]
        case=model.search([("picking_id","=",p.id),("company_id","=",env.company.id)],limit=1)
        ts=fields.Datetime.now()
        stamp={"actor":env.user.name,"at":fields.Datetime.to_string(ts)}
        if self.mode=="prepare":
            if case and any(row.get("event")=="external_confirmation" for row in (case.review_log or [])):
                raise UserError(_("The handoff is locked after recording external evidence."))
            hs=(self.hs_reference or "").strip()
            if not re.fullmatch(r"[0-9][0-9. /-]{3,29}",hs) or not 4<=len(re.findall(r"[0-9]",hs))<=14:
                raise UserError(_("Enter the HS reference as supplied by your broker. This check validates format only."))
            if not self.broker_id or not self.broker_id.active:
                raise UserError(_("Select an active broker contact."))
            self.broker_id.check_access("read")
            if self.broker_id.company_id and self.broker_id.company_id!=env.company:
                raise AccessError(_("This broker belongs to another company."))
            note=(self.broker_instruction or "").strip()
            if len(note)>240:
                raise UserError(_("Keep the internal note under 240 characters."))
            vals={"hs_reference":hs,"broker_id":self.broker_id.id,"broker_instruction":note,
                  "prepared_by":env.uid,"prepared_at":ts,
                  "review_log":((case.review_log or []) if case else [])+[{"event":"handoff_prepared",
                        "reference":hs,"broker":self.broker_id.name,**stamp}]}
            if case: case.sudo().write(vals)
            else: model.sudo().create({"picking_id":p.id,**vals})
        elif self.mode=="confirm":
            if not env.user.has_group(REVIEW) or (case and case.prepared_by==env.user):
                raise AccessError(_("A different authorized Customs Reviewer must record the confirmation."))
            docs=model._doc_map(p,lock=True)
            missing,proof,versions,_last,status=model._input_state(p,case,docs)
            ref=(self.external_reference or "").strip()
            if not ref or len(ref)>120:
                raise UserError(_("Enter an external reference from the supporting document."))
            if missing or not proof.reviewed_at:
                raise UserError(_("Review all internal checklist PDFs and the current Customs Evidence PDF first."))
            if status=="External Confirmation Recorded":
                raise UserError(_("Confirmation already exists for these document versions."))
            case.sudo().write({"review_log":[*(case.review_log or []),{"event":"external_confirmation",
                "reference":ref,"versions":versions,"evidence_id":proof.id,**stamp}]})
        else:
            raise AccessError(_("This action does not update the handoff."))
        self.unlink()
        return {"type":"ir.actions.act_window_close"}

