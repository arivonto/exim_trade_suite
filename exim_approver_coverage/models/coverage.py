from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_quote_review.models.quote_review import FINANCE
from odoo.addons.exim_workspace_ui.models.workspace import block, btn, fld

GROUP = "exim_approver_coverage.group_coverage_delegate"
ADMIN = "base.group_system"
MENU, DETAIL = "approver_coverage", "coverage_case"
PARAM = "exim_approver_coverage.demo_read_only"


def _mode(env):
    u = env.user
    if not (u.active and u.has_group("base.group_user")):
        return False
    if env["ir.config_parameter"].sudo().get_bool(PARAM):
        return "demo" if u.has_group(FINANCE) else False
    if u.has_group(ADMIN):
        return "admin"
    return "delegate" if u.has_group(GROUP) and not u.has_group(FINANCE) else False


def _require(env, mode):
    if _mode(env) != mode:
        raise AccessError("That action is not available for your coverage role.")


def _pending(order):
    return bool(order.state in ("draft","sent") and order.exim_review_requested_at and
                not order.exim_finance_decision and order.exim_review_activity_id)


def _company_user(user, company):
    return user.active and not user.share and company in user.company_ids


class Coverage(models.Model):
    _name = "exim.approver.coverage"
    _description = "Audited Exim quotation approval assignment"
    _order = "start_at desc, id desc"
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="restrict")
    order_id = fields.Many2one("sale.order", required=True, index=True, ondelete="restrict", check_company=True)
    activity_ref = fields.Integer(required=True, index=True)
    primary_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    delegate_id = fields.Many2one("res.users", required=True, index=True, ondelete="restrict")
    start_at = fields.Datetime(required=True)
    end_at = fields.Datetime(required=True, index=True)
    assigned_at = fields.Datetime(required=True)
    assigned_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    reason = fields.Char(required=True)
    revoked_at = fields.Datetime()
    revoked_by_id = fields.Many2one("res.users", ondelete="restrict")
    revoke_reason = fields.Char()
    decided_at = fields.Datetime()
    decision = fields.Selection([("approved","Approved"),("changes","Changes Requested")])
    decision_note = fields.Char()
    demo_fixture = fields.Boolean(default=False)
    _period = models.Constraint("CHECK(end_at > start_at)", "End must be later than start.")

    def _eligible(self, actual_user):
        self.ensure_one()
        o = self.order_id
        return bool(
            self.delegate_id.id == actual_user.id
            and _company_user(actual_user,o.company_id)
            and actual_user.has_group(GROUP)
            and not actual_user.has_group(FINANCE)
            and actual_user.id not in (o.exim_review_requester_id.id,o.user_id.id,o.create_uid.id,self.primary_id.id)
            and self.primary_id == o.exim_requested_reviewer_id
            and _company_user(self.primary_id,o.company_id)
            and self.primary_id.has_group(FINANCE)
        )

    def _stage(self, now):
        self.ensure_one()
        if self.revoked_at:
            return "Revoked"
        if self.decided_at:
            return "Coverage Used"
        if now>=self.end_at:
            return "Expired"
        if now<self.start_at:
            return "Scheduled"
        order=self.order_id
        if not _pending(order) or order.exim_review_activity_id.id!=self.activity_ref:
            return "Request Closed"
        if not self._eligible(self.delegate_id.with_user(self.delegate_id)):
            return "Delegate Unavailable"
        return "Active"

    @api.model
    def _pick(self, ident, mode):
        _require(self.env,mode)
        if type(ident) is not int or ident < 1:
            raise AccessError("This coverage assignment is unavailable.")
        dom=[("id","=",ident),("company_id","=",self.env.company.id)]
        if mode=="demo":
            dom.append(("demo_fixture","=",True))
        elif mode=="delegate":
            dom.append(("delegate_id","=",self.env.uid))
        record=self.sudo().search(dom,limit=1)
        if not record or (mode=="delegate" and record._stage(fields.Datetime.now())!="Active"):
            raise AccessError("This coverage assignment is unavailable.")
        return record

    @api.model
    def _assign(self, order_id, delegate_id, start_at, end_at, reason):
        _require(self.env,"admin")
        order=self.env["sale.order"].search([("id","=",order_id),("company_id","=",self.env.company.id)],limit=1)
        if not order:
            raise AccessError("Select a quotation in your active company.")
        order._exim_lock()
        elevated=order.sudo()
        if not _pending(elevated) or not elevated.exim_requested_reviewer_id:
            raise UserError("Select a quotation with a pending, assigned Finance review.")
        u=self.env["res.users"].browse(delegate_id).exists()
        primary=elevated.exim_requested_reviewer_id
        if not u or not _company_user(u,order.company_id) or not u.has_group(GROUP) or u.has_group(FINANCE):
            raise UserError("Select an active Coverage Delegate without the Finance role in this company.")
        if u.id in (elevated.exim_review_requester_id.id,elevated.user_id.id,elevated.create_uid.id,primary.id):
            raise UserError("The delegate cannot be the requester, salesperson, creator, or primary approver.")
        if not _company_user(primary,order.company_id) or not primary.has_group(FINANCE):
            raise UserError("The assigned primary approver must still be eligible.")
        now=fields.Datetime.now()
        if (not start_at or not end_at or not reason or end_at<=now or end_at<=start_at
                or end_at-start_at>timedelta(days=31) or start_at<now-timedelta(minutes=10)):
            raise UserError("Enter a reason and a current or future window of up to 31 days.")
        activity=elevated.exim_review_activity_id.id
        duplicate=self.sudo().search_count([("order_id","=",order.id),("activity_ref","=",activity),
            ("revoked_at","=",False),("decided_at","=",False),("start_at","<",end_at),("end_at",">",start_at)])
        if duplicate:
            raise UserError("This request already has overlapping coverage.")
        return self.sudo().create(dict(order_id=order.id,company_id=order.company_id.id,activity_ref=activity,
            primary_id=primary.id,delegate_id=u.id,start_at=start_at,end_at=end_at,reason=reason,
            assigned_at=now,assigned_id=self.env.uid))

    @api.model
    def _revoke(self, ident, reason):
        record=self._pick(ident,"admin")
        record.order_id._exim_lock()
        record.invalidate_recordset()
        if (not reason or record.revoked_at or record.decided_at or
                fields.Datetime.now()>=record.end_at):
            raise UserError("Provide a reason and choose active or scheduled coverage.")
        record.write(dict(revoked_at=fields.Datetime.now(),revoked_by_id=self.env.uid,revoke_reason=reason))

    @api.model
    def _decide(self, ident, choice, note):
        record=self._pick(ident,"delegate")
        order=record.order_id
        order._exim_lock()
        record.invalidate_recordset()
        record=self._pick(ident,"delegate")
        if choice not in ("approved","changes") or not note:
            raise UserError("Choose a decision and supply an audit note.")
        origin=record.primary_id
        # Check the same native quotation scope required for the original reviewer.
        native=order.with_user(origin).with_context(allowed_company_ids=[record.company_id.id])
        native._exim_check("read")
        actor=self.env.user
        if not record._eligible(actor) or record._stage(fields.Datetime.now())!="Active":
            raise AccessError("This coverage assignment is no longer active.")
        at=fields.Datetime.now()
        if at>=record.end_at:
            raise AccessError("This coverage assignment has expired.")
        order._exim_record_finance_decision(choice,note,origin,actor,coverage={
            "assignment_id":record.id,"primary_reviewer_id":origin.id,"delegate_id":actor.id,
            "starts_at":fields.Datetime.to_string(record.start_at),"ends_at":fields.Datetime.to_string(record.end_at),
        })
        record.write(dict(decision=choice,decision_note=note,decided_at=at))
        return True


class AdminWizard(models.TransientModel):
    _name="exim.coverage.admin.wizard"
    _description="Assign or revoke quotation approval coverage"

    mode=fields.Selection([("assign","Assign"),("revoke","Revoke")],required=True)
    company_id=fields.Many2one("res.company",default=lambda s:s.env.company,required=True)
    delegate_group_id=fields.Many2one("res.groups",default=lambda s:s.env.ref(GROUP),readonly=True)
    order_id=fields.Many2one("sale.order")
    delegate_id=fields.Many2one("res.users")
    start_at=fields.Datetime(default=fields.Datetime.now)
    end_at=fields.Datetime(default=lambda s:fields.Datetime.now()+timedelta(days=1))
    coverage_ref=fields.Integer()
    reason=fields.Char()

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        cov=self.env["exim.approver.coverage"]
        reason=(self.reason or "").strip()[:240]
        if self.mode=="assign":
            cov._assign(self.order_id.id,self.delegate_id.id,self.start_at,self.end_at,reason)
        elif self.mode=="revoke":
            cov._revoke(self.coverage_ref,reason)
        else:
            raise AccessError("This assignment action is unavailable.")
        return {"type":"ir.actions.act_window_close"}


class ReviewWizard(models.TransientModel):
    _name="exim.coverage.review.wizard"
    _description="Decide as a temporary quotation approver"

    coverage_ref=fields.Integer(required=True)
    decision=fields.Selection([("approved","Approve Quotation"),("changes","Request Changes")])
    note=fields.Char()

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        self.env["exim.approver.coverage"]._decide(self.coverage_ref,self.decision,(self.note or "").strip()[:240])
        return {"type":"ir.actions.client","tag":"exim_workspace_ui.screen","params":{"page":MENU}}


class Workspace(models.AbstractModel):
    _inherit="exim.workspace.ui"

    def _roles(self):
        try:
            return super()._roles()
        except AccessError:
            if _mode(self.env)=="delegate":
                return dict(sales=False,finance=False,ops=False,account=False,admin=False,billing=False)
            raise

    @api.model
    def get_screen(self,page="desk",ident=None,term="",payer=""):
        mode=_mode(self.env)
        if page not in (MENU, DETAIL):
            screen=super().get_screen(page,ident,term,payer)
            if mode and not any(item["key"]==MENU for item in screen["nav"]):
                screen["nav"].append({"key":MENU,"label":"Approver Coverage"})
            return screen
        if not mode:
            raise AccessError("Approver Coverage is unavailable for your role.")
        r=super().get_screen("desk")
        if not any(item["key"]==MENU for item in r["nav"]):
            r["nav"].append({"key":MENU,"label":"Approver Coverage"})
        if mode=="delegate":
            r["role"]="Coverage Delegate"
        r.update(page=page,ident=ident,active=MENU,queue=[],metrics=[],actions=[],queue_view=False,owner_scoped=True)
        cov=self.env["exim.approver.coverage"]
        now=fields.Datetime.now()
        if page==MENU:
            domain=[("company_id","=",self.env.company.id)]
            if mode=="delegate":
                domain += [("delegate_id","=",self.env.uid),("start_at","<=",now),("end_at",">",now),
                           ("revoked_at","=",False),("decided_at","=",False)]
            elif mode=="demo":
                domain.append(("demo_fixture","=",True))
            if term:
                domain += [("order_id.name","ilike",str(term)[:80])]
            rows=[]
            for c in cov.sudo().search(domain,limit=60):
                status=c._stage(now)
                if mode=="delegate" and status!="Active":
                    continue
                rows.append(dict(target=DETAIL,id=c.id,ref=c.order_id.name,partner=c.delegate_id.name,
                    status=status,owner="Coverage Delegate",next="Open Assignment",date=str(c.start_at.date())))
            r.update(title="Approver Coverage",subtitle=("Fictional, read-only examples." if mode=="demo" else
                "Temporary coverage for an individual quotation. No employee records are shared."),
                queue=rows,queue_view=True,queue_party_label="Quotation / Delegate")
            if mode=="admin":
                r["actions"]=[btn("Assign Coverage","cv_assign")]
            return r
        record=cov._pick(ident,mode)
        o=record.order_id
        stage=record._stage(now)
        actions=[btn("All Coverage Assignments","screen:"+MENU,True)]
        if mode=="admin" and stage in ("Active","Scheduled","Delegate Unavailable","Request Closed") and now<record.end_at:
            actions.append(btn("Revoke Coverage","cv_revoke"))
        if mode=="delegate" and stage=="Active":
            actions.append(btn("Record Finance Decision","cv_decide"))
        r.update(title="Coverage Assignment",ref=o.name,subtitle="Quotation approval only. Standard Finance approval safeguards apply.",
            detail=True,actions=actions,main=[block("Assignment",pairs=[
                fld("Quotation",o.name),fld("Primary approver",record.primary_id.name),
                fld("Coverage delegate",record.delegate_id.name),fld("Starts (UTC)",record.start_at),
                fld("Ends (UTC)",record.end_at),fld("Assigned by",record.assigned_id.name),fld("Assigned (UTC)",record.assigned_at),
                fld("Assignment reason",record.reason),fld("Revoked by",record.revoked_by_id.name),
                fld("Revoked (UTC)",record.revoked_at),fld("Revocation reason",record.revoke_reason),
                fld("Decision",dict(record._fields["decision"].selection).get(record.decision)),fld("Decision (UTC)",record.decided_at),
                fld("Decision note",record.decision_note)])],side=[block("Coverage Status",pill=stage,
            text="A delegate only receives access to this assigned request during the active window.")])
        if mode=="delegate":
            snapshot=o.exim_review_snapshot or {}
            assert isinstance(snapshot,dict)
            r["main"].append(block("Submitted Quote Snapshot",pairs=[
                fld("Buyer",o.partner_id.display_name),fld("Trade term",snapshot.get("trade_term")),
                fld("Shipping route",snapshot.get("route")),fld("Currency",snapshot.get("currency")),
                fld("Quoted subtotal",str(snapshot.get("selling",""))),
                fld("Seller cost",str(snapshot.get("seller_cost",""))),
                fld("Contribution",str(snapshot.get("contribution",""))),
                fld("Match to current quote","Current" if o._exim_matches_snapshot() else "Changed; request changes")],
                heads=["Product","Quantity","Unit","Subtotal"],
                rows=[[l["name"],l["quantity"],l["unit"],l["subtotal"]] for l in snapshot.get("lines",[])]))
        return r

    @api.model
    def run_step(self,page,ident,key,data=None):
        if page not in (MENU,DETAIL):
            return super().run_step(page,ident,key,data)
        cov=self.env["exim.approver.coverage"]
        if page==MENU and key=="cv_assign":
            _require(self.env,"admin")
            w=self.env["exim.coverage.admin.wizard"].create({"mode":"assign"})
            view="admin_wizard_form"
        elif page==DETAIL and key=="cv_revoke":
            record=cov._pick(ident,"admin")
            w=self.env["exim.coverage.admin.wizard"].create({"mode":"revoke","coverage_ref":record.id})
            view="admin_wizard_form"
        elif page==DETAIL and key=="cv_decide":
            record=cov._pick(ident,"delegate")
            w=self.env["exim.coverage.review.wizard"].create({"coverage_ref":record.id})
            view="review_wizard_form"
        else:
            raise AccessError("That coverage action is not available.")
        return self._overlay({"type":"ir.actions.act_window","name":"Approver Coverage","res_model":w._name,
            "res_id":w.id,"views":[[self.env.ref("exim_approver_coverage."+view).id,"form"]]})
