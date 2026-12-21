from odoo import _, api, Command, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from .calculator import Component, CostError, FX, calculate, number

SALES = "sales_team.group_sale_salesman"
STAGE_OPTIONS = [
    ("exw", "EXW"), ("fob", "FOB"), ("cfr", "CFR"), ("cif", "CIF"),
    ("landed", "Landed"), ("none", "Exclude from landed benchmark"),
]
PROTECTED = "exim_cost_sheet"


class SaleOrder(models.Model):
    _inherit = "sale.order"

    exim_cost_sheet = fields.Json(copy=False, readonly=True, groups=SALES)
    exim_has_structured_costs = fields.Boolean(compute="_compute_exim_cost_display", groups=SALES)
    exim_cost_stage_summary = fields.Text(compute="_compute_exim_cost_display", groups=SALES)

    @api.depends(PROTECTED, "amount_untaxed", "currency_id")
    def _compute_exim_cost_display(self):
        for order in self:
            order.exim_has_structured_costs = bool(order.exim_cost_sheet)
            summary = False
            if order.exim_cost_sheet:
                try:
                    costs = order._exim_calculate_sheet(order.exim_cost_sheet)
                    unit = costs["currency"]
                    summary = "\n".join(
                        f"{stage.upper()}: {unit} {amount:f}" for stage, amount in costs["stage_totals"].items()
                    ) + f"\nSeller-borne costs: {unit} {costs['seller_cost']:f}\n"
                    summary += _("Evidence status (saved valuation date): %s", costs["readiness"].title())
                except (CostError, ArithmeticError) as err:
                    summary = _("Cost sheet needs attention: %s", str(err))
            order.exim_cost_stage_summary = summary

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and (any(PROTECTED in vals for vals in vals_list)
                               or ("default_" + PROTECTED) in self.env.context):
            raise AccessError(_("Use the Export Cost Sheet editor."))
        return super().create(vals_list)

    def write(self, vals):
        if PROTECTED in vals and not self.env.su:
            raise AccessError(_("Use the Export Cost Sheet editor."))
        return super().write(vals)

    def _exim_calculate_sheet(self, sheet):
        self.ensure_one()
        if sheet["currency"] != self.currency_id.name:
            raise CostError(_("Quotation currency changed. Reopen the cost sheet and update the FX inputs."))
        base = self.currency_id.name
        valuation = fields.Date.to_date(sheet["valuation_on"])
        comps, fx = [], {}
        for row in sheet["rows"]:
            stage = None if row["stage"] == "none" else row["stage"]
            c = Component(
                row["code"], row["amount_text"], row["source_currency"], stage, row["party"],
                row["behavior"], row["evidence_reference"], row["evidence_type"],
                fields.Date.to_date(row["expires_on"]),
            )
            comps.append(c)
            if c.currency != base:
                key = (c.currency, base)
                rate = FX(number(row["fx_rate_text"], "FX rate"), row["fx_reference"],
                          fields.Date.to_date(row["fx_effective_on"]))
                if key in fx and fx[key] != rate:
                    raise CostError(_("Use one dated FX rate per currency pair per sheet."))
                fx[key] = rate
        # Preserve the untaxed native quotation total (discounts included).
        # This candidate deliberately does not expose per-unit or break-even totals
        # for mixed quotations: a quotation is not necessarily one uniform unit.
        return calculate(1, str(self.currency_id.round(self.amount_untaxed)), base, valuation,
                         comps, fx, str(self.currency_id.rounding))

    @api.depends(PROTECTED)
    def _compute_exim_totals(self):
        super()._compute_exim_totals()
        for order in self.filtered(PROTECTED):
            try:
                result = order._exim_calculate_sheet(order.exim_cost_sheet)
            except (CostError, ArithmeticError):
                order.exim_total_seller_cost = order.exim_quoted_contribution = order.exim_quoted_margin = 0
                order.exim_margin_available = False
                continue
            order.exim_total_seller_cost = float(result["seller_cost"])
            order.exim_margin_available = bool(order.exim_costs_complete and result["margin_pct"] is not None)
            order.exim_quoted_contribution = float(result["modeled_profit"]) if order.exim_margin_available else 0
            order.exim_quoted_margin = float(result["margin_pct"]) if order.exim_margin_available else 0

    @api.depends(PROTECTED)
    def _compute_exim_review_status(self):
        return super()._compute_exim_review_status()

    def _exim_requires_finance(self):
        self.ensure_one()
        return bool(self.exim_cost_sheet or super()._exim_requires_finance())

    def _exim_payload(self):
        payload = super()._exim_payload()
        if not self.exim_cost_sheet:
            return payload
        try:
            result = self._exim_calculate_sheet(self.exim_cost_sheet)
        except (CostError, ArithmeticError) as err:
            raise UserError(_("Reopen the Export Cost Sheet: %s", str(err))) from err
        payload.update({
            "seller_cost": float(result["seller_cost"]),
            "contribution": float(result["modeled_profit"]),
            "margin": float(result["margin_pct"]) if result["margin_pct"] is not None else None,
            "costs": [{"name": row.code, "amount": float(value)} for row, value, _fx in result["components"]
                      if row.party == "seller"],
        })
        return payload

    def _exim_snapshot_values(self):
        values = super()._exim_snapshot_values()
        if self.exim_cost_sheet:
            values["structured_cost_sheet"] = self.exim_cost_sheet
        return values

    def _exim_matches_snapshot(self):
        try:
            return super()._exim_matches_snapshot()
        except UserError:
            if self.exim_cost_sheet:
                return False
            raise

    def _exim_check_cost_editable(self):
        self._exim_check("write")
        if self.state not in ("draft", "sent"):
            raise UserError(_("Only editable quotations may change structured costs."))
        if self.exim_review_status == "pending":
            raise UserError(_("Finance must request changes before Sales can edit this sheet."))

    def action_exim_edit_cost_sheet(self):
        self.ensure_one()
        self._exim_check_cost_editable()
        sheet = self.exim_cost_sheet or {}
        wizard = self.env["exim.cost.wizard"].create({
            "order_id": self.id,
            "valuation_on": sheet.get("valuation_on") or fields.Date.context_today(self),
            "base_sheet": self.exim_cost_sheet,
            "line_ids": [Command.create(row) for row in sheet.get("rows", [])],
        })
        return {"name": _("Export Cost Sheet"), "type": "ir.actions.act_window",
                "res_model": wizard._name, "res_id": wizard.id, "view_mode": "form", "target": "new"}


class EximCostWizard(models.TransientModel):
    _name = "exim.cost.wizard"
    _description = "Edit Export Cost Sheet"

    order_id = fields.Many2one("sale.order", required=True, readonly=True, ondelete="cascade")
    valuation_on = fields.Date(string="Valuation date", required=True)
    base_sheet = fields.Json(readonly=True)
    line_ids = fields.One2many("exim.cost.wizard.line", "wizard_id", string="Cost components")

    def action_apply(self):
        self.ensure_one()
        self.check_access("write")
        order = self.order_id
        order._exim_check_cost_editable()
        order._exim_lock()
        order._exim_check_cost_editable()
        if order.exim_cost_sheet != self.base_sheet:
            raise UserError(_("This sheet changed after it was opened. Close and reopen the editor."))
        if not self.line_ids or len(self.line_ids) > 100:
            raise ValidationError(_("Enter between 1 and 100 cost components."))
        sheet = {"version": 1, "currency": order.currency_id.name,
                 "valuation_on": fields.Date.to_string(self.valuation_on),
                 "rows": [line._exim_cost_values() for line in self.line_ids]}
        try:
            order._exim_calculate_sheet(sheet)
        except (CostError, ArithmeticError) as err:
            raise ValidationError(str(err)) from err
        order.sudo().write({PROTECTED: sheet, "exim_costs_complete": False})
        return {"type": "ir.actions.act_window_close"}


class EximCostWizardLine(models.TransientModel):
    _name = "exim.cost.wizard.line"
    _description = "Edit Export Cost Component"

    wizard_id = fields.Many2one("exim.cost.wizard", required=True, ondelete="cascade")
    code = fields.Char(string="Charge", required=True)
    amount_text = fields.Char(string="Source amount", required=True)
    source_currency = fields.Char(string="Currency code", required=True, default="USD", size=3)
    stage = fields.Selection(STAGE_OPTIONS, string="Benchmark stage", required=True)
    party = fields.Selection([("seller", "Seller"), ("buyer", "Buyer"), ("information", "Information only")],
                             string="Paid by", required=True)
    behavior = fields.Selection([("fixed", "Fixed"), ("variable", "Variable")], string="Cost behavior")
    evidence_reference = fields.Char(string="Evidence reference", required=True)
    evidence_type = fields.Selection([("verified", "Verified"), ("estimated", "Estimated")],
                                     string="Evidence type", required=True, default="estimated")
    expires_on = fields.Date(string="Evidence expires")
    fx_rate_text = fields.Char(string="FX rate to quotation currency")
    fx_reference = fields.Char(string="FX reference")
    fx_effective_on = fields.Date(string="FX date")

    def _exim_cost_values(self):
        self.ensure_one()
        return {
            "code": self.code.strip(), "amount_text": self.amount_text.strip(),
            "source_currency": self.source_currency.strip().upper(),
            "stage": self.stage, "party": self.party, "behavior": self.behavior or None,
            "evidence_reference": self.evidence_reference.strip(), "evidence_type": self.evidence_type,
            "expires_on": fields.Date.to_string(self.expires_on) or None,
            "fx_rate_text": (self.fx_rate_text or "").strip(),
            "fx_reference": (self.fx_reference or "").strip(),
            "fx_effective_on": fields.Date.to_string(self.fx_effective_on) or None,
        }
