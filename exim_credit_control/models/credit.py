from collections import defaultdict
import math
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

FINANCE = "exim_quote_review.group_exim_finance"
BILLING = "account.group_account_invoice"


class CreditPolicy(models.Model):
    _name = "exim.credit.policy"
    _description = "EXIM buyer credit policy"
    _inherit = ["mail.thread"]
    _rec_name = "partner_id"
    _check_company_auto = True

    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company, readonly=True)
    partner_id = fields.Many2one("res.partner", required=True, check_company=True, tracking=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    limit_amount = fields.Monetary(required=True, tracking=True, default=0)
    block_overdue = fields.Boolean(default=False, tracking=True)
    reason = fields.Text(required=True, tracking=True)
    confirmation_serial = fields.Integer(default=0, readonly=True, copy=False)
    _unique_buyer = models.Constraint("UNIQUE(company_id, partner_id)", "A buyer can have one credit policy per company.")

    @api.constrains("limit_amount", "partner_id", "reason")
    def _check_policy(self):
        for row in self:
            if not math.isfinite(row.limit_amount) or row.limit_amount < 0:
                raise ValidationError(_("Credit limit must be nonnegative and finite."))
            if row.partner_id != row.partner_id.commercial_partner_id:
                raise ValidationError(_("Select the commercial buyer, not its contact."))
            if not (row.reason or "").strip():
                raise ValidationError(_("Document the reason for the credit policy."))

    @api.model
    def _check_manager(self, company):
        if self.env.su:
            return
        if company != self.env.company or not self.env.user.has_group(FINANCE) or not self.env.user.has_group(BILLING) or company.sudo().exim_finance_user_id.id != self.env.uid:
            raise AccessError(_("Only the assigned Finance reviewer with Billing access may manage credit in the active company."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals.setdefault("company_id", self.env.company.id)
            self._check_manager(self.env["res.company"].browse(vals["company_id"]))
        return super().create(vals_list)

    def write(self, vals):
        for row in self:
            self._check_manager(row.company_id)
        if {"company_id", "partner_id", "confirmation_serial"} & vals.keys():
            raise AccessError(_("The company and buyer of a credit policy cannot be reassigned."))
        if {"limit_amount", "block_overdue"} & vals.keys() and not (vals.get("reason") or "").strip():
            raise ValidationError(_("Provide a reason when changing the policy."))
        return super().write(vals)

    def _convert(self, amount, currency, date):
        self.ensure_one()
        company = self.company_id
        if currency.is_zero(amount):
            return 0.0
        if currency != company.currency_id:
            # Ask the same native root-company resolver used by _convert, and
            # reject a missing rate or fallback from a future date.
            rate, rate_date = currency._get_rates(company, date)[currency.id]
            if not rate_date or rate_date > date or not math.isfinite(rate) or rate <= 0:
                raise UserError(_("Missing recorded currency rate for %s on %s.", currency.name, date))
        return currency._convert(amount, company.currency_id, company, date)

    def _exposure(self):
        """Internal calculation; no public RPC method. All amounts are in company currency."""
        self.ensure_one()
        company = self.company_id
        buyer = self.partner_id
        today = fields.Date.context_today(self)
        aml = self.env["account.move.line"].sudo().with_company(company).search([
            ("company_id", "=", company.id), ("parent_state", "=", "posted"),
            ("account_id.account_type", "=", "asset_receivable"),
            ("partner_id.commercial_partner_id", "=", buyer.id),
            ("reconciled", "=", False),
        ])
        receivables = max(0, sum(aml.mapped("amount_residual")))
        aging = dict.fromkeys(("Current", "1–30 days", "31–60 days", "61–90 days", "90+ days"), 0.0)
        for line in aml.filtered(lambda rec: rec.amount_residual > 0):
            days = (today - (line.date_maturity or line.date)).days
            bucket = "Current" if days <= 0 else "1–30 days" if days <= 30 else "31–60 days" if days <= 60 else "61–90 days" if days <= 90 else "90+ days"
            aging[bucket] += line.amount_residual
        overdue = sum(value for key, value in aging.items() if key != "Current")
        orders = self.env["sale.order"].sudo().with_company(company).search([
            ("company_id", "=", company.id), ("partner_id.commercial_partner_id", "=", buyer.id),
            ("state", "=", "sale"),
        ])
        unbilled = 0.0
        ambiguous = False
        for order in orders:
            # Derive remaining order value in order currency, revalued at today's recorded rate.
            total = order.amount_total
            posted = order.order_line.invoice_lines.filtered(lambda l:
                l.company_id == company and l.move_id.state == "posted" and l.move_id.move_type in ("out_invoice", "out_refund"))
            for line in posted:
                # Never allocate a shared invoice line to more than one sales order.
                if (len(line.sale_line_ids.order_id) != 1 or line.currency_id != order.currency_id
                        or line.move_id.partner_id.commercial_partner_id != buyer):
                    ambiguous = True
                    continue
                total -= line.price_total if line.move_id.move_type == "out_invoice" else -line.price_total
            # A credit/reversal without sales line links may hide a reopened
            # commitment. Never count that invoice as verified.
            invoices = posted.filtered(lambda l: l.move_id.move_type == "out_invoice").move_id
            reversed_moves = invoices.reversal_move_ids.filtered(lambda m: m.state == "posted" and m.move_type == "out_refund")
            if any(l.display_type == "product" and not l.sale_line_ids for l in reversed_moves.invoice_line_ids):
                ambiguous = True
            # Monetary remainder alone is insufficient when an invoice charges
            # a higher price for only part of the committed quantity. Include a
            # conservative quantity-based remainder, net of posted advances.
            advance = 0.0
            for line in posted:
                if len(line.sale_line_ids) != 1:
                    ambiguous = True
                elif line.sale_line_ids.is_downpayment:
                    advance += line.price_total if line.move_id.move_type == "out_invoice" else -line.price_total
            qty_value = 0.0
            for sol in order.order_line.filtered(lambda l: not l.display_type and not l.is_downpayment and l.product_uom_qty > 0):
                qty = 0.0
                for line in posted.filtered(lambda l: sol in l.sale_line_ids):
                    if (len(line.sale_line_ids) != 1 or line.product_id != sol.product_id or
                            not line.product_uom_id or line.currency_id != order.currency_id or
                            line.move_id.partner_id.commercial_partner_id != buyer):
                        ambiguous = True
                        continue
                    q = line.product_uom_id._compute_quantity(line.quantity, sol.product_uom_id, round=False)
                    qty += q if line.move_id.move_type == "out_invoice" else -q
                remaining_qty = max(0.0, sol.product_uom_qty - qty)
                qty_value += sol.price_total * min(1.0, remaining_qty / sol.product_uom_qty)
            unbilled += self._convert(max(0, total, qty_value - max(0, advance)), order.currency_id, today)
        currency = company.currency_id
        exposure = currency.round(receivables + unbilled)
        return dict(receivables=currency.round(receivables), overdue=currency.round(overdue),
                    unbilled=currency.round(unbilled), exposure=exposure, remaining=currency.round(self.limit_amount - exposure),
                    ambiguous=ambiguous, aging={key: currency.round(value) for key, value in aging.items()})

    def _status(self, exposure, increase=0):
        self.ensure_one()
        currency = self.company_id.currency_id
        if exposure["ambiguous"]:
            return "Review invoice allocation"
        if self.block_overdue and currency.compare_amounts(exposure["overdue"], 0) > 0:
            return "Overdue hold"
        if currency.compare_amounts(exposure["exposure"] + increase, self.limit_amount) > 0:
            return "Credit limit exceeded"
        return "Within limit"


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _exim_credit_policy(self):
        self.ensure_one()
        return self.env["exim.credit.policy"].sudo().search([
            ("company_id", "=", self.company_id.id),
            ("partner_id", "=", self.partner_id.commercial_partner_id.id),
        ], limit=1)

    def _exim_check_credit_confirmation(self):
        buckets = defaultdict(lambda: self.env["sale.order"])
        for order in self.filtered(lambda o: o.state in ("draft", "sent")):
            policy = order._exim_credit_policy()
            if policy:
                buckets[policy.id] |= order
        # Serialize concurrent confirmations for the same company/buyer credit policy.
        for policy_id in sorted(buckets):
            self.env.cr.execute("UPDATE exim_credit_policy SET confirmation_serial = confirmation_serial + 1 WHERE id = %s", (policy_id,))
            policy = self.env["exim.credit.policy"].sudo().browse(policy_id)
            policy.invalidate_recordset()
            exposure = policy._exposure()
            today = fields.Date.context_today(policy)
            increment = sum(policy._convert(max(0, order.amount_total), order.currency_id, today)
                            for order in buckets[policy_id])
            status = policy._status(exposure, increment)
            if status != "Within limit":
                raise UserError(_("Credit review required. Ask Finance to resolve the buyer's credit policy before confirming. (%s)", status))

    def action_confirm(self):
        self.check_access("write")
        self._exim_check_credit_confirmation()
        return super().action_confirm()


    @api.model
    def _exim_credit_lock(self, policies):
        for policy in policies.sorted("id"):
            self.env.cr.execute("UPDATE exim_credit_policy SET confirmation_serial = confirmation_serial + 1 WHERE id = %s", (policy.id,))
            policy.invalidate_recordset()

    def _exim_credit_before(self):
        policies = self.env["exim.credit.policy"].sudo()
        for order in self.filtered(lambda o: o.state == "sale"):
            policies |= order._exim_credit_policy()
        self._exim_credit_lock(policies)
        previous = {}
        for policy in policies:
            try:
                previous[policy.id] = policy._exposure()
            except UserError:
                previous[policy.id] = None
        return previous

    def _exim_credit_after(self, previous):
        policies = self.env["exim.credit.policy"].sudo()
        for order in self.filtered(lambda o: o.state == "sale"):
            policies |= order._exim_credit_policy()
        additional = policies.filtered(lambda p: p.id not in previous)
        self._exim_credit_lock(additional)
        for policy in policies:
            now = policy._exposure()
            prior = previous.get(policy.id)
            increased = prior is None or policy.company_id.currency_id.compare_amounts(now["exposure"], prior["exposure"]) > 0
            became_uncertain = prior is not None and now["ambiguous"] and not prior["ambiguous"]
            if increased or became_uncertain:
                status = policy._status(now)
                if status != "Within limit":
                    raise UserError(_("Credit review required for this order amendment. (%s)", status))

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._exim_credit_after({})
        return records

    def write(self, vals):
        commercial = {"state", "partner_id", "company_id", "currency_id", "pricelist_id", "order_line"}
        if not commercial.intersection(vals) or (vals.get("state") == "cancel" and not (commercial - {"state"}).intersection(vals)):
            return super().write(vals)
        self.check_access("write")
        if vals.get("state") == "sale":
            self._exim_check_credit_confirmation()
        prior = self._exim_credit_before()
        result = super().write(vals)
        self._exim_credit_after(prior)
        return result


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    @api.model_create_multi
    def create(self, vals_list):
        orders = self.env["sale.order"].browse([v["order_id"] for v in vals_list if v.get("order_id")]).exists()
        prior = orders._exim_credit_before()
        lines = super().create(vals_list)
        (orders | lines.order_id)._exim_credit_after(prior)
        return lines

    def write(self, vals):
        commercial = {"order_id", "product_id", "product_uom_id", "product_uom_qty", "price_unit", "discount", "tax_ids", "display_type"}
        if not commercial.intersection(vals):
            return super().write(vals)
        orders = self.order_id
        if vals.get("order_id"):
            orders |= self.env["sale.order"].browse(vals["order_id"]).exists()
        prior = orders._exim_credit_before()
        result = super().write(vals)
        (orders | self.order_id)._exim_credit_after(prior)
        return result

    def unlink(self):
        orders = self.order_id
        prior = orders._exim_credit_before()
        result = super().unlink()
        orders._exim_credit_after(prior)
        return result
