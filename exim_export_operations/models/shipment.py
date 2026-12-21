from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

OPS = "exim_export_operations.group_exim_operations"
FINANCE = "exim_quote_review.group_exim_finance"
SALES = "sales_team.group_sale_salesman"
DECLARED_STATES = (
    ("planned", "Planned"),
    ("booked", "Booked"),
    ("in_transit", "In Transit"),
    ("delivered", "Delivered"),
)
STAMP_BY_STATE = {
    "booked": "exim_booked_at", "in_transit": "exim_dispatched_at", "delivered": "exim_delivered_at",
}
MILESTONE_FIELDS = {"exim_milestone", *STAMP_BY_STATE.values()}
EDITABLE_FIELDS = {"exim_transport_reference", "exim_actual_seller_cost", "exim_actual_costs_confirmed"}


class StockPicking(models.Model):
    _inherit = "stock.picking"

    exim_order_reference = fields.Char(related="sale_id.name", string="Sales order")
    exim_trade_term = fields.Char(related="sale_id.exim_trade_term", groups=OPS)
    exim_inquiry_reference = fields.Char(related="sale_id.exim_inquiry_reference", groups=OPS)
    exim_currency_id = fields.Many2one("res.currency", related="sale_id.currency_id", groups=OPS)
    exim_is_export_delivery = fields.Boolean(compute="_compute_exim_is_export_delivery", compute_sudo=True)
    exim_transport_reference = fields.Char(string="Transport document reference", copy=False, groups=OPS)
    exim_milestone = fields.Selection(DECLARED_STATES, required=True, default="planned", readonly=True, copy=False, groups=OPS)
    exim_booked_at = fields.Datetime(string="Booked at", readonly=True, copy=False, groups=OPS)
    exim_dispatched_at = fields.Datetime(string="Dispatched at", readonly=True, copy=False, groups=OPS)
    exim_delivered_at = fields.Datetime(string="Delivered at", readonly=True, copy=False, groups=OPS)
    exim_actual_seller_cost = fields.Monetary(
        string="Actual seller cost (order currency)", currency_field="exim_currency_id", copy=False, groups=OPS,
    )
    exim_actual_costs_confirmed = fields.Boolean(string="Actual costs complete", copy=False, groups=OPS)

    @api.depends("picking_type_code", "sale_id.exim_finance_decision", "sale_id.state")
    def _compute_exim_is_export_delivery(self):
        for picking in self:
            order = picking.sale_id
            picking.exim_is_export_delivery = bool(
                picking.picking_type_code == "outgoing" and order.state == "sale"
                and order.exim_finance_decision == "approved"
            )

    def _check_exim_operator(self):
        self.ensure_one()
        self.check_access("write")
        if (not self.env.user.has_group(OPS) or self.company_id not in self.env.companies):
            raise AccessError(_("Only shipment operators in this company may record Exim milestones."))
        if not self.exim_is_export_delivery or self.state == "cancel":
            raise UserError(_("Select an active outbound delivery linked to an approved export order."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and (any((MILESTONE_FIELDS | EDITABLE_FIELDS).intersection(v) for v in vals_list)
                or any("default_" + name in self.env.context for name in MILESTONE_FIELDS | EDITABLE_FIELDS)):
            raise AccessError(_("Record export shipment details after creating a linked delivery."))
        return super().create(vals_list)

    def write(self, values):
        if not self.env.su:
            if MILESTONE_FIELDS.intersection(values):
                raise AccessError(_("Record shipment milestones using the workflow buttons."))
            if EDITABLE_FIELDS.intersection(values):
                for picking in self:
                    picking._check_exim_operator()
        return super().write(values)

    @api.constrains("exim_actual_seller_cost")
    def _check_exim_actual_cost(self):
        if any(p.exim_actual_seller_cost < 0 for p in self.sudo()):
            raise ValidationError(_("Actual seller cost cannot be negative."))

    def _exim_transition(self, current, target):
        self._check_exim_operator()
        self.lock_for_update()
        self.invalidate_recordset(["exim_milestone", "exim_transport_reference", "state"])
        self._check_exim_operator()
        if self.exim_milestone != current:
            raise UserError(_("This shipment has already moved to another milestone."))
        if target == "booked" and not (self.exim_transport_reference or "").strip():
            raise UserError(_("Enter the transport document reference before booking."))
        if target == "in_transit" and self.state != "done":
            raise UserError(_("Validate the Inventory delivery before marking it in transit."))
        self.sudo().write({"exim_milestone": target, STAMP_BY_STATE[target]: fields.Datetime.now()})
        return True

    def action_exim_book_shipment(self):
        return self._exim_transition("planned", "booked")

    def action_exim_dispatch_shipment(self):
        return self._exim_transition("booked", "in_transit")

    def action_exim_deliver_shipment(self):
        return self._exim_transition("in_transit", "delivered")


class SaleOrder(models.Model):
    _inherit = "sale.order"

    exim_actual_cost_total = fields.Monetary(
        string="Recorded actual seller costs", currency_field="currency_id", compute="_compute_exim_actuals", groups=SALES,
    )
    exim_actual_costs_complete = fields.Boolean(
        string="All shipment costs complete", compute="_compute_exim_actuals", groups=SALES,
    )
    exim_actual_contribution = fields.Monetary(
        string="Actual contribution at quoted revenue", currency_field="currency_id",
        compute="_compute_exim_actuals", groups=SALES,
    )
    exim_approved_seller_cost = fields.Monetary(
        string="Approved seller costs", currency_field="currency_id", compute="_compute_exim_actuals", groups=SALES,
    )
    exim_approved_contribution = fields.Monetary(
        string="Approved contribution", currency_field="currency_id", compute="_compute_exim_actuals", groups=SALES,
    )

    @api.depends(
        "currency_id", "exim_review_snapshot", "exim_finance_decision", "picking_ids.state",
        "picking_ids.picking_type_code", "picking_ids.exim_milestone",
        "picking_ids.exim_actual_seller_cost", "picking_ids.exim_actual_costs_confirmed",
    )
    def _compute_exim_actuals(self):
        for order in self:
            # Assistance-only aggregation from the same order/company. No unrelated shipment
            # or document details are elevated into the Sales form.
            pickings = order.sudo().picking_ids.filtered(lambda p:
                p.company_id == order.company_id and p.state != "cancel" and p.picking_type_code == "outgoing")
            snap = order.exim_review_snapshot if order.exim_finance_decision == "approved" else {}
            recorded = sum(pickings.mapped("exim_actual_seller_cost"))
            complete = bool(snap and pickings and all(
                p.exim_actual_costs_confirmed and p.exim_milestone == "delivered" for p in pickings))
            order.exim_actual_cost_total = recorded
            order.exim_actual_costs_complete = complete
            order.exim_approved_seller_cost = (snap or {}).get("seller_cost", 0)
            order.exim_approved_contribution = (snap or {}).get("contribution", 0)
            order.exim_actual_contribution = snap["selling"] - recorded if complete else 0

    def _create_invoices(self, final=False, grouped=False):
        export_orders = self.sudo().filtered(lambda order: order.exim_finance_decision == "approved")
        if export_orders and not self.env.su:
            if (not self.env.user.has_group(FINANCE)
                    or not self.env.user.has_group("account.group_account_invoice")):
                raise AccessError(_("Only an Exim Finance reviewer with invoicing access can invoice this export order."))
            self.check_access("read")
        return super()._create_invoices(final=final, grouped=grouped)


class AccountMove(models.Model):
    _inherit = "account.move"

    exim_inquiry_references = fields.Char(
        string="Export inquiry references", compute="_compute_exim_inquiry_references",
        groups="account.group_account_invoice",
    )

    @api.depends("invoice_line_ids.sale_line_ids.order_id.opportunity_id.exim_inquiry_reference")
    def _compute_exim_inquiry_references(self):
        for invoice in self:
            orders = invoice.sudo().invoice_line_ids.sale_line_ids.order_id.filtered(
                lambda order: order.company_id == invoice.company_id)
            invoice.exim_inquiry_references = ", ".join(sorted(set(filter(
                None, orders.mapped("exim_inquiry_reference")))))
