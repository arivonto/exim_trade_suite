from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_workspace_ui.models.workspace import btn, block, fld

FIN = "exim_quote_review.group_exim_finance"
ACCOUNT = "account.group_account_invoice"
REVIEW = "exim_coretax_readiness.group_coretax_reviewer"
LIST, DETAIL, HISTORY = "coretax_readiness", "coretax_invoice", "coretax_revision"
TYPES = ("out_invoice", "out_refund", "in_invoice", "in_refund")
MAPPING = "EXIM-INTERNAL-1"
LABELS = dict(incomplete="Exceptions", pending="Pending Review", approved="Internally Approved", returned="Returned")
CAUTION = "Internal preparation only. Not a Coretax upload or a tax determination."


def visible(env):
    return all(env.user.has_group(group) for group in ("base.group_user", FIN, ACCOUNT))


def guard(env, write=False):
    if not visible(env):
        raise AccessError(_("Coretax Readiness is limited to authorized Finance staff."))
    if write and env["ir.config_parameter"].sudo().get_bool("exim_coretax_readiness.demo_read_only"):
        raise AccessError(_("The shared demo uses read-only Coretax examples."))


def invoice(env, ident):
    guard(env)
    if type(ident) is not int or ident < 1:
        raise AccessError(_("An accessible accounting invoice is required."))
    move = env["account.move"].search([
        ("id", "=", ident), ("company_id", "=", env.company.id), ("move_type", "in", TYPES)], limit=1)
    if not move:
        raise AccessError(_("This invoice is unavailable in your active company."))
    return move


def mirror(move):
    lines = move.invoice_line_ids.filtered(lambda l: l.display_type == "product").sorted(lambda l: (l.sequence, l.id))
    def money(value):
        return move.currency_id.round(value)
    reversals = move.reversal_move_ids.filtered(lambda m: m.state == "posted").sorted("id")
    return dict(
        reference=move.name or "", document_type=move.move_type, posting_state=move.state,
        invoice_date=str(move.invoice_date or ""), accounting_date=str(move.date or ""),
        company=move.company_id.name, party=move.partner_id.name or "", currency=move.currency_id.name,
        subtotal=money(move.amount_untaxed), taxes=money(move.amount_tax), total=money(move.amount_total),
        related_original=move.reversed_entry_id.name or "",
        posted_corrections=[m.name for m in reversals],
        lines=[dict(description=l.name or "", quantity=l.quantity, untaxed=money(l.price_subtotal),
                    taxes=[t.name for t in l.tax_ids.sorted("id")]) for l in lines],
    )


def objections(values, evidence, treatment):
    result = []
    for key, name in (("reference","Accounting document number"), ("invoice_date","Invoice date"),
                      ("party","Counterparty"), ("lines","Invoice lines")):
        if not values[key] or values[key] == "/":
            result.append(name)
    if values["document_type"] in ("out_refund","in_refund") and not values["related_original"]:
        result.append("Original accounting document link")
    if not evidence:
        result.append("Supporting record reference")
    if not treatment:
        result.append("Tax treatment explanation for Finance review")
    return result


class Packet(models.Model):
    _name = "exim.coretax.packet"
    _description = "Immutable Coretax internal mapping revision"
    _order = "revision desc, id desc"
    _check_company_auto = True

    move_id = fields.Many2one("account.move", required=True, index=True, check_company=True, ondelete="restrict")
    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="restrict")
    previous_id = fields.Many2one("exim.coretax.packet", ondelete="restrict", check_company=True)
    revision = fields.Integer(required=True)
    mapping = fields.Char(required=True)
    snapshot = fields.Json(required=True)
    exceptions = fields.Json()
    evidence = fields.Char()
    treatment = fields.Text()
    preparer_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    prepared_at = fields.Datetime(required=True)
    state = fields.Selection(list(LABELS.items()), required=True, index=True)
    reviewer_id = fields.Many2one("res.users", ondelete="restrict")
    reviewed_at = fields.Datetime()
    note = fields.Text()
    _revision_once = models.Constraint("unique(move_id,revision)", "This invoice revision already exists.")

    @api.model
    def _history(self, move):
        # The caller must be able to read the native invoice; users have no direct model grants.
        return self.sudo().search([("move_id","=",move.id),("company_id","=",move.company_id.id)])

    def _current(self, move):
        self.ensure_one()
        return move.state == "posted" and self.snapshot == mirror(move) and not self.snapshot["posted_corrections"]

    @api.model
    def _prepare(self, move_id, current_id, evidence, treatment):
        guard(self.env, write=True)
        move = invoice(self.env, move_id)
        move.lock_for_update()
        move.invalidate_recordset()
        if move.state != "posted" or move.reversal_move_ids.filtered(lambda m: m.state == "posted"):
            raise UserError(_("Use the posted correction document instead of a reversed invoice."))
        old = self._history(move)[:1]
        if (old.id or False) != (current_id or False):
            raise UserError(_("A new revision exists. Refresh the workspace before preparing another."))
        data = mirror(move)
        errors = objections(data, evidence, treatment)
        return self.sudo().create(dict(move_id=move.id, company_id=move.company_id.id, previous_id=old.id,
            revision=(old.revision if old else 0)+1, mapping=MAPPING, snapshot=data, exceptions=errors or [],
            evidence=evidence, treatment=treatment, preparer_id=self.env.uid, prepared_at=fields.Datetime.now(),
            state="incomplete" if errors else "pending"))

    @api.model
    def _review(self, move_id, current_id, action, note):
        guard(self.env, write=True)
        if not self.env.user.has_group(REVIEW):
            raise AccessError(_("An assigned Coretax Reviewer is required."))
        move = invoice(self.env, move_id)
        move.lock_for_update()
        move.invalidate_recordset()
        record = self._history(move)[:1]
        if not record or record.id != current_id or record.state != "pending" or not record._current(move):
            raise UserError(_("This revision is no longer reviewable. Refresh the workspace."))
        if record.preparer_id.id == self.env.uid:
            raise AccessError(_("A different Finance user must review this packet."))
        if action not in ("approve","return") or not note:
            raise UserError(_("A review decision and note are required."))
        record.write(dict(state="approved" if action=="approve" else "returned", note=note,
                          reviewer_id=self.env.uid, reviewed_at=fields.Datetime.now()))

    @api.model
    def _download(self, ident):
        guard(self.env)
        record = self.sudo().browse(ident).exists()
        if not record or record.company_id.id != self.env.company.id:
            raise AccessError(_("This packet is unavailable in your active company."))
        move = invoice(self.env, record.move_id.id)
        if record != self._history(move)[:1] or record.state != "approved" or not record._current(move):
            raise AccessError(_("Only a current, independently approved packet can be downloaded."))
        data = record.snapshot
        types = {"out_invoice":"Faktur Penjualan", "in_invoice":"Tagihan Pemasok",
                 "out_refund":"Nota Kredit Penjualan", "in_refund":"Nota Kredit Pemasok"}
        kind = types.get(move.move_type, "Dokumen Akuntansi")
        lines = [
            "EXIM TRADE SUITE | BERKAS PENDUKUNG PAJAK INTERNAL",
            "BUKAN FORMULIR RESMI, BERKAS UNGGAH CORETAX, ATAU BUKTI PELAPORAN", "",
            f"Revisi: {record.revision} | Pemetaan: {record.mapping}",
            f"Referensi dokumen Odoo: {data['reference']} ({kind})",
            f"Tanggal faktur: {data['invoice_date']} | Tanggal pembukuan: {data['accounting_date']}",
            f"Perusahaan: {data['company']} | Lawan transaksi: {data['party']}",
            f"Faktur asal: {data['related_original'] or 'Tidak berlaku'}",
            f"Nilai yang dibukukan ({data['currency']}): sebelum pajak {data['subtotal']}, pajak {data['taxes']}, total {data['total']}",
            f"Referensi dokumen pendukung: {record.evidence}",
            f"Penjelasan perlakuan pajak: {record.treatment}",
            f"Disiapkan oleh: {record.preparer_id.name} ({record.prepared_at} UTC)",
            f"Ditelaah oleh: {record.reviewer_id.name} ({record.reviewed_at} UTC)",
            f"Catatan penelaahan: {record.note}", "", "Rincian dokumen Odoo:"
        ]
        lines += [f"- {l['description']} | jumlah {l['quantity']} | sebelum pajak {l['untaxed']} | Keterangan pajak: {', '.join(l['taxes']) or 'Tidak tercatat'}" for l in data["lines"]]
        return "\n".join(lines) + "\n"


class Wizard(models.TransientModel):
    _name = "exim.coretax.wizard"
    _description = "Prepare or review an internal Finance packet"

    mode = fields.Selection([("prepare","Prepare"),("review","Review")], required=True)
    move_id = fields.Many2one("account.move", required=True)
    expected_packet_id = fields.Integer()
    evidence = fields.Char(string="Supporting Record Reference")
    treatment = fields.Text(string="Tax Treatment Explanation")
    decision = fields.Selection([("approve","Approve Internally"),("return","Return for Correction")])
    note = fields.Text(string="Review Note")

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        packet = self.env["exim.coretax.packet"]
        if self.mode == "prepare":
            packet._prepare(self.move_id.id, self.expected_packet_id, (self.evidence or "").strip()[:200],
                            (self.treatment or "").strip()[:2500])
        elif self.mode == "review":
            packet._review(self.move_id.id, self.expected_packet_id, self.decision, (self.note or "").strip()[:2500])
        else:
            raise AccessError(_("Unsupported packet action."))
        return {"type":"ir.actions.act_window_close"}


class Workspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        if page not in (LIST, DETAIL, HISTORY):
            result = super().get_screen(page, ident, term, payer)
            if visible(self.env):
                result["nav"].append({"key":LIST,"label":"Coretax Readiness"})
            return result
        guard(self.env)
        if page == HISTORY:
            if type(ident) is not int or ident < 1:
                raise AccessError(_("An available packet revision is required."))
            selected = self.env["exim.coretax.packet"].sudo().browse(ident).exists()
            if not selected or selected.company_id.id != self.env.company.id:
                raise AccessError(_("This revision is unavailable in the active company."))
            return self.get_screen(DETAIL,selected.move_id.id,payer=ident)
        result = super().get_screen("desk")
        if not any(item["key"]==LIST for item in result["nav"]):
            result["nav"].append({"key":LIST,"label":"Coretax Readiness"})
        result.update(page=page, ident=ident, active=LIST, owner_scoped=True, actions=[], metrics=[], queue=[])
        packets = self.env["exim.coretax.packet"]
        demo = self.env["ir.config_parameter"].sudo().get_bool("exim_coretax_readiness.demo_read_only")
        if page == LIST:
            domain = [("company_id","=",self.env.company.id),("move_type","in",TYPES),("state","=","posted")]
            if term:
                domain += ["|",("name","ilike",str(term)[:80]),("partner_id.name","ilike",str(term)[:80])]
            moves = self.env["account.move"].search(domain, limit=60, order="invoice_date desc, id desc")
            queue = []
            for move in moves:
                latest = packets._history(move)[:1]
                status = self._tax_status(move,latest)
                queue.append(dict(target=DETAIL,id=move.id,ref=move.name,partner=move.partner_id.name,
                                  status=status,owner="Finance",next="Open Packet",date=str(move.invoice_date or "")))
            result.update(title="Coretax Readiness", subtitle=CAUTION, queue_view=True, queue=queue,
                          queue_party_label="Invoice / Counterparty")
            return result
        move = invoice(self.env, ident)
        latest = packets._history(move)[:1]
        history = packets._history(move)
        picked = history.filtered(lambda p:p.id==payer) if type(payer) is int else packets.browse()
        show = picked[:1] or latest
        if type(payer) is int and payer and not picked:
            raise AccessError(_("This revision does not belong to the selected invoice."))
        status = self._tax_status(move,latest)
        data = show.snapshot if show else mirror(move)
        act = [btn("All Accounting Invoices","screen:"+LIST,True)]
        if picked:
            act.append(btn("Back to Current Revision", "ct_current", True))
        if not picked and not demo and move.state == "posted" and not mirror(move)["posted_corrections"]:
            act.append(btn("Prepare New Revision" if latest else "Prepare Packet","ct_prepare"))
            if latest and latest.state=="pending" and latest._current(move) and latest.preparer_id.id!=self.env.uid and self.env.user.has_group(REVIEW):
                act.append(btn("Review Packet","ct_review"))
        if status=="Internally Approved" and show==latest and not picked:
            act.append(btn("Download Internal Handoff","ct_download",True))
        details = [block("Accounting Invoice",pairs=[
            fld("Document number",data["reference"]),fld("Counterparty",data["party"]),fld("Invoice date",data["invoice_date"]),
            fld("Accounting date",data["accounting_date"]),fld("Currency",data["currency"]),
            fld("Subtotal",str(data["subtotal"])),fld("Posted tax",str(data["taxes"])),fld("Total",str(data["total"])),
            fld("Original invoice",data["related_original"]),fld("Posted corrections",", ".join(data["posted_corrections"]))])]
        details.append(block("Invoice Lines",heads=["Description","Quantity","Untaxed","Recorded Tax Labels"],
            rows=[[l["description"],str(l["quantity"]),str(l["untaxed"]),", ".join(l["taxes"]) or "None recorded"] for l in data["lines"]]))
        if show:
            details.append(block("Selected Mapping Revision", pairs=[
                fld("Revision",show.revision),fld("Mapping",show.mapping),fld("Status at review",LABELS[show.state]),
                fld("Supporting record",show.evidence),fld("Treatment explanation",show.treatment),
                fld("Prepared by",show.preparer_id.name),fld("Prepared at (UTC)",show.prepared_at),
                fld("Reviewer",show.reviewer_id.name),fld("Reviewed at (UTC)",show.reviewed_at),fld("Review note",show.note)]))
            details.append(block("Revision History",heads=["Revision","Mapping","Decision","Prepared by"],
                rows=[[str(p.revision),p.mapping,LABELS[p.state],p.preparer_id.name] for p in history[:30]],
                actions=[btn("View Revision "+str(p.revision),"ct_version:"+str(p.id),True) for p in history[:30]]))
        result.update(title="Invoice Readiness Packet",ref=move.name,subtitle=CAUTION,queue_view=False,detail=True,
            main=details,side=[block("Finance Readiness",pill=status,text="Read-only fictional example." if demo else CAUTION),
                block("Exceptions", text=" · ".join((show.exceptions or []) if show else objections(data,"","")) or
                    "No mapping exceptions in the selected revision.")],actions=act)
        return result

    def _tax_status(self, move, packet):
        if move.state != "posted" or move.reversal_move_ids.filtered(lambda m:m.state=="posted"):
            return "Check Accounting Correction"
        if not packet:
            return "Not Prepared"
        if not packet._current(move):
            return "Source Changed"
        return LABELS[packet.state]

    @api.model
    def run_step(self,page,ident,key,data=None):
        if page==HISTORY:
            history=self.get_screen(HISTORY,ident)
            if key=="ct_download":
                raise AccessError(_("Return to the current approved revision to download."))
            return self.run_step(DETAIL,history["ident"],key,data)
        if page!=DETAIL:
            return super().run_step(page,ident,key,data)
        move = invoice(self.env,ident)
        latest = self.env["exim.coretax.packet"]._history(move)[:1]
        if key == "ct_current":
            return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen",
                    "params":{"page":DETAIL,"ident":ident}}
        if key == "ct_download" and latest:
            self.env["exim.coretax.packet"]._download(latest.id)
            return {"type":"ir.actions.act_url","url":"/exim/coretax/handoff/"+str(latest.id),"target":"download"}
        if isinstance(key,str) and key.startswith("ct_version:") and key[11:].isdigit() and len(key)<24:
            revision = int(key[11:])
            self.get_screen(DETAIL,ident,payer=revision)
            return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen",
                    "params":{"page":HISTORY,"ident":revision}}
        if key not in ("ct_prepare","ct_review"):
            raise AccessError(_("That action is not available for Coretax Readiness."))
        guard(self.env,write=True)
        if key=="ct_review" and not (latest and latest.state=="pending" and latest._current(move)
                and latest.preparer_id.id!=self.env.uid and self.env.user.has_group(REVIEW)):
            raise AccessError(_("A different authorized reviewer must review the current revision."))
        wizard = self.env["exim.coretax.wizard"].create(dict(
            mode="review" if key=="ct_review" else "prepare",move_id=move.id,expected_packet_id=latest.id or 0,
            evidence=latest.evidence if latest else False,treatment=latest.treatment if latest else False))
        return self._overlay({"type":"ir.actions.act_window","name":"Review Packet" if key=="ct_review" else "Prepare Packet",
            "res_model":wizard._name,"res_id":wizard.id,
            "views":[[self.env.ref("exim_coretax_readiness.coretax_wizard_form").id,"form"]]})
