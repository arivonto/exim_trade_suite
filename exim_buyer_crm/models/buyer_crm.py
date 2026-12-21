from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_quote_review.models.quote_review import can_run_exim_sales
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld

PIPELINE = "crm_pipeline"
LOST = "crm_lost"
CASE = "crm_case"
CRM_FIELDS = frozenset(("exim_crm_due", "exim_crm_summary", "exim_crm_history"))
FIELDS_ACCESS = "base.group_system"
MODES = (("plan", "Schedule Follow-up"), ("complete", "Complete Follow-up"),
         ("stage", "Change Stage"), ("lost", "Mark Lost"))


class BuyerLead(models.Model):
    _inherit = "crm.lead"

    exim_crm_due = fields.Date(copy=False, groups=FIELDS_ACCESS)
    exim_crm_summary = fields.Char(copy=False, groups=FIELDS_ACCESS)
    exim_crm_history = fields.Json(copy=False, default=lambda self: [], groups=FIELDS_ACCESS)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and (any(CRM_FIELDS.intersection(vals) for vals in vals_list)
                                or any("default_" + k in self.env.context for k in CRM_FIELDS)):
            raise AccessError(_("Use the Buyer CRM follow-up actions."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and CRM_FIELDS.intersection(vals):
            raise AccessError(_("Use the Buyer CRM follow-up actions."))
        return super().write(vals)

    @api.model
    def _exim_crm_domain(self):
        if not self.env.user.has_group("base.group_user") or not can_run_exim_sales(self.env.user):
            raise AccessError(_("Buyer CRM is available to Exim Sales."))
        return [("exim_is_buyer_inquiry", "=", True), ("exim_qualified_at", "!=", False),
                ("type", "=", "opportunity"), ("company_id", "=", self.env.company.id),
                ("user_id", "=", self.env.uid)]

    @api.model
    def _exim_crm_owned(self, ident, operation="read"):
        if type(ident) is not int or ident < 1:
            raise AccessError(_("Select an opportunity assigned to you."))
        lead = self.with_context(active_test=False).search(
            self._exim_crm_domain() + [("id", "=", ident)], limit=1)
        if not lead:
            raise AccessError(_("This opportunity is not assigned to you in the current company."))
        lead.check_access(operation)
        return lead


class BuyerCRMWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        is_crm_page = page in (PIPELINE, LOST, CASE)
        if not is_crm_page:
            response = super().get_screen(page, ident, term, payer)
            if response["is_sales"]:
                response["nav"].insert(2, {"key": PIPELINE, "label": "Buyer CRM"})
            return response
        model = self.env["crm.lead"]
        domain = model._exim_crm_domain()
        response = super().get_screen("inquiries")
        response["nav"].insert(2, {"key": PIPELINE, "label": "Buyer CRM"})
        response.update(page=page, ident=ident, active=PIPELINE, actions=[], owner_scoped=True)
        if page != CASE:
            closed = page == LOST
            domain += [("active", "=", not closed)]
            if closed:
                domain += [("lost_reason_id", "!=", False)]
            else:
                domain += [("stage_id.is_won", "=", False)]
            term = str(term or "").strip()[:80]
            if term:
                domain += ["|", "|", ("name", "ilike", term), ("exim_inquiry_reference", "ilike", term),
                           ("partner_id.name", "ilike", term)]
            leads = model.with_context(active_test=False).search(domain, order="write_date desc, id desc", limit=100)
            if not closed:
                leads = leads.sorted(key=lambda r: (not r.sudo().exim_crm_due,
                                                      str(r.sudo().exim_crm_due or ""), r.id))
            rows = []
            for lead in leads:
                due, summary = lead.sudo().exim_crm_due, lead.sudo().exim_crm_summary
                rows.append({"id": lead.id, "target": CASE,
                    "ref": lead.exim_inquiry_reference or lead.name, "partner": lead.partner_id.display_name,
                    "status": "Lost" if closed else lead.stage_id.name or "Qualified",
                    "owner": lead.user_id.name,
                    "next": lead.lost_reason_id.name if closed else
                            f"{due} · {summary}" if due else "Schedule a follow-up",
                    "date": str(lead.write_date.date()) if lead.write_date else ""})
            response.update(title="Lost Opportunities" if closed else "Buyer CRM", queue=rows,
                subtitle="Your qualified buyer opportunities, with up to 100 recently updated records. Search by buyer or case reference.",
                actions=[btn("Active Pipeline", "screen:crm_pipeline", True)] if closed
                        else [btn("Lost Opportunities", "screen:crm_lost", True)])
            return response
        lead = model._exim_crm_owned(ident)
        internal = lead.sudo()
        closed = not lead.active or lead.stage_id.is_won
        quotes = self.env["sale.order"].search([("company_id", "=", self.env.company.id),
                                              ("opportunity_id", "=", lead.id)], order="id desc", limit=30)
        rows = [[r.get("at", ""), r.get("action", ""), r.get("note", ""), r.get("by", "")]
                for r in reversed((internal.exim_crm_history or [])[-30:])]
        actions = []
        if not closed and lead.has_access("write"):
            actions = [btn("Reschedule Follow-up" if internal.exim_crm_due else "Schedule Follow-up", "crm_plan"),
                       btn("Change Stage", "crm_stage", True), btn("Mark Lost", "crm_lost", True)]
            if internal.exim_crm_due:
                actions.insert(1, btn("Complete Follow-up", "crm_complete", True))
            actions.append(btn("Create Quotation", "crm_new_quote"))
        response.update(title="Buyer Opportunity", ref=lead.exim_inquiry_reference or lead.name,
            subtitle="One qualified buyer record, from follow-up to native quotation.",
            queue_view=False, queue=[], detail=True,
            actions=[btn("Back to Buyer CRM", "screen:crm_pipeline", True)],
            main=[block("Buyer and Ownership", pairs=[fld("Buyer", lead.partner_id.display_name),
                      fld("Owner", lead.user_id.name), fld("Stage", lead.stage_id.name),
                      fld("Lost reason", lead.lost_reason_id.name)]),
                  block("Follow-up History", heads=["When (UTC)", "Action", "Details", "By"], rows=rows,
                      text="Up to 30 most recent entries; older history is retained." if rows else "No follow-up has been recorded."),
                  block("Linked Quotations", heads=["Reference","Status"],
                      rows=[[q.name, dict(q._fields["state"]._description_selection(self.env)).get(q.state,q.state)] for q in quotes],
                      text="" if quotes else "No quotation has been created from this buyer inquiry.")],
            side=[block("Next Sales Action", pairs=[fld("Due date", internal.exim_crm_due),
                            fld("Follow-up", internal.exim_crm_summary)], actions=actions,
                            pill="Closed" if closed else "Open",
                            text="Internal notes only. Nothing is sent to the buyer.")])
        return response

    @api.model
    def run_step(self, page, ident, key, data=None):
        if page != CASE or key not in ("crm_plan", "crm_complete", "crm_stage", "crm_lost", "crm_new_quote"):
            return super().run_step(page, ident, key, data)
        lead = self.env["crm.lead"]._exim_crm_owned(ident, "write")
        if not lead.active or lead.stage_id.is_won:
            raise UserError(_("This buyer opportunity is already closed."))
        if key == "crm_new_quote":
            return super().run_step("inquiry", ident, "new_quote", data)
        mode = key.removeprefix("crm_")
        row = lead.sudo()
        wizard = self.env["exim.buyer.crm.wizard"].create({
            "lead_id": lead.id, "kind": mode,
            **({"due": row.exim_crm_due, "summary": row.exim_crm_summary} if mode == "plan" else {}),
        })
        return self._overlay({"type": "ir.actions.act_window", "name": dict(MODES)[mode],
            "res_model": wizard._name, "res_id": wizard.id,
            "views": [[self.env.ref("exim_buyer_crm.buyer_crm_wizard_form").id, "form"]]})


class BuyerCRMWizard(models.TransientModel):
    _name = "exim.buyer.crm.wizard"
    _description = "Apply a Buyer CRM stage or follow-up action"

    lead_id = fields.Many2one("crm.lead", required=True, readonly=True, ondelete="cascade")
    kind = fields.Selection(MODES, required=True, readonly=True)
    due = fields.Date()
    summary = fields.Char(size=160)
    note = fields.Text()
    stage_id = fields.Many2one("crm.stage")
    allowed_stage_ids = fields.Many2many("crm.stage", compute="_compute_allowed_stages")
    lost_reason_id = fields.Many2one("crm.lost.reason")

    @api.depends("lead_id")
    def _compute_allowed_stages(self):
        for wizard in self:
            wizard.allowed_stage_ids = wizard.lead_id._stage_find(
                domain=[("is_won", "=", False)], limit=None) if wizard.lead_id else False

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        lead = self.env["crm.lead"]._exim_crm_owned(self.lead_id.id, "write")
        lead.lock_for_update()
        lead.invalidate_recordset()
        lead = self.env["crm.lead"]._exim_crm_owned(lead.id, "write")
        if not lead.active or lead.stage_id.is_won:
            raise UserError(_("This buyer opportunity is already closed."))
        internal = lead.sudo()
        changes = {}
        note = (self.note or "").strip()
        if len(note) > 1200:
            raise UserError(_("Keep the internal note under 1,200 characters."))
        quiet = lead.with_context(tracking_disable=True, mail_create_nosubscribe=True)
        if self.kind == "plan":
            summary = (self.summary or "").strip()
            if not summary or not self.due or self.due < fields.Date.context_today(self):
                raise UserError(_("Enter a follow-up and a due date of today or later."))
            changes = {"exim_crm_due": self.due, "exim_crm_summary": summary}
            note = f"{self.due} · {summary}"
        elif self.kind == "complete":
            if not internal.exim_crm_due:
                raise UserError(_("There is no scheduled follow-up to complete."))
            if not note:
                raise UserError(_("Record the outcome of this follow-up."))
            note = f"{internal.exim_crm_summary} · {note}"
            changes = {"exim_crm_due": False, "exim_crm_summary": False}
        elif self.kind == "stage":
            if not self.stage_id or not lead._stage_find(
                    domain=[("id","=",self.stage_id.id),("is_won","=",False)]):
                raise UserError(_("Choose a stage available to this sales team."))
            if lead.stage_id == self.stage_id:
                raise UserError(_("The opportunity is already in that stage."))
            old = lead.stage_id.name or "Qualified"
            quiet.write({"stage_id": self.stage_id.id})
            note = f"{old} → {self.stage_id.name}"
        elif self.kind == "lost":
            if not self.lost_reason_id.exists() or not self.lost_reason_id.active:
                raise UserError(_("Select a valid lost reason."))
            self.lost_reason_id.check_access("read")
            quiet.action_set_lost(lost_reason_id=self.lost_reason_id.id)
            note = self.lost_reason_id.name + (f" · {note}" if note else "")
            changes = {"exim_crm_due": False, "exim_crm_summary": False}
        else:
            raise UserError(_("Select a Buyer CRM action."))
        history = (internal.exim_crm_history or []) + [{"action": dict(MODES)[self.kind],
            "at": fields.Datetime.to_string(fields.Datetime.now()), "by": self.env.user.name,
            "note": note}]
        internal.with_context(tracking_disable=True).write({**changes, "exim_crm_history": history})
        return {"type": "ir.actions.act_window_close"}

