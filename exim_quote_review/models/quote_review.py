from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL

FINANCE = "exim_quote_review.group_exim_finance"
SALES = "sales_team.group_sale_salesman"
DUAL_SALES = "exim_quote_review.group_exim_dual_sales_finance"

SNAPSHOT_FIELDS = frozenset({
    "exim_review_requested_at", "exim_review_requester_id",
    "exim_review_activity_id", "exim_review_snapshot", "exim_finance_decision",
    "exim_finance_history", "exim_requested_reviewer_id",
})
COST_FIELDS = (
    ("exim_goods_cost", "Goods and packing"),
    ("exim_freight_cost", "Ocean freight"),
    ("exim_insurance_cost", "Cargo insurance"),
    ("exim_origin_cost", "Origin handling and documentation"),
    ("exim_other_cost", "Other seller-paid costs"),
)


def can_run_exim_sales(user):
    return user.has_group(SALES) and (not user.has_group(FINANCE) or user.has_group(DUAL_SALES))


class ResCompany(models.Model):
    _inherit = "res.company"

    exim_finance_user_id = fields.Many2one(
        "res.users", string="Exim Finance reviewer", groups="base.group_system",
        domain="[('share', '=', False), ('active', '=', True)]",
    )

    @api.constrains("exim_finance_user_id")
    def _check_exim_finance_user(self):
        for company in self:
            reviewer = company.sudo().exim_finance_user_id
            if reviewer and (
                not reviewer.active or reviewer.share or
                company not in reviewer.company_ids or not reviewer.has_group(FINANCE)
            ):
                raise ValidationError(_("Choose an active Exim Finance reviewer in this company."))


class SaleOrder(models.Model):
    _inherit = "sale.order"

    exim_trade_term = fields.Char(string="Trade term", groups=SALES)
    exim_route = fields.Char(string="Shipping route", groups=SALES)
    exim_goods_cost = fields.Monetary(string="Goods and packing", currency_field="currency_id", groups=SALES)
    exim_freight_cost = fields.Monetary(string="Ocean freight", currency_field="currency_id", groups=SALES)
    exim_insurance_cost = fields.Monetary(string="Cargo insurance", currency_field="currency_id", groups=SALES)
    exim_origin_cost = fields.Monetary(string="Origin handling and documentation", currency_field="currency_id", groups=SALES)
    exim_other_cost = fields.Monetary(string="Other seller-paid costs", currency_field="currency_id", groups=SALES)
    exim_costs_complete = fields.Boolean(string="Seller costs confirmed", groups=SALES)
    exim_review_requested_at = fields.Datetime(string="Exim review requested at", readonly=True, copy=False, groups=SALES)
    exim_review_requester_id = fields.Many2one("res.users", readonly=True, copy=False, groups=SALES)
    exim_review_activity_id = fields.Many2one("mail.activity", readonly=True, copy=False, ondelete="set null", groups=SALES)
    exim_review_snapshot = fields.Json(readonly=True, copy=False, groups=SALES)

    exim_finance_decision = fields.Selection(
        [("approved", "Approved"), ("changes", "Changes Requested")], readonly=True,
        copy=False, groups=SALES,
    )
    exim_finance_history = fields.Json(readonly=True, copy=False, groups=SALES)
    exim_requested_reviewer_id = fields.Many2one("res.users", readonly=True, copy=False, groups=SALES)
    exim_review_status = fields.Selection(
        [("draft", "Draft"), ("pending", "Pending Finance"), ("approved", "Approved"),
         ("changes", "Changes Requested"), ("stale", "Reapproval Required")],
        compute="_compute_exim_review_status", groups=SALES,
    )
    exim_last_finance_reason = fields.Text(compute="_compute_exim_review_status", groups=SALES)
    exim_can_decide = fields.Boolean(compute="_compute_exim_review_status", groups=SALES)
    exim_review_next_action = fields.Char(
        string="Next action", compute="_compute_exim_review_status", groups=SALES,
    )
    exim_review_decision_log = fields.Text(
        string="Decision history (UTC)", compute="_compute_exim_review_status", groups=SALES,
    )

    exim_total_seller_cost = fields.Monetary(
        string="Total seller cost", currency_field="currency_id", compute="_compute_exim_totals", groups=SALES,
    )
    exim_quoted_contribution = fields.Monetary(
        string="Quoted contribution", currency_field="currency_id", compute="_compute_exim_totals", groups=SALES,
    )
    exim_quoted_margin = fields.Float(
        string="Quoted margin (%)", compute="_compute_exim_totals", digits=(16, 2), groups=SALES,
    )
    exim_margin_available = fields.Boolean(compute="_compute_exim_totals", groups=SALES)

    @api.depends("amount_untaxed", "currency_id", "exim_costs_complete", *(name for name, _ in COST_FIELDS))
    def _compute_exim_totals(self):
        for order in self:
            rounded = order.currency_id.round if order.currency_id else lambda value: value
            costs = rounded(sum(rounded(order[name]) for name, _ in COST_FIELDS))
            revenue = rounded(order.amount_untaxed)
            available = bool(order.exim_costs_complete and revenue > 0)
            order.exim_total_seller_cost = costs
            order.exim_quoted_contribution = rounded(revenue - costs) if available else 0
            order.exim_quoted_margin = (order.exim_quoted_contribution / revenue * 100) if available else 0
            order.exim_margin_available = available

    @api.depends_context("uid")
    @api.depends(
        "state", "exim_review_requested_at", "exim_review_requester_id", "exim_requested_reviewer_id",
        "exim_finance_decision", "exim_finance_history", "exim_review_snapshot",
        "company_id.exim_finance_user_id", "partner_id", "currency_id", "amount_untaxed",
        "exim_trade_term", "exim_route", "exim_costs_complete", "exim_goods_cost", "exim_freight_cost",
        "exim_insurance_cost", "exim_origin_cost", "exim_other_cost",
        "order_line.product_id", "order_line.product_uom_id", "order_line.product_uom_qty",
        "order_line.price_unit", "order_line.price_subtotal", "order_line.name"
    )
    def _compute_exim_review_status(self):
        for order in self:
            decision = order.exim_finance_decision
            if decision == "approved":
                status = "approved" if order._exim_matches_snapshot() else "stale"
            elif decision == "changes":
                status = "changes"
            else:
                status = "pending" if order.exim_review_requested_at else "draft"
            history = order.exim_finance_history or []
            order.exim_review_status = status
            order.exim_last_finance_reason = (history[-1].get("reason") or "") if history else ""
            reviewer = order.exim_requested_reviewer_id or order.company_id.sudo().exim_finance_user_id
            order.exim_can_decide = bool(
                status == "pending" and order.state in ("draft", "sent")
                and reviewer == self.env.user and order.exim_review_requester_id != self.env.user
                and self.env.user.has_group(FINANCE) and order.company_id in self.env.companies
            )

            if order.state == "cancel":
                hint = _("Cancelled. No further approval actions are available.")
            elif order.state == "sale":
                hint = _("Open the linked delivery or invoice to continue.")
            elif status == "pending":
                hint = _("Approve or request changes.") if order.exim_can_decide else _("Waiting for the assigned Finance reviewer.")
            elif status == "approved":
                hint = _("Confirm this quotation to create the sales order.")
            elif status in ("changes", "stale"):
                hint = _("Review the changes and request Finance approval again.")
            else:
                hint = _("Complete the trade details and seller costs before requesting approval.")
            order.exim_review_next_action = hint
            labels = {"approved": _("Approved"), "changes": _("Changes requested")}
            order.exim_review_decision_log = "\n".join(
                "%s · %s%s" % (item.get("decided_at") or "", labels.get(item.get("decision"), ""),
                              " · " + item["reason"] if item.get("reason") else "")
                for item in history
            ) or False

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and (any(SNAPSHOT_FIELDS.intersection(v) for v in vals_list)
                or any(f"default_{name}" in self.env.context for name in SNAPSHOT_FIELDS)):
            raise AccessError(_("Review metadata can only be written by the Exim workflow."))
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and SNAPSHOT_FIELDS.intersection(vals):
            raise AccessError(_("Review metadata can only be written by the Exim workflow."))
        return super().write(vals)

    def _exim_check(self, operation):
        self.ensure_one()
        if not self.env.user.has_group(SALES) or not self.exists():
            raise AccessError(_("You cannot access this quotation."))
        if operation == "write" and not self.env.su and not can_run_exim_sales(self.env.user):
            raise AccessError(_("This action requires the Exim Sales role."))
        self.check_access(operation)
        if self.company_id not in self.env.companies:
            raise AccessError(_("This quotation belongs to another company."))

    def _exim_payload(self):
        self.ensure_one()
        currency = self.currency_id
        costs = [{"name": label, "amount": currency.round(self[name])} for name, label in COST_FIELDS]
        seller_cost = currency.round(sum(item["amount"] for item in costs))
        sales = currency.round(self.amount_untaxed)
        contribution = currency.round(sales - seller_cost)
        lines = [{
            "id": line.id, "name": line.product_id.display_name or line.name,
            "quantity": line.product_uom_qty, "unit": line.product_uom_id.name,
            "unit_price": line.price_unit, "subtotal": line.price_subtotal,
        } for line in self.order_line if not line.display_type and line.product_id]
        return {
            "id": self.id, "reference": self.name, "buyer": self.partner_id.display_name,
            "trade_term": self.exim_trade_term or "", "route": self.exim_route or "",
            "currency": currency.name, "selling": sales, "seller_cost": seller_cost,
            "contribution": contribution, "margin": contribution / sales * 100 if sales else None,
            "costs": costs, "lines": lines, "costs_complete": self.exim_costs_complete,
            "requested": bool(self.exim_review_requested_at), "state": self.state,
            "requested_at": fields.Datetime.to_string(self.exim_review_requested_at),
            "review_allowed": bool(self.state in ("draft", "sent")
                and not self.exim_review_requested_at and self.has_access("write") and can_run_exim_sales(self.env.user)),
        }

    def _exim_snapshot_values(self):
        self.ensure_one()
        payload = self._exim_payload()
        return {
            **{key: payload[key] for key in (
                "reference", "currency", "trade_term", "route", "selling",
                "seller_cost", "contribution", "margin", "lines", "costs",
            )},
            "partner_id": self.partner_id.id,
        }

    def _exim_matches_snapshot(self):
        self.ensure_one()
        return bool(self.exim_costs_complete and self._exim_snapshot_values() == self.exim_review_snapshot)

    def _exim_lock(self):
        self.ensure_one()
        self.env.flush_all()
        self.env.cr.execute(SQL("SELECT id FROM sale_order WHERE id = %s FOR UPDATE", self.id))
        self.invalidate_recordset()
        self.env["sale.order.line"].invalidate_model()

    def _exim_finance_decide(self, decision, reason=None):
        self._exim_check("read")
        self._exim_lock()
        self._exim_check("read")
        reviewer = self.exim_requested_reviewer_id or self.company_id.sudo().exim_finance_user_id
        if (not self.env.user.has_group(FINANCE) or reviewer != self.env.user
                or self.exim_review_requester_id == self.env.user):
            raise AccessError(_("Only the assigned Finance reviewer may decide this request."))
        return self._exim_record_finance_decision(decision, reason, reviewer, self.env.user)

    def _exim_record_finance_decision(self, decision, reason, reviewer, actor, coverage=None):
        """Internal writer; callers must lock and authorize the exact record first."""
        self.ensure_one()
        if decision not in ("approved", "changes"):
            raise UserError(_("Choose a supported Finance decision."))
        if not self.exim_review_requested_at or self.exim_finance_decision or self.state not in ("draft", "sent"):
            raise UserError(_("There is no pending Finance review for this quotation."))
        if decision == "approved" and not self._exim_matches_snapshot():
            raise UserError(_("The quotation differs from the submitted snapshot. Request changes and have Sales resubmit."))
        if decision == "changes" and not (reason or "").strip():
            raise UserError(_("Enter a reason for requesting changes."))
        task = self.exim_review_activity_id.sudo()
        self.sudo().write({
            "exim_finance_decision": decision,
            "exim_finance_history": [*(self.exim_finance_history or []), {
                "decision": decision, "reason": (reason or "").strip(),
                "reviewer_id": actor.id, "requester_id": self.exim_review_requester_id.id,
                "requested_at": fields.Datetime.to_string(self.exim_review_requested_at),
                "decided_at": fields.Datetime.to_string(fields.Datetime.now()),
                "snapshot": self.exim_review_snapshot,
                **({"coverage": coverage} if coverage else {}),
            }],
            "exim_review_activity_id": False,
        })
        if (task.exists() and task.res_model == self._name and task.res_id == self.id
                and task.user_id == reviewer
                and task.activity_type_id == self.env.ref("exim_quote_review.activity_type_finance_review")):
            # The decision and original snapshot are retained on the order. Removing
            # only this pending internal activity avoids posting to buyer followers.
            task.unlink()
        return True

    def action_exim_finance_approve(self):
        return self._exim_finance_decide("approved")

    def action_exim_open_changes(self):
        self._exim_check("read")
        if not self.exim_can_decide:
            raise AccessError(_("Only the assigned Finance reviewer may request changes."))
        return {
            "type": "ir.actions.act_window", "name": _("Request Changes"),
            "res_model": "exim.finance.changes", "view_mode": "form", "target": "new",
            "context": {"default_order_id": self.id},
        }

    def action_exim_submit_review(self):
        self.action_exim_request_approval()
        return True

    def _exim_requires_finance(self):
        self.ensure_one()
        return bool(self.exim_trade_term or self.exim_route or self.exim_review_requested_at)

    def _exim_check_export_confirmation(self):
        for order in self.sudo():
            if order._exim_requires_finance():
                if order.exim_finance_decision != "approved" or not order._exim_matches_snapshot():
                    raise UserError(_("Current Exim Finance approval is required before confirming the quotation."))

    def action_confirm(self):
        self.check_access("write")
        if not self.env.su and not can_run_exim_sales(self.env.user) and any(
                order._exim_requires_finance() for order in self.sudo()):
            raise AccessError(_("Only Exim Sales may confirm an export quotation."))
        self._exim_check_export_confirmation()
        return super().action_confirm()

    def get_exim_quote_review(self):
        self._exim_check("read")
        return self._exim_payload()

    def action_exim_open_quote_review(self):
        self._exim_check("read")
        return {
            "type": "ir.actions.client", "tag": "exim_quote_review.screen",
            "name": _("Quote Review"), "target": "fullscreen", "params": {"order_id": self.id},
        }

    def action_exim_request_approval(self):
        self._exim_check("write")
        self._exim_lock()
        self._exim_check("write")
        if self.exim_review_requested_at and not self.exim_finance_decision:
            return self._exim_payload()
        if self.exim_finance_decision == "approved" and self._exim_matches_snapshot():
            return self._exim_payload()
        if self.state not in ("draft", "sent"):
            raise UserError(_("Only draft or sent quotations can be submitted for review."))
        payload = self._exim_payload()
        if (not self.exim_costs_complete or not payload["lines"] or payload["selling"] <= 0
                or any(self[name] < 0 for name, _label in COST_FIELDS)
                or not (self.exim_trade_term or "").strip() or not (self.exim_route or "").strip()):
            raise UserError(_("Enter the trade term and route, confirm seller costs, and add a positive quotation."))
        reviewer = self.company_id.sudo().exim_finance_user_id
        if (not reviewer or not reviewer.active or reviewer.share
                or self.company_id not in reviewer.company_ids or not reviewer.has_group(FINANCE)):
            raise UserError(_("Ask an administrator to configure an active Exim Finance reviewer for this company."))
        if reviewer == self.env.user:
            raise UserError(_("Select a Finance reviewer other than the person submitting the quotation."))
        if not self.with_user(reviewer).with_context(allowed_company_ids=[self.company_id.id]).with_company(self.company_id).has_access("read"):
            raise UserError(_("The configured Finance reviewer cannot read this quotation."))
        # Odoo sends an assignment notification only when the assignee differs from
        # the creator's environment user; use the reviewer for this internal task.
        task = self.env["mail.activity"].with_user(reviewer).sudo().with_context(
            mail_activity_quick_update=False,
        ).create({
            "res_model_id": self.env["ir.model"]._get_id("sale.order"),
            "res_id": self.id,
            "activity_type_id": self.env.ref("exim_quote_review.activity_type_finance_review").id,
            "user_id": reviewer.id,
            "summary": _("Review Exim quotation costs"),
            "date_deadline": fields.Date.context_today(self),
        })
        self.sudo().write({
            "exim_review_requested_at": fields.Datetime.now(),
            "exim_review_requester_id": self.env.uid,
            "exim_review_activity_id": task.id,
            "exim_finance_decision": False,
            "exim_requested_reviewer_id": reviewer.id,
            "exim_review_snapshot": self._exim_snapshot_values(),
        })
        return self._exim_payload()


class EximFinanceChanges(models.TransientModel):
    _name = "exim.finance.changes"
    _description = "Request changes to an Exim quotation"

    order_id = fields.Many2one("sale.order", string="Quotation", required=True, readonly=True)
    reason = fields.Text(required=True)

    def action_request_changes(self):
        self.ensure_one()
        self.order_id._exim_finance_decide("changes", self.reason)
        return {"type": "ir.actions.act_window_close"}
