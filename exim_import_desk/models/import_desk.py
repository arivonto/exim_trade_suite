import math
import re

from odoo import _, api, Command, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools.float_utils import float_compare
from odoo.addons.exim_workspace_ui.models.workspace import block,btn,fld

LIST, CASE="import_desk","import_case"
PURCHASING="purchase.group_purchase_user"
FINANCE="exim_quote_review.group_exim_finance"
INVOICE="account.group_account_invoice"
OPS="exim_export_operations.group_exim_operations"
TYPES=(("freight","Freight"),("insurance","Insurance"),("duty","Duty / broker estimate"),
       ("handling","Handling"),("other","Other"))
MODES=(("rfq","Create Import RFQ"),("link","Link Purchase Order"),("charge","Record Import Charge"))


def positive(value, label, cap=1000000000):
    if not math.isfinite(value) or not 0<value<=cap:
        raise UserError(_("%s must be positive and within the supported range.",label))
    return value


class ImportCase(models.Model):
    _name="exim.import.case"
    _description="Exim import case linked to one native purchase order"
    _order="id desc"

    purchase_id=fields.Many2one("purchase.order",required=True,index=True,ondelete="restrict")
    company_id=fields.Many2one(related="purchase_id.company_id",store=True,index=True)
    created_by=fields.Many2one("res.users",required=True,readonly=True)
    _purchase_once=models.Constraint("unique(purchase_id)","This purchase order is already in Import Desk.")

    def _related(self):
        self.ensure_one()
        po=self.purchase_id.sudo()
        if po.company_id!=self.env.company:
            raise AccessError(_("Select an import case in your current company."))
        lines=po.order_line.filtered(lambda l:not l.display_type and l.product_id and not l.is_downpayment)
        picks=po.picking_ids.filtered(lambda p:p.company_id==po.company_id and p.picking_type_code=="incoming" and
            p.move_ids.purchase_line_id.order_id==po)
        moves=lines.invoice_lines.move_id.filtered(lambda m:m.company_id==po.company_id and m.move_type in ("in_invoice","in_refund"))
        return po,lines,picks,moves

    def _current_status(self,po,lines,picks,moves):
        if po.state=="cancel": return "Cancelled","Purchasing",False
        if po.state in ("draft","sent","to approve"): return "RFQ / Approval","Purchasing",False
        if not picks: return "Incoming Receipt Missing","Operations",False
        precision=self.env["decimal.precision"].precision_get("Product Unit")
        received=any(l.qty_received>0 for l in lines)
        complete=bool(lines) and all(
            float_compare(l.qty_received,l.product_qty,precision_digits=precision)>=0 for l in lines)
        if not complete:
            return ("Partially Received" if received else "Awaiting Receipt"),"Operations",False
        if any(m.state=="draft" for m in moves): return "Draft Vendor Bill","Finance",True
        posted=moves.filtered(lambda m:m.state=="posted")
        if any(m.move_type=="in_refund" or m.payment_state=="reversed" for m in posted):
            return "Review Bill Correction","Finance",True
        if not posted or po.invoice_status=="to invoice": return "Ready for Vendor Bill","Finance",True
        for line in lines:
            qty=sum(x.product_uom_id._compute_quantity(x.quantity,line.uom_id,round=False)
                    for x in line.invoice_lines if x.move_id in posted and x.display_type=="product")
            if float_compare(qty,line.product_qty,precision_digits=precision)<0:
                return "Review Billed Quantities","Finance",True
        return "Receipt and Bill Matched","Complete",True


class ImportCharge(models.Model):
    _name="exim.import.charge"
    _description="Exim internal estimate or actual import cost"
    _order="cost_on desc,id desc"

    case_id=fields.Many2one("exim.import.case",required=True,index=True,ondelete="restrict")
    company_id=fields.Many2one(related="case_id.company_id",store=True,index=True)
    currency_id=fields.Many2one("res.currency",required=True)
    stage=fields.Selection([("estimate","Estimate"),("actual","Actual")],required=True)
    category=fields.Selection(TYPES,required=True)
    amount=fields.Monetary(required=True)
    reference=fields.Char(required=True)
    cost_on=fields.Date(required=True)
    recorded_by=fields.Many2one("res.users",required=True)
    _reference_once=models.Constraint("unique(case_id,stage,reference)","This cost reference is already recorded for this case and stage.")


class ImportWorkspace(models.AbstractModel):
    _inherit="exim.workspace.ui"

    def _import_roles(self):
        u=self.env.user
        if not u.has_group("base.group_user"):
            raise AccessError(_("Only internal users may use Import Desk."))
        return (u.has_group(PURCHASING),u.has_group(OPS),u.has_group(FINANCE) and u.has_group(INVOICE))

    def _roles(self):
        try:
            return super()._roles()
        except AccessError:
            if self.env.user.has_group("base.group_user") and self.env.user.has_group(PURCHASING):
                return dict(sales=False,finance=False,ops=False,account=False,admin=False,billing=False)
            raise

    @api.model
    def _import_case(self,ident):
        if not any(self._import_roles()) or type(ident) is not int or ident<1:
            raise AccessError(_("Import Desk requires an assigned import role."))
        c=self.env["exim.import.case"].search([("id","=",ident),("company_id","=",self.env.company.id)],limit=1)
        if not c:
            raise AccessError(_("This import case is outside your active company or unavailable."))
        return c

    @api.model
    def get_screen(self,page="desk",ident=None,term="",payer=""):
        buy,ops,billing=self._import_roles()
        if page not in (LIST,CASE):
            result=super().get_screen(page,ident,term,payer)
            if (buy or ops or billing) and not any(item["key"]==LIST for item in result["nav"]):
                result["nav"].append({"key":LIST,"label":"Import Desk"})
                if buy and not (result["is_sales"] or ops or billing):
                    result["role"]="Purchasing"
            return result
        if not (buy or ops or billing):
            raise AccessError(_("Import Desk requires Purchasing, Operations or Finance."))
        result=super().get_screen("desk")
        result["nav"].append({"key":LIST,"label":"Import Desk"})
        result.update(page=page,ident=ident,active=LIST,owner_scoped=True,actions=[],metrics=[])
        if buy and not (result["is_sales"] or ops or billing):
            result["role"]="Purchasing"
        if page==LIST:
            domain=[("company_id","=",self.env.company.id)]
            if term:
                domain+=["|",("purchase_id.name","ilike",str(term)[:80]),("purchase_id.partner_id.name","ilike",str(term)[:80])]
            cases=self.env["exim.import.case"].search(domain,limit=60)
            rows=[]
            for c in cases:
                po,lines,picks,moves=c._related()
                status,owner,bill_stage=c._current_status(po,lines,picks,moves)
                rows.append({"target":CASE,"id":c.id,"ref":po.name,"partner":po.partner_id.name,
                             "status":status,"owner":owner,"next":"Open Import Case",
                             "date":str(c.write_date.date()) if c.write_date else ""})
            result.update(title="Import Desk",subtitle="Inbound purchasing, receipt and vendor bills, separate from export orders.",
                          actions=[btn("Create Import RFQ","im_rfq"),btn("Link Purchase Order","im_link",True)] if buy else [],
                          queue=rows,queue_party_label="PO / Supplier")
            return result
        c=self._import_case(ident)
        po,lines,picks,moves=c._related()
        status,owner,bill_stage=c._current_status(po,lines,picks,moves)
        permitted_picks=self.env["stock.picking"].search([("id","in",picks.ids)]) if ops else self.env["stock.picking"]
        actions=[]
        if buy:
            actions.append(btn("Open Purchase Order","im_po",True))
            if po.state in ("draft","sent"):
                actions.append(btn("Confirm Purchase Order","im_confirm"))
        if billing and bill_stage and status=="Ready for Vendor Bill":
            actions.append(btn("Create Draft Vendor Bill","im_bill"))
        result.update(title="Import Case",ref=po.name,
            subtitle="Track the purchase reference, inbound quantities and vendor bill separately from exports.",
            queue_view=False,queue=[],detail=True,actions=[btn("All Import Cases","screen:import_desk",True)]+actions,
            main=[block("Purchase Order",pairs=[fld("Purchase reference",po.name),fld("Supplier",po.partner_id.name),
                      fld("Native state",dict(po._fields["state"]._description_selection(self.env)).get(po.state,po.state)),
                      fld("Currency",po.currency_id.name)]),
                  block("Received Quantities",heads=["Product","Ordered","Received","Unit"],
                        rows=[[l.product_id.display_name,f"{l.product_qty:g}",f"{l.qty_received:g}",l.uom_id.name] for l in lines]),
                  block("Inbound Receipts",heads=["Reference","Status","Backorder of"],
                        rows=[[p.name,dict(p._fields["state"]._description_selection(self.env)).get(p.state,p.state),
                               p.backorder_id.name or "—"] for p in picks],
                        actions=[btn("Open "+p.name,"im_receipt:"+str(p.id),True) for p in permitted_picks])],
            side=[block("Next Work",pill=status,pairs=[fld("Owner",owner)],
                        text="Use native Inventory for quantities and backorders. Receipt and bill matching does not mean payment.")])
        if billing:
            permitted_moves=self.env["account.move"].search([("id","in",moves.ids),("company_id","=",self.env.company.id)])
            result["main"].append(block("Vendor Bills",heads=["Reference","Posting Status","Type"],
                rows=[[m.name or "Draft",m.state,m.move_type] for m in permitted_moves],
                actions=[btn(("Post Draft Bill" if m.state=="draft" and m.move_type=="in_invoice" else "Open Bill "+(m.name or str(m.id))),
                        ("im_post:" if m.state=="draft" and m.move_type=="in_invoice" else "im_move:")+str(m.id),True)
                         for m in permitted_moves]))
        if buy or billing:
            charges=self.env["exim.import.charge"].search([("case_id","=",c.id),("company_id","=",self.env.company.id)])
            cur=po.currency_id.name
            est=sum(charges.filtered(lambda x:x.stage=="estimate").mapped("amount"))
            actual=sum(charges.filtered(lambda x:x.stage=="actual").mapped("amount"))
            comparable=all(line.currency_id==po.currency_id for line in lines.invoice_lines if line.move_id.state=="posted")
            bill_lines=lines.invoice_lines.filtered(lambda l:l.display_type=="product" and l.move_id.state=="posted" and l.move_id in moves)
            billed_value=sum(l.price_subtotal*(-1 if l.move_id.move_type=="in_refund" else 1) for l in bill_lines)
            landed=self._amount(cur,billed_value+actual) if (status=="Receipt and Bill Matched" and comparable and
                                                           any(x.stage=="actual" for x in charges)) else "Pending"
            result["main"].append(block("Internal Landed-Cost Tracking",pairs=[
                fld("Ordered value before tax",self._amount(cur,po.amount_untaxed)),
                fld("Estimated charges",self._amount(cur,est)),fld("Estimated landed total",self._amount(cur,po.amount_untaxed+est)),
                fld("Recorded actual charges",self._amount(cur,actual) if any(x.stage=="actual" for x in charges) else "Pending"),
                fld("Operational landed total",landed)],
                heads=["Kind","Category","Reference","Amount"],rows=[
                  [x.stage.title(),dict(TYPES)[x.category],x.reference,self._amount(x.currency_id.name,x.amount)] for x in charges],
                text="Before tax; a management figure, not stock valuation. Mixed bill currencies or unclosed quantities leave actual total pending.",
                actions=[btn("Record Import Charge","im_charge")] if status!="Cancelled" else []))
        return result

    @api.model
    def run_step(self,page,ident,key,data=None):
        if page not in (LIST,CASE):
            return super().run_step(page,ident,key,data)
        buy,ops,billing=self._import_roles()
        if page==LIST and buy and key in ("im_rfq","im_link"):
            return self._import_wizard({"mode":"rfq" if key=="im_rfq" else "link"},dict(MODES)["rfq" if key=="im_rfq" else "link"])
        c=self._import_case(ident)
        order,lines,picks,bills=c._related()
        real=self.env["purchase.order"].browse(order.id)
        status,owner,bill_stage=c._current_status(order,lines,picks,bills)
        if key=="im_charge" and (buy or billing) and status!="Cancelled":
            return self._import_wizard({"mode":"charge","case_id":c.id,"cost_on":fields.Date.context_today(self)},"Record Import Charge")
        if key=="im_po" and buy:
            real.check_access("read")
            return self._overlay({"type":"ir.actions.act_window","name":"Purchase Order","res_model":"purchase.order",
              "res_id":real.id,"views":[[self.env.ref("purchase.purchase_order_form").id,"form"]]})
        if key=="im_confirm" and buy and order.state in ("draft","sent"):
            real.check_access("write"); real.lock_for_update(); real.invalidate_recordset()
            if real.state not in ("draft","sent"):
                raise UserError(_("This order changed. Refresh Import Desk."))
            return self._overlay(real.button_confirm())
        if key=="im_bill" and billing and bill_stage and status=="Ready for Vendor Bill":
            real.check_access("read"); real.lock_for_update(); real.invalidate_recordset()
            new=c._related()
            if c._current_status(*new)[0]!="Ready for Vendor Bill":
                raise UserError(_("Refresh before creating a vendor bill."))
            return self._overlay(real.action_create_invoice())
        if type(key) is str and re.fullmatch(r"im_receipt:[1-9][0-9]{0,10}",key) and ops:
            pick=self.env["stock.picking"].search([("id","=",int(key.split(":")[1])),("id","in",picks.ids)],limit=1)
            if pick:
                return self._overlay({"type":"ir.actions.act_window","name":"Incoming Receipt","res_model":pick._name,
                    "res_id":pick.id,"views":[[self.env.ref("stock.view_picking_form").id,"form"]]})
        if type(key) is str and re.fullmatch(r"im_(move|post):[1-9][0-9]{0,10}",key) and billing:
            move=self.env["account.move"].search([("id","=",int(key.split(":")[1])),("id","in",bills.ids),
                                                   ("company_id","=",self.env.company.id)],limit=1)
            if move and key.startswith("im_post:") and bill_stage and move.move_type=="in_invoice" and move.state=="draft":
                move.check_access("write")
                res=move.action_post()
                return self._overlay(res) if isinstance(res,dict) else True
            if move and key.startswith("im_move:"):
                return self._overlay({"type":"ir.actions.act_window","name":"Vendor Bill","res_model":move._name,
                    "res_id":move.id,"views":[[self.env.ref("account.view_move_form").id,"form"]]})
        raise AccessError(_("This Import Desk action is not available to your role or record."))

    def _import_wizard(self,vals,title):
        w=self.env["exim.import.wizard"].create(vals)
        return self._overlay({"type":"ir.actions.act_window","name":title,"res_model":w._name,"res_id":w.id,
            "views":[[self.env.ref("exim_import_desk.import_wizard_form").id,"form"]]})


class ImportWizard(models.TransientModel):
    _name="exim.import.wizard"
    _description="Register an import purchase or landed-cost note"

    mode=fields.Selection(MODES,required=True)
    company_id=fields.Many2one("res.company",default=lambda self:self.env.company,readonly=True)
    purchase_id=fields.Many2one("purchase.order")
    case_id=fields.Many2one("exim.import.case",readonly=True)
    supplier_id=fields.Many2one("res.partner")
    product_id=fields.Many2one("product.product")
    rfq_currency_id=fields.Many2one("res.currency", string="Supplier Currency", default=lambda self:self.env.company.currency_id)
    quantity=fields.Float(default=1)
    price=fields.Float()
    expected_on=fields.Date()
    stage=fields.Selection([("estimate","Estimate"),("actual","Actual")])
    category=fields.Selection(TYPES)
    amount=fields.Float()
    reference=fields.Char()
    cost_on=fields.Date()
    case_currency_id=fields.Many2one(related="case_id.purchase_id.currency_id")

    def _create_draft_rfq(self):
        self.ensure_one()
        self.check_access("read")
        env=self.env
        if self.mode != "rfq" or not env["exim.workspace.ui"]._import_roles()[0]:
            raise AccessError(_("Purchasing access is required to create an import RFQ."))
        vendor=self.supplier_id.exists()
        product=self.product_id.exists()
        if not vendor or not product:
            raise UserError(_("Choose a supplier and a stock-tracked product."))
        vendor.check_access("read")
        product.check_access("read")
        if any(r.company_id and r.company_id!=env.company for r in (vendor,product)):
            raise AccessError(_("The supplier or product is outside your current company."))
        if not vendor.active or not product.active or not product.purchase_ok or not product.is_storable:
            raise UserError(_("Choose an active supplier and a stock-tracked purchasable product."))
        qty=positive(self.quantity,_("Quantity"),1000000)
        price=positive(self.price,_("Unit price"))
        currency=(self.rfq_currency_id or env.company.currency_id).exists()
        if not currency or not currency.active:
            raise UserError(_("Choose an active supplier currency."))
        when=self.expected_on or fields.Date.context_today(self)
        return env["purchase.order"].with_context(tracking_disable=True).create({
            "company_id":env.company.id,"partner_id":vendor.id,"user_id":env.uid,"currency_id":currency.id,
            "order_line":[Command.create({"product_id":product.id,"product_qty":qty,
                "uom_id":product.uom_id.id,"price_unit":price,"date_planned":fields.Datetime.to_datetime(when)})]})

    def _register_purchase(self, po):
        self.ensure_one()
        self.check_access("read")
        env=self.env
        if self.mode not in ("rfq","link") or not env["exim.workspace.ui"]._import_roles()[0] or po.company_id != env.company:
            raise AccessError(_("Purchasing access in the order company is required."))
        po.check_access("read")
        po.lock_for_update()
        po.invalidate_recordset()
        lines=po.order_line.filtered(lambda l:not l.display_type and not l.is_downpayment)
        if po.state=="cancel" or not lines or any(not l.product_id.is_storable or l.product_qty<=0 for l in lines):
            raise UserError(_("Link a non-cancelled PO with positive, stock-tracked goods lines only."))
        if env["exim.import.case"].search_count([("purchase_id","=",po.id)]):
            raise UserError(_("This purchase order is already in Import Desk."))
        return env["exim.import.case"].sudo().create({"purchase_id":po.id,"created_by":env.uid})

    def action_apply(self):
        self.ensure_one()
        self.check_access("read")
        env=self.env
        work=env["exim.workspace.ui"]
        buy,_ops,billing=work._import_roles()
        if self.mode in ("rfq","link"):
            if not buy:
                raise AccessError(_("Purchasing access is required to register an import PO."))
            if self.mode=="rfq":
                po=self._create_draft_rfq()
            else:
                po=env["purchase.order"].search([("id","=",self.purchase_id.id),("company_id","=",env.company.id)],limit=1)
                if not po:
                    raise AccessError(_("Choose a purchase order in your current company."))
            self._register_purchase(po)
        elif self.mode=="charge":
            if not (buy or billing):
                raise AccessError(_("Purchasing or Finance must record import charges."))
            case=work._import_case(self.case_id.id)
            case.lock_for_update()
            po=case.purchase_id.sudo()
            if po.state=="cancel":
                raise UserError(_("This import case is cancelled."))
            ref=(self.reference or "").strip()
            if not ref or len(ref)>120 or not self.category or not self.stage or not self.cost_on:
                raise UserError(_("Enter category, kind, date and an evidence reference."))
            if self.stage=="actual" and self.cost_on>fields.Date.context_today(self):
                raise UserError(_("Actual charges cannot have a future date."))
            amount=po.currency_id.round(positive(self.amount,_("Amount")))
            if not amount: raise UserError(_("The amount rounds to zero in the PO currency."))
            env["exim.import.charge"].sudo().create({"case_id":case.id,"currency_id":po.currency_id.id,
                "stage":self.stage,"category":self.category,"amount":amount,"reference":ref,
                "cost_on":self.cost_on,"recorded_by":env.uid})
        else:
            raise AccessError(_("This import action is not allowed."))
        self.unlink()
        return {"type":"ir.actions.act_window_close"}

