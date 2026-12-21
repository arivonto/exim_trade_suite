import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.binary import BinaryValue
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld

CORE_KINDS = (("packing", "Packing List"), ("invoice", "Commercial Invoice"), ("transport", "Transport Document"))
KINDS = CORE_KINDS + (("customs_evidence", "Customs Evidence"),)
MODES = (("due", "Set Due Date"), ("upload", "Upload PDF Version"))
LIST, SHIPMENT, DOCUMENT = "td_list", "td_shipment", "td_document"
UPLOAD_MAX = 1500000


class TradeDocument(models.Model):
    _name = "exim.trade.document"
    _description = "Exim shipment document checklist item"
    _order = "id"

    picking_id = fields.Many2one("stock.picking", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="picking_id.company_id", store=True, index=True)
    kind = fields.Selection(KINDS, required=True)
    required_item = fields.Boolean(default=True)
    owner_id = fields.Many2one("res.users", required=True)
    due_date = fields.Date()
    current_version_id = fields.Many2one("exim.trade.document.version", readonly=True, copy=False)
    version_ids = fields.One2many("exim.trade.document.version", "document_id", readonly=True)
    _one_per_shipment = models.Constraint("unique(picking_id,kind)", "Each document type appears once per shipment.")

    @api.model
    def _workspace_doc(self, ident, mutate=False):
        if type(ident) is not int or ident < 1:
            raise AccessError(_("Select an available shipment document."))
        doc = self.search([("id","=",ident),("company_id","=",self.env.company.id)], limit=1)
        if not doc:
            raise AccessError(_("This shipment document is not available in the current company."))
        self.env["exim.workspace.ui"]._pick("shipment",doc.picking_id.id,self.env["exim.workspace.ui"]._roles())
        if mutate:
            doc.picking_id._check_exim_operator()
        return doc

    @api.model
    def _uploads_allowed(self):
        return not self.env["ir.config_parameter"].sudo().get_bool("exim_trade_documents.demo_read_only_uploads")

    def _status_label(self):
        self.ensure_one()
        if not self.current_version_id:
            return "Required File Missing" if self.required_item else "Optional File Missing"
        return "Reviewed" if self.current_version_id.reviewed_at else "Pending Review"


class TradeDocumentVersion(models.Model):
    _name = "exim.trade.document.version"
    _description = "Exim shipment PDF version"
    _order = "number desc, id desc"

    document_id = fields.Many2one("exim.trade.document", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="document_id.company_id", store=True, index=True)
    number = fields.Integer(required=True)
    file_data = fields.Binary(required=True, attachment=True, readonly=True)
    filename = fields.Char(required=True, readonly=True)
    added_by = fields.Many2one("res.users", required=True, readonly=True)
    reviewed_by = fields.Many2one("res.users", readonly=True, copy=False)
    reviewed_at = fields.Datetime(readonly=True, copy=False)
    _one_number = models.Constraint("unique(document_id,number)", "This document version already exists.")


class TradeWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        roles=self._roles()
        if page not in (LIST,SHIPMENT,DOCUMENT):
            info=super().get_screen(page,ident,term,payer)
            if roles["ops"]:
                info["nav"].append({"key":LIST,"label":"Trade Documents"})
                if page in ("shipment","actuals"):
                    info["actions"].append(btn("Trade Documents","screen:td_shipment",True))
            return info
        if not roles["ops"]:
            raise AccessError(_("Trade Documents is available to Operations."))
        model=self.env["exim.trade.document"]
        info=super().get_screen("shipping")
        info["nav"].append({"key":LIST,"label":"Trade Documents"})
        info.update(page=page,ident=ident,active=LIST,actions=[],metrics=[],owner_scoped=True)
        if page==LIST:
            shipments=self._list("shipping",str(term or "")[:80])
            docs=model.search([("picking_id","in",shipments.ids),("company_id","=",self.env.company.id)])
            grouped=docs.grouped("picking_id")
            info.update(title="Trade Documents",subtitle="Open an outbound shipment and check its document file.",queue=[
                {"target":SHIPMENT,"id":p.id,"ref":p.name,"partner":p.partner_id.display_name,
                 "status": "Checklist not started" if p not in grouped else
                           "Required files missing" if (any(x.required_item and not x.current_version_id for x in grouped[p]) or set(dict(CORE_KINDS))-set(grouped[p].mapped("kind")))
                           else "Pending review" if any(x.current_version_id and not x.current_version_id.reviewed_at for x in grouped[p])
                           else "Checklist reviewed",
                 "owner":"Operations","next":"Open Shipment Checklist",
                 "date":str(p.write_date.date()) if p.write_date else ""} for p in shipments])
            return info
        if page==SHIPMENT:
            picking=self._pick("shipment",ident,roles)
            docs=model.search([("picking_id","=",picking.id),("company_id","=",self.env.company.id)])
            title="Shipment Checklist"
            done=sum(bool(x.current_version_id.reviewed_at) for x in docs)
            missing_kinds=set(dict(CORE_KINDS))-set(docs.mapped("kind"))
            missing=len(missing_kinds)+sum(1 for x in docs if x.required_item and not x.current_version_id)
            info.update(title=title,ref=picking.name,subtitle="Checklist and PDF evidence are specific to this delivery or backorder.",
                queue_view=False,detail=True,queue=[],metrics=[
                    ["Required files missing",str(missing) if docs else "Not started","This shipment only"],
                    ["Reviewed",str(done),"Current versions only"]],
                actions=[btn("All Shipment Files","screen:td_list",True),btn("Open Shipment","screen:shipment",True)],
                main=[block("Checklist",heads=["Document","State","Owner","Due date"],rows=[
                    [dict(KINDS)[x.kind],x._status_label(),x.owner_id.name,str(x.due_date or "—")] for x in docs],
                    text="" if docs else "Start the checklist to create three document items for this shipment.",
                    actions=[btn(dict(KINDS)[x.kind],"td_item:"+str(x.id),True) for x in docs])],
                side=[block("Shipment",pairs=[fld("Reference",picking.name),fld("Sales order",picking.exim_order_reference)],
                    actions=[btn("Start Checklist","td_start")] if missing_kinds else [])])
            return info
        doc=model._workspace_doc(ident)
        versions=doc.version_ids
        current=doc.current_version_id
        buttons=[btn("Set Due Date","td_due",True)]
        if model._uploads_allowed():
            buttons.append(btn("Upload PDF Version","td_upload"))
        if current and not current.reviewed_at:
            buttons.append(btn("Mark Reviewed","td_review"))
        info.update(title=dict(KINDS)[doc.kind],ref=doc.picking_id.name,
            subtitle="Keep one current PDF. Earlier versions remain available for audit.",
            queue_view=False,detail=True,queue=[],
            actions=[btn("Back to Shipment Checklist","td_back",True)],
            main=[block("Version History",heads=["Version","File","Added by","Review"],
                  rows=[[f"v{v.number}" + (" · Current" if v==current else ""),v.filename,v.added_by.name,
                         v.reviewed_by.name if v.reviewed_at else "Not reviewed"] for v in versions],
                  text="" if versions else "No PDF version is on file.",
                  actions=[btn(f"Open PDF v{v.number}","td_file:"+str(v.id),True) for v in versions])],
            side=[block("Checklist State",pill=doc._status_label(),pairs=[
                  fld("Owner",doc.owner_id.name),fld("Due date",doc.due_date),
                  fld("Overdue","Yes" if doc.due_date and doc.due_date<fields.Date.context_today(self) and
                      not current.reviewed_at else "No")],actions=buttons,
                  text="Shared demo: PDF upload is disabled. The sample PDFs are fictional." if not model._uploads_allowed() else
                       "PDF only, up to 1.5 MB. Download a version to view it.")])
        return info

    def _td_open(self,page,ident):
        return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen","name":"EXIM TRADE SUITE",
                "target":"current","params":{"page":page,"ident":ident}}

    @api.model
    def run_step(self,page,ident,key,data=None):
        if page not in (SHIPMENT,DOCUMENT):
            return super().run_step(page,ident,key,data)
        if type(key) is not str or len(key)>45:
            raise AccessError(_("This Trade Documents action is not available."))
        model=self.env["exim.trade.document"]
        if page==SHIPMENT:
            picking=self._pick("shipment",ident,self._roles())
            if key=="td_start":
                picking._check_exim_operator()
                picking.lock_for_update()
                picking._check_exim_operator()
                existing=set(model.search([("picking_id","=",picking.id)]).mapped("kind"))
                vals=[{"picking_id":picking.id,"kind":code,"owner_id":self.env.uid}
                      for code,_name in CORE_KINDS if code not in existing]
                if vals:
                    model.sudo().create(vals)
                return True
            if re.fullmatch(r"td_item:[1-9][0-9]{0,10}",key):
                doc=model._workspace_doc(int(key.split(":")[1]))
                if doc.picking_id==picking:
                    return self._td_open(DOCUMENT,doc.id)
            raise AccessError(_("This checklist item is not available."))
        doc=model._workspace_doc(ident,key in ("td_due","td_upload","td_review"))
        if key=="td_back":
            return self._td_open(SHIPMENT,doc.picking_id.id)
        if key in ("td_due","td_upload"):
            if key=="td_upload" and not model._uploads_allowed():
                raise AccessError(_("PDF upload is disabled on the shared demo."))
            wiz=self.env["exim.trade.document.wizard"].create({"document_id":doc.id,
                "mode":key.removeprefix("td_"),"due_date":doc.due_date})
            return self._overlay({"type":"ir.actions.act_window","name":dict(MODES)[wiz.mode],
                "res_model":wiz._name,"res_id":wiz.id,
                "views":[[self.env.ref("exim_trade_documents.trade_document_wizard_form").id,"form"]]})
        if key=="td_review":
            doc.lock_for_update()
            doc.invalidate_recordset(["current_version_id"])
            current=doc.current_version_id
            if not current:
                raise UserError(_("Upload a current PDF before reviewing this item."))
            current.invalidate_recordset(["reviewed_at"])
            if not current.reviewed_at:
                current.sudo().write({"reviewed_at":fields.Datetime.now(),"reviewed_by":self.env.uid})
            return True
        if re.fullmatch(r"td_file:[1-9][0-9]{0,10}",key):
            version=self.env["exim.trade.document.version"].search([
                ("id","=",int(key.split(":")[1])),("document_id","=",doc.id)],limit=1)
            if version:
                return self._overlay({"type":"ir.actions.act_window","name":f"PDF v{version.number}",
                    "res_model":version._name,"res_id":version.id,
                    "views":[[self.env.ref("exim_trade_documents.trade_document_version_form").id,"form"]]})
        raise AccessError(_("This document action is not available."))


class TradeWizard(models.TransientModel):
    _name="exim.trade.document.wizard"
    _description="Record an Exim shipment document date or PDF version"

    document_id=fields.Many2one("exim.trade.document",required=True,readonly=True,ondelete="cascade")
    mode=fields.Selection(MODES,required=True,readonly=True)
    due_date=fields.Date()
    file_data=fields.Binary(attachment=False)
    filename=fields.Char()

    @api.model
    def _check_payload(self, vals):
        for data in vals:
            raw=data.get("file_data")
            if raw:
                if not self.env["exim.trade.document"]._uploads_allowed():
                    raise AccessError(_("PDF upload is disabled on the shared demo."))
                value=raw.get("content") if isinstance(raw,dict) else raw
                if isinstance(value,BinaryValue):
                    allowed=value.size<=UPLOAD_MAX
                else:
                    allowed=isinstance(value,str) and len(value)<=2*((UPLOAD_MAX+2)//3)*2
                if not allowed:
                    raise UserError(_("Choose a PDF up to 1.5 MB."))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_payload(vals_list)
        if self.env.context.get("default_file_data"):
            self._check_payload([{"file_data":self.env.context["default_file_data"]}])
        return super().create(vals_list)

    def write(self, vals):
        self._check_payload([vals])
        return super().write(vals)

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        model=self.env["exim.trade.document"]
        doc=model._workspace_doc(self.document_id.id,True)
        doc.lock_for_update()
        doc.invalidate_recordset(["current_version_id","version_ids"])
        if self.mode=="due":
            doc.sudo().write({"due_date":self.due_date})
        elif self.mode=="upload":
            if not model._uploads_allowed():
                raise AccessError(_("PDF upload is disabled on the shared demo."))
            self._check_payload([{"file_data":self.file_data}])
            blob=self.file_data.content if self.file_data else b""
            name=self.filename or ""
            if not blob.startswith(b"%PDF-") or len(blob)>UPLOAD_MAX or not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9 _.()-]{0,110}\.pdf",name,re.IGNORECASE):
                raise UserError(_("Select a PDF up to 1.5 MB with a simple filename ending in .pdf."))
            number=max(doc.version_ids.mapped("number"),default=0)+1
            version=self.env["exim.trade.document.version"].sudo().create({
                "document_id":doc.id,"number":number,"file_data":self.file_data,
                "filename":name,"added_by":self.env.uid})
            doc.sudo().write({"current_version_id":version.id})
        else:
            raise UserError(_("Select a document action."))
        self.unlink()
        return {"type":"ir.actions.act_window_close"}

