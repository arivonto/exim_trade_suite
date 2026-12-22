import math
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext
from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

FIN = "exim_quote_review.group_exim_finance"
BILLING = "account.group_account_invoice"
BUY = "purchase.group_purchase_user"
TAXES = ("vat", "luxury", "withholding")
BASIS = [("cif", "Customs CIF"), ("import_value", "CIF + duties + excise")]
CONTROL = {"state", "approved_at", "approved_by", "snapshot", "serial"}


def _finance(env, company):
    return env.su or (company == env.company and env.user.has_group(FIN) and env.user.has_group(BILLING)
                      and company.sudo().exim_finance_user_id.id == env.uid)


def _text(value):
    return (value or "").strip()


class TariffGuard(models.Model):
    _name = "exim.customs.tariff.lock"
    _description = "Internal Customs Version Serialization Key"

    company_id = fields.Many2one("res.company", required=True, ondelete="cascade")
    rate_key = fields.Char(required=True)
    serial = fields.Integer(required=True, default=0)
    _one = models.Constraint("UNIQUE(company_id, rate_key)", "Duplicate customs version lock.")


class TariffReview(models.AbstractModel):
    _name = "exim.customs.tariff.review"
    _description = "Controlled Customs Review"
    _inherit = ["mail.thread"]

    company_id = fields.Many2one("res.company", required=True, default=lambda self:self.env.company, index=True)
    state = fields.Selection([("draft","Draft"),("approved","Approved")], default="draft", required=True, readonly=True, tracking=True, copy=False, index=True)
    approved_at = fields.Datetime(readonly=True, copy=False)
    approved_by = fields.Many2one("res.users", readonly=True, copy=False)
    serial = fields.Integer(default=0, readonly=True, copy=False)

    def _require(self, operation="write"):
        self.check_access(operation)
        for rec in self:
            if not _finance(self.env, rec.company_id):
                raise AccessError(_("Assigned Finance reviewer with Billing access in the active company required."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if CONTROL.intersection(vals) or any("default_" + field in self.env.context for field in CONTROL):
                raise AccessError(_("Review state and approved data are workflow controlled."))
            vals.setdefault("company_id", self.env.company.id)
            if not _finance(self.env, self.env["res.company"].browse(vals["company_id"])):
                raise AccessError(_("Only assigned Finance may create customs records in the active company."))
            vals["state"] = "draft"
        return super().create(vals_list)

    def _serialize(self):
        self._require()
        self.flush_recordset()
        from odoo.tools import SQL
        for rec in self.sorted("id"):
            self.env.cr.execute(SQL("UPDATE %s SET serial = serial + 1 WHERE id = %s", SQL.identifier(self._table), rec.id))
        self.invalidate_recordset()

    def write(self, vals):
        if (CONTROL | {"company_id"}).intersection(vals):
            raise AccessError(_("Use the review action for approved data. The company cannot be changed."))
        self._serialize()
        if any(rec.state != "draft" for rec in self):
            raise UserError(_("Approved records are immutable. Create a new dated version or estimate."))
        return super().write(vals)

    def unlink(self):
        raise UserError(_("Customs records are retained as audit history."))

    def _approve_with(self, vals):
        if self.state != "draft":
            raise UserError(_("Only a draft can be approved."))
        return super(TariffReview, self).write(dict(vals, state="approved", approved_at=fields.Datetime.now(), approved_by=self.env.uid))

    def _window_lock(self, key):
        self.env.cr.execute("""
            INSERT INTO exim_customs_tariff_lock (company_id, rate_key, serial)
            VALUES (%s, %s, 1) ON CONFLICT (company_id, rate_key)
            DO UPDATE SET serial = exim_customs_tariff_lock.serial + 1
        """, [self.company_id.id, key])


class TariffVersion(models.AbstractModel):
    _name = "exim.customs.tariff.version"
    _description = "Reviewed Customs Reference Version"
    _inherit = ["exim.customs.tariff.review"]

    name = fields.Char(required=True, tracking=True)
    valid_from = fields.Date(required=True, tracking=True)
    valid_to = fields.Date(tracking=True)
    source_url = fields.Char(required=True, tracking=True)
    source_reference = fields.Char(required=True, tracking=True)
    verified_note = fields.Text(required=True, tracking=True)
    is_fixture = fields.Boolean(string="Fictional training fixture", default=False, tracking=True)

    @api.constrains("valid_from", "valid_to", "name", "source_url", "source_reference", "verified_note", "is_fixture")
    def _check_reference(self):
        for record in self:
            if record.valid_to and record.valid_from > record.valid_to:
                raise ValidationError(_("The reference end date must not precede its start."))
            if not all(map(_text, (record.name, record.source_reference, record.verified_note))):
                raise ValidationError(_("Document the source, reference and verification."))
            link = urlsplit(record.source_url)
            host = link.hostname or ""
            if (link.scheme != "https" or not host or link.username or link.password
                    or not (host.endswith(".go.id") or record.is_fixture and host.endswith(".invalid"))):
                raise ValidationError(_("Use an official HTTPS government source; fictional fixtures may use .invalid."))

    def _approve_version(self, key, scope):
        self.ensure_one()
        self._serialize()
        self._check_reference()
        self._window_lock(key)
        overlap = [
            ("id","!=",self.id), ("company_id","=",self.company_id.id), ("state","=","approved"),
            ("is_fixture","=",self.is_fixture), "|", ("valid_to","=",False), ("valid_to",">=",self.valid_from),
        ] + scope
        if self.valid_to:
            overlap += [("valid_from","<=",self.valid_to)]
        if self.sudo().search_count(overlap, limit=1):
            raise ValidationError(_("Another approved version overlaps this period. Use non-overlapping windows."))
        return self._approve_with({})

    def _valid_for(self, date):
        self.ensure_one()
        return self.state == "approved" and self.valid_from <= date and (not self.valid_to or date <= self.valid_to)


class CustomsTariffRule(models.Model):
    _name = "exim.customs.tariff.rule"
    _description = "Indonesian Customs Tariff Rule"
    _inherit = ["exim.customs.tariff.version"]

    hs_code = fields.Char(required=True, index=True, tracking=True)
    btki_version = fields.Char(required=True, tracking=True)
    commodity_description = fields.Char(required=True, tracking=True)
    regime = fields.Selection([("mfn","MFN"),("preferential","Preferential")], required=True, default="mfn", tracking=True)
    origin_id = fields.Many2one("res.country", string="Preferential origin", tracking=True)
    agreement = fields.Char(tracking=True)
    eligibility_note = fields.Text(tracking=True)
    duty_rate = fields.Float(string="Bea Masuk (%)", digits=(16,6), tracking=True)
    vat_rate = fields.Float(string="PPN (%)", digits=(16,6))
    luxury_rate = fields.Float(string="PPnBM (%)", digits=(16,6))
    withholding_rate = fields.Float(string="PPh 22 (%)", digits=(16,6))
    vat_basis = fields.Selection(BASIS, required=True, default="import_value")
    luxury_basis = fields.Selection(BASIS, required=True, default="import_value")
    withholding_basis = fields.Selection(BASIS, required=True, default="import_value")
    vat_factor_mode = fields.Selection([("decimal", "Reviewed decimal factor"), ("eleven_twelfths", "Exact fraction 11 / 12")],
                                      string="PPN basis factor method", default="decimal", required=True)
    vat_factor = fields.Float(string="PPN decimal factor", digits=(16,8), required=True, default=1)
    luxury_factor = fields.Float(digits=(16,8), required=True, default=1)
    withholding_factor = fields.Float(digits=(16,8), required=True, default=1)
    vat_recoverable = fields.Float(string="PPN recoverable (%)", digits=(16,6))
    luxury_recoverable = fields.Float(string="PPnBM recoverable (%)", digits=(16,6))
    withholding_recoverable = fields.Float(string="PPh 22 recoverable (%)", digits=(16,6))

    @api.constrains("hs_code","btki_version","commodity_description","regime","origin_id","agreement","eligibility_note","duty_rate",
        "vat_rate","luxury_rate","withholding_rate","vat_factor_mode","vat_factor","luxury_factor","withholding_factor",
        "vat_recoverable","luxury_recoverable","withholding_recoverable")
    def _check_rule(self):
        for rec in self:
            if not re.fullmatch(r"[0-9]{8}", rec.hs_code or "") or not _text(rec.btki_version) or not _text(rec.commodity_description):
                raise ValidationError(_("An eight-digit BTKI code, version and commodity description are required."))
            if rec.regime == "preferential" and not (rec.origin_id and _text(rec.agreement) and _text(rec.eligibility_note)):
                raise ValidationError(_("Preferential rates require origin, trade agreement and eligibility rules."))
            if rec.regime == "mfn" and (rec.origin_id or rec.agreement or rec.eligibility_note):
                raise ValidationError(_("Keep origin and agreement conditions off the general MFN rule."))
            if not math.isfinite(rec.duty_rate) or not 0 <= rec.duty_rate <= 1000:
                raise ValidationError(_("Enter a finite duty rate from 0 to 1000%."))
            for name in TAXES:
                rate, factor, recovery = (rec[f"{name}_{key}"] for key in ("rate","factor","recoverable"))
                if (not all(map(math.isfinite, (rate, factor, recovery)))
                        or not 0 <= rate <= 1000 or not 0 < factor <= 10 or not 0 <= recovery <= 100):
                    raise ValidationError(_("Check reviewed tax rates, basis factors and recoverable percentages."))

    def action_approve(self):
        self.ensure_one()
        self._require()
        self._check_rule()
        scope = [("hs_code","=",self.hs_code),("regime","=",self.regime),("origin_id","=",self.origin_id.id or False)]
        # Same commodity/origin/regime requires exactly one usable rule;
        # different preferential agreements must use non-overlapping versions.
        return self._approve_version(f"rule:{self.is_fixture}:{self.hs_code}:{self.regime}:{self.origin_id.id}", scope)


class CustomsFiscalRate(models.Model):
    _name = "exim.customs.fx"
    _description = "Reviewed NDPBM Fiscal Conversion to IDR"
    _inherit = ["exim.customs.tariff.version"]

    currency_id = fields.Many2one("res.currency", required=True, tracking=True)
    idr_per_unit = fields.Float(required=True, digits=(24,10), tracking=True)

    @api.constrains("currency_id","idr_per_unit")
    def _check_rate(self):
        for rec in self:
            if not math.isfinite(rec.idr_per_unit) or rec.idr_per_unit <= 0:
                raise ValidationError(_("NDPBM must be a finite positive IDR amount per one currency unit."))
            if rec.currency_id.name == "IDR" and rec.idr_per_unit != 1:
                raise ValidationError(_("IDR to IDR must use the identity rate 1."))

    def action_approve(self):
        self.ensure_one()
        self._require()
        self._check_rate()
        return self._approve_version(f"fx:{self.is_fixture}:{self.currency_id.id}", [("currency_id","=",self.currency_id.id)])


class CustomsEstimate(models.Model):
    _name = "exim.customs.tariff.estimate"
    _description = "Indonesian Customs Estimate"
    _inherit = ["exim.customs.tariff.review"]
    _order = "write_date desc,id desc"

    name = fields.Char(required=True, tracking=True)
    purchase_id = fields.Many2one("purchase.order", required=True, index=True, tracking=True)
    purchase_line_id = fields.Many2one("purchase.order.line", required=True, index=True, tracking=True)
    supplier_id = fields.Many2one(related="purchase_id.partner_id", readonly=True)
    product_id = fields.Many2one(related="purchase_line_id.product_id", readonly=True)
    uom_id = fields.Many2one(related="purchase_line_id.uom_id", readonly=True)
    currency_id = fields.Many2one("res.currency", required=True, tracking=True)
    idr_currency_id = fields.Many2one("res.currency", compute="_compute_idr")
    assessed_on = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    origin_id = fields.Many2one("res.country", required=True, tracking=True)
    origin_reference = fields.Char(groups=FIN)
    origin_evidence_note = fields.Text(groups=FIN)
    quantity = fields.Float(required=True, digits="Product Unit", tracking=True)
    goods = fields.Monetary(required=True, tracking=True)
    freight = fields.Monetary(tracking=True)
    insurance = fields.Monetary(tracking=True)
    customs_adjustment = fields.Monetary(tracking=True)
    adjustment_reference = fields.Char(groups=FIN)
    tariff_id = fields.Many2one("exim.customs.tariff.rule", required=True, groups=FIN)
    fx_id = fields.Many2one("exim.customs.fx", required=True, groups=FIN)
    additional_duty = fields.Monetary(currency_field="idr_currency_id", tracking=True)
    excise = fields.Monetary(currency_field="idr_currency_id", tracking=True)
    other_landed = fields.Monetary(currency_field="idr_currency_id", tracking=True)
    additional_reference = fields.Char(groups=FIN)
    snapshot = fields.Json(readonly=True, copy=False, groups=FIN)
    estimate_hs = fields.Char(compute="_compute_results", compute_sudo=True, store=True)
    fictional = fields.Boolean(compute="_compute_results", compute_sudo=True, store=True)
    approved_supplier_name = fields.Char(compute="_compute_results", compute_sudo=True, store=True)
    approved_product_name = fields.Char(compute="_compute_results", compute_sudo=True, store=True)
    approved_uom_name = fields.Char(compute="_compute_results", compute_sudo=True, store=True)
    comparison_key = fields.Char(compute="_compute_results", compute_sudo=True, store=True, index=True)
    cif_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    duty_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    ppn_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    ppnbm_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    pph22_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    recoverable_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    cash_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    landed_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)
    unit_idr = fields.Monetary(currency_field="idr_currency_id", compute="_compute_results", compute_sudo=True, store=True)

    def _compute_idr(self):
        for record in self:
            record.idr_currency_id = self.env.ref("base.IDR")

    @api.constrains("name","purchase_id","purchase_line_id","quantity","currency_id","goods","freight","insurance",
                    "customs_adjustment","additional_duty","excise","other_landed","adjustment_reference","additional_reference")
    def _check_input(self):
        for item in self:
            po = item.purchase_id.sudo()
            line = item.purchase_line_id.sudo()
            if (not po or po.company_id != item.company_id or line.order_id != po or not line.product_id
                    or line.display_type or line.is_downpayment or po.state == "cancel" or not po.exim_tariff_import_case_ids):
                raise ValidationError(_("Select an active ordinary PO line in the active company's purchase order."))
            if item.currency_id != po.currency_id:
                raise ValidationError(_("Use the purchase order transaction currency for the estimate."))
            if (not _text(item.name) or not all(math.isfinite(item[key]) for key in
                    ("quantity","goods","freight","insurance","customs_adjustment","additional_duty","excise","other_landed"))
                    or item.quantity <= 0 or item.goods <= 0
                    or any(item[key] < 0 for key in ("freight","insurance","additional_duty","excise","other_landed"))
                    or item.goods + item.freight + item.insurance + item.customs_adjustment <= 0):
                raise ValidationError(_("Enter a positive finite quantity and goods/CIF value and nonnegative charges."))
            if line.uom_id.compare(item.quantity, line.product_qty) > 0:
                raise ValidationError(_("The estimate quantity cannot exceed the purchase line quantity."))
            if item.customs_adjustment and not _text(item.adjustment_reference):
                raise ValidationError(_("A customs adjustment requires a documented reason or evidence reference."))
            if any((item.additional_duty, item.excise, item.other_landed)) and not _text(item.additional_reference):
                raise ValidationError(_("Additional duties, excise and other cost inputs require a reviewed reference."))

    def _calculate(self):
        self.ensure_one()
        self._check_input()
        rule, rate = self.tariff_id, self.fx_id
        date = self.assessed_on
        if (not rule or not rate or rule.company_id != self.company_id or rate.company_id != self.company_id
                or not rule._valid_for(date) or not rate._valid_for(date) or rate.currency_id != self.currency_id):
            raise ValidationError(_("Select approved, in-period tariff and fiscal FX records for this company/currency."))
        if rule.is_fixture != rate.is_fixture:
            raise ValidationError(_("Do not combine verified sources with fictional fixture rates."))
        if rule.regime == "preferential" and (rule.origin_id != self.origin_id
                or not _text(self.origin_reference) or not _text(self.origin_evidence_note)):
            raise ValidationError(_("The preferential origin must match and the evidence reference and eligibility decision are required."))
        rnd = self.idr_currency_id.round
        cif = rnd((self.goods + self.freight + self.insurance + self.customs_adjustment) * rate.idr_per_unit)
        duty = rnd(cif * rule.duty_rate / 100)
        add, excise, other = map(rnd, (self.additional_duty, self.excise, self.other_landed))
        import_value = rnd(cif + duty + add + excise)
        bases = {"cif": cif, "import_value": import_value}
        taxes, tax_bases, recovery, basis_factors = {}, {}, {}, {}
        with localcontext() as decimal_math:
            decimal_math.prec = 80
            quantum = Decimal(str(self.idr_currency_id.rounding))
            def rounded(decimal_amount):
                return (decimal_amount / quantum).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * quantum
            for name in TAXES:
                basis = Decimal(str(bases[rule[f"{name}_basis"]]))
                if name == "vat" and rule.vat_factor_mode == "eleven_twelfths":
                    basis_factors[name] = {"mode":"eleven_twelfths", "numerator":11, "denominator":12}
                    # Multiply before dividing so exactly representable multiples
                    # do not first inherit an approximated decimal coefficient.
                    basis = basis * 11 / 12
                else:
                    factor = Decimal(str(rule[f"{name}_factor"]))
                    basis_factors[name] = {"mode":"decimal", "factor":str(factor)}
                    basis *= factor
                dpp = rounded(basis)
                tax = rounded(dpp * Decimal(str(rule[f"{name}_rate"])) / 100)
                credit = rounded(tax * Decimal(str(rule[f"{name}_recoverable"])) / 100)
                tax_bases[name], taxes[name], recovery[name] = map(float, (dpp, tax, credit))
        recoverable = rnd(sum(recovery.values()))
        cash = rnd(import_value + other + sum(taxes.values()))
        landed = rnd(cash - recoverable)
        return {
            "cif_idr":cif, "duty_idr":duty, "ppn_idr":taxes["vat"], "ppnbm_idr":taxes["luxury"],
            "pph22_idr":taxes["withholding"], "recoverable_idr":recoverable, "cash_idr":cash,
            "landed_idr":landed, "unit_idr":rnd(landed / self.quantity),
            "import_value":import_value, "bases":tax_bases, "basis_factors":basis_factors, "recoveries":recovery,
            "estimate_hs":rule.hs_code, "fictional":rule.is_fixture, "rule_reference":rule.source_reference,
            "rule_url":rule.source_url, "btki_version":rule.btki_version, "fx_reference":rate.source_reference,
            "fx_url":rate.source_url, "ndpbm":rate.idr_per_unit, "assessment":str(date),
            "product_id":self.product_id.id, "supplier_id":self.supplier_id.id, "uom_id":self.uom_id.id,
            "supplier_name":self.supplier_id.display_name, "product_name":self.product_id.display_name,
            "uom_name":self.uom_id.name,
            "comparison_key":f"{self.product_id.id}:{self.uom_id.id}:{self.quantity:.12g}:{self.currency_id.id}",
        }

    @api.depends("snapshot")
    def _compute_results(self):
        outputs = ("cif_idr","duty_idr","ppn_idr","ppnbm_idr","pph22_idr","recoverable_idr","cash_idr","landed_idr","unit_idr")
        for item in self:
            snapshot = item.snapshot or {}
            for key in outputs:
                item[key] = snapshot.get(key, 0)
            item.estimate_hs = snapshot.get("estimate_hs", False)
            item.fictional = snapshot.get("fictional", False)
            item.approved_supplier_name = snapshot.get("supplier_name", False)
            item.approved_product_name = snapshot.get("product_name", False)
            item.approved_uom_name = snapshot.get("uom_name", False)
            item.comparison_key = snapshot.get("comparison_key", False)

    def action_approve(self):
        self.ensure_one()
        self._serialize()
        return self._approve_with({"snapshot":self._calculate()})

    def _actual_native(self):
        self.ensure_one()
        if self.state != "approved" or not _finance(self.env, self.company_id):
            return None
        self.check_access("read")
        po, line = self.purchase_id.sudo(), self.purchase_line_id.sudo()
        snapshot = self.snapshot
        if (po.company_id != self.company_id or line.order_id != po or self.company_id.currency_id != self.idr_currency_id
                or po.partner_id.id != snapshot["supplier_id"] or line.product_id.id != snapshot["product_id"]
                or line.uom_id.id != snapshot["uom_id"] or po.state == "cancel"):
            return None
        moves = line.move_ids.filtered(lambda m: m.company_id == self.company_id and m.state == "done"
                                      and m.picking_id.picking_type_code == "incoming" and m.product_id == line.product_id
                                      and not m.origin_returned_move_id)
        if not moves or line.move_ids.returned_move_ids.filtered(lambda m: m.state == "done"):
            return None
        qty = sum(m.uom_id._compute_quantity(m.quantity, line.uom_id, round=False) for m in moves)
        if line.uom_id.compare(qty, self.quantity):
            return None
        rows = self.env["stock.valuation.adjustment.lines"].sudo().search([
            ("cost_id.company_id","=",self.company_id.id), ("cost_id.state","=","done"), ("move_id","in",moves.ids),
        ])
        if not rows or len(rows.cost_id) != 1 or rows.move_id != moves:
            return None
        if rows.cost_id.valuation_adjustment_lines.move_id != moves:
            return None
        totals = []
        for move in moves:
            own = rows.filtered(lambda row: row.move_id == move)
            values = set(own.mapped("former_cost"))
            if len(values) != 1:
                return None
            totals.append(next(iter(values)) + sum(own.mapped("additional_landed_cost")))
        return self.idr_currency_id.round(sum(totals))


class TariffPurchaseOrder(models.Model):
    _inherit = "purchase.order"

    exim_tariff_import_case_ids = fields.One2many("exim.import.case", "purchase_id", readonly=True)
