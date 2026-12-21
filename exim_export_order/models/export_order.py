from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.exim_export_operations.models.shipment import FINANCE, OPS, SALES
from odoo.addons.exim_quote_review.models.quote_review import can_run_exim_sales

ACCOUNT = "account.group_account_invoice"


def window(records, title):
    """Open only records accessible to the current user, under normal ACLs."""
    if not records:
        raise UserError(_("No accessible record is available for this step."))
    records.check_access("read")
    action = {
        "type": "ir.actions.act_window", "name": title,
        "res_model": records._name, "target": "current",
    }
    if len(records) == 1:
        action.update(views=[(False, "form")], res_id=records.id)
    else:
        action.update(views=[(False, "list"), (False, "form")], domain=[("id", "in", records.ids)])
    return action


class SaleOrder(models.Model):
    _inherit = "sale.order"

    exim_workspace = fields.Boolean(compute="_compute_exim_workspace", groups=SALES)
    exim_workspace_stage = fields.Char(compute="_compute_exim_workspace", groups=SALES)
    exim_workspace_status = fields.Char(compute="_compute_exim_workspace", groups=SALES)
    exim_workspace_next = fields.Char(compute="_compute_exim_workspace", groups=SALES)
    exim_workspace_owner = fields.Char(compute="_compute_exim_workspace", groups=SALES)
    exim_workspace_cta = fields.Selection([
        ("submit", "Request Approval"), ("approve", "Approve"),
        ("confirm", "Confirm Sales Order"), ("shipment", "Open Shipment"),
        ("invoice_create", "Create Invoice"), ("invoice_open", "Open Invoice"),
        ("invoice_post", "Open Invoice to Post"), ("payment", "Open Invoice for Payment"),
    ], compute="_compute_exim_workspace", groups=SALES)

    def _exim_workspace_related(self):
        self.ensure_one()
        # Display stage only, from records linked to this order and the same company.
        # The elevated records are never returned to the client or used for writes.
        source = self.sudo()
        pickings = source.picking_ids.filtered(lambda p:
            p.company_id == source.company_id and p.picking_type_code == "outgoing" and p.state != "cancel")
        invoices = source.invoice_ids.filtered(lambda i:
            i.company_id == source.company_id and i.move_type == "out_invoice" and i.state != "cancel")
        return pickings, invoices

    @api.depends("exim_review_status", "exim_can_decide", "exim_costs_complete", "exim_inquiry_reference",
                 "exim_trade_term", "exim_route", "state", "invoice_status",
                 "picking_ids.state", "picking_ids.exim_milestone", "picking_ids.exim_actual_costs_confirmed",
                 "invoice_ids.state", "invoice_ids.payment_state")
    @api.depends_context("uid", "company")
    def _compute_exim_workspace(self):
        for order in self:
            # Read only the classification; Finance need not have access to the CRM lead.
            visible = order.sudo()._exim_requires_finance()
            stage, state, follow, owner, cta = order._exim_workspace_step() if visible else (False,) * 5
            order.exim_workspace = visible
            order.exim_workspace_stage = stage
            order.exim_workspace_status = state
            order.exim_workspace_next = follow
            order.exim_workspace_owner = owner
            order.exim_workspace_cta = cta

    def _exim_workspace_step(self):
        self.ensure_one()
        user = self.env.user
        ops = user.has_group(OPS)
        billing = user.has_group(FINANCE) and user.has_group(ACCOUNT)
        review = self.exim_review_status
        if self.state == "cancel":
            return _("Closed"), _("Cancelled"), _("No action required."), False, False
        if self.state in ("draft", "sent"):
            if review == "pending":
                return _("Approval"), _("Pending Finance Review"), _("Review costs and approve or request changes."), _("Finance"), "approve" if self.exim_can_decide else False
            if review == "approved":
                return _("Approval"), _("Approved"), _("Confirm the quotation to create the sales order."), _("Sales"), "confirm" if can_run_exim_sales(user) else False
            if not self.exim_costs_complete or not self.exim_trade_term or not self.exim_route or not self.order_line:
                return _("Quotation"), _("Quote Preparation"), _("Complete products, trade details and seller costs in Quote Review."), _("Sales"), False
            label = {"changes": _("Changes Requested"), "stale": _("Reapproval Required")}.get(review, _("Ready for Review"))
            return _("Quotation"), label, _("Request Finance approval for this quotation."), _("Sales"), "submit" if can_run_exim_sales(user) else False
        pickings, invoices = self._exim_workspace_related()
        awaiting = pickings.filtered(lambda p: p.exim_milestone != "delivered")
        if awaiting:
            marks = dict(self.env["stock.picking"]._fields["exim_milestone"].selection)
            milestones = set(awaiting.mapped("exim_milestone"))
            label = _(marks[next(iter(milestones))]) if len(milestones) == 1 else _("Shipments in Progress")
            return _("Shipment"), label, _("Continue the next shipment milestone."), _("Operations"), "shipment" if ops else False
        if not pickings and self.order_line.filtered(lambda line: not line.display_type and line.product_id.type == "consu"):
            return _("Shipment"), _("No Outbound Delivery"), _("Check the delivery setup before invoicing."), _("Operations"), False
        if invoices.filtered(lambda i: i.state == "draft"):
            return _("Payment"), _("Draft Invoice"), _("Review and post the draft invoice."), _("Finance"), "invoice_post" if billing else False
        if invoices.filtered(lambda i: i.payment_state not in ("paid", "in_payment", "reversed")):
            partial = any(i.payment_state == "partial" for i in invoices)
            return _("Payment"), _("Partially Paid") if partial else _("Awaiting Payment"), _("Register or reconcile payment on the invoice."), _("Finance"), "payment" if billing else False
        if self.invoice_status == "to invoice":
            return _("Payment"), _("Ready to Invoice"), _("Create the customer invoice."), _("Finance"), "invoice_create" if billing else False
        if invoices.filtered(lambda i: i.payment_state == "in_payment"):
            return _("Payment"), _("Payment in Progress"), _("Complete bank reconciliation to confirm payment."), _("Finance"), "invoice_open" if billing else False
        if invoices and all(i.payment_state == "paid" for i in invoices):
            if pickings.filtered(lambda p: not p.exim_actual_costs_confirmed):
                return _("Payment"), _("Paid"), _("Record and confirm remaining actual seller costs."), _("Operations"), "shipment" if ops else False
            return _("Payment"), _("Paid"), _("Workflow complete."), False, False
        if invoices.filtered(lambda i: i.payment_state == "reversed"):
            return _("Payment"), _("Invoice Reversed"), _("Review the reversed invoice and any replacement."), _("Finance"), "invoice_open" if billing else False
        return _("Payment"), _("Not Ready to Invoice"), _("Review the delivered and invoiceable quantities."), _("Finance"), False

    def action_exim_workspace_next(self):
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group(SALES) or not self.exim_workspace or self.company_id not in self.env.companies:
            raise UserError(_("This workspace is not available for the current order."))
        step = self._exim_workspace_step()[-1]
        if step == "submit":
            return self.action_exim_submit_review()
        if step == "approve":
            return self.action_exim_finance_approve()
        if step == "confirm":
            return self.action_confirm()
        if step == "invoice_create":
            return {
                "type": "ir.actions.act_window", "name": _("Create Invoice"),
                "res_model": "sale.advance.payment.inv", "views": [(False, "form")], "target": "new",
                "context": {"active_model": "sale.order", "active_id": self.id, "active_ids": self.ids},
            }
        pickings, invoices = self._exim_workspace_related()
        if step == "shipment":
            candidates = pickings.filtered(lambda p: p.exim_milestone != "delivered" or not p.exim_actual_costs_confirmed)
            return window(self.env["stock.picking"].search([("id", "in", candidates.ids)]), _("Export Shipment"))
        if step in ("invoice_open", "invoice_post", "payment"):
            if step == "invoice_post":
                invoices = invoices.filtered(lambda i: i.state == "draft")
            elif step == "payment":
                invoices = invoices.filtered(lambda i: i.payment_state not in ("paid", "in_payment", "reversed"))
            return window(self.env["account.move"].search([("id", "in", invoices.ids)]), _("Customer Invoice"))
        raise UserError(_("There is no action for your role at this step. Refresh the order to check its status."))
