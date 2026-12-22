from math import isfinite

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

FINANCE = "exim_quote_review.group_exim_finance"
BILLING = "account.group_account_invoice"
PARENT_CONTROL = {
    "state", "mutation_serial", "submitted_at", "approved_at", "issued_at", "closed_at", "cancelled_at",
    "amendment_reason", "amendment_count",
}
PARENT_TERMS = {
    "name", "direction", "instrument", "partner_id", "bank_id", "currency_id", "amount",
    "issue_date", "expiry_date", "latest_shipment_date", "bank_reference", "purchase_id", "sale_id",
}


def _protect_defaults(env, vals, keys):
    if keys.intersection(vals) or any(f"default_{key}" in env.context for key in keys):
        raise AccessError(_("Use the trade finance workflow to set controlled fields."))


def _positive(value, currency):
    return isfinite(value) and currency and currency.compare_amounts(value, 0) > 0


def _native_fx(amount, source, target, company, date):
    if source == target:
        return target.round(amount)
    # Inspect the exact root-company resolver used by native conversion.
    # Root base currency has a legitimate 1:1 unit without a rate record.
    rates = (source | target)._get_rates(company, date)
    for currency in source | target:
        rate, rate_date = rates.get(currency.id, (None, None))
        if (rate is None or not isfinite(rate) or rate <= 0
                or rate_date and rate_date > date
                or not rate_date and currency != company.root_id.currency_id):
            raise ValidationError(_("No historical exchange rate exists for %s on %s.", currency.name, date))
    return source._convert(amount, target, company, date)


class TradeFinance(models.Model):
    _name = "exim.trade.finance"
    _description = "EXIM Trade Finance Instrument"
    _inherit = ["mail.thread"]
    _order = "id desc"
    _check_company_auto = True

    name = fields.Char(string="Internal reference", required=True, default="New", tracking=True, copy=False)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, readonly=True, index=True)
    direction = fields.Selection([("import", "Import / Domestic Purchase"), ("export", "Export / Domestic Sale")], required=True, default="export", tracking=True)
    instrument = fields.Selection([("lc", "Letter of Credit"), ("skbdn", "SKBDN")], required=True, default="lc", tracking=True)
    partner_id = fields.Many2one("res.partner", string="Trade partner", required=True, check_company=True, tracking=True)
    bank_id = fields.Many2one("res.partner", string="Issuing bank", required=True, check_company=True, tracking=True)
    currency_id = fields.Many2one("res.currency", required=True, default=lambda self: self.env.company.currency_id, tracking=True)
    amount = fields.Monetary(required=True, tracking=True)
    issue_date = fields.Date(tracking=True)
    expiry_date = fields.Date(required=True, tracking=True)
    latest_shipment_date = fields.Date(tracking=True)
    bank_reference = fields.Char(tracking=True, copy=False)
    state = fields.Selection([
        ("draft", "Draft"), ("submitted", "Submitted"), ("approved", "Approved"),
        ("issued", "Issued"), ("closed", "Closed"), ("cancelled", "Cancelled"),
    ], default="draft", required=True, readonly=True, index=True, tracking=True, copy=False)
    purchase_id = fields.Many2one("purchase.order", check_company=True, tracking=True)
    sale_id = fields.Many2one("sale.order", check_company=True, tracking=True)
    note = fields.Text(tracking=True)
    document_ids = fields.One2many("exim.trade.finance.document", "finance_id", copy=False)
    drawing_ids = fields.One2many("exim.trade.finance.drawing", "finance_id", copy=False)
    charge_ids = fields.One2many("exim.trade.finance.charge", "finance_id", copy=False)
    drawn_amount = fields.Monetary(compute="_compute_drawn")
    remaining_amount = fields.Monetary(compute="_compute_drawn")
    submitted_at = fields.Datetime(readonly=True, copy=False)
    approved_at = fields.Datetime(readonly=True, copy=False)
    issued_at = fields.Datetime(readonly=True, copy=False)
    closed_at = fields.Datetime(readonly=True, copy=False)
    cancelled_at = fields.Datetime(readonly=True, copy=False)
    amendment_reason = fields.Text(readonly=True, tracking=True, copy=False)
    amendment_count = fields.Integer(readonly=True, default=0, tracking=True, copy=False)
    mutation_serial = fields.Integer(default=0, readonly=True, copy=False)
    evidence_needs_review = fields.Boolean(compute="_compute_evidence_needs_review")

    _reference_unique = models.Constraint("UNIQUE(company_id, name)", "The internal reference must be unique in the company.")
    _bank_reference_unique = models.Constraint("UNIQUE(company_id, bank_id, bank_reference)", "This bank reference is already recorded for the bank and company.")

    @api.depends("amount", "currency_id", "drawing_ids.amount", "drawing_ids.state")
    def _compute_drawn(self):
        for record in self:
            total = sum(record.drawing_ids.filtered(lambda line: line.state == "confirmed").mapped("amount"))
            record.drawn_amount = record.currency_id.round(total) if record.currency_id else total
            record.remaining_amount = record.currency_id.round(record.amount - total) if record.currency_id else 0

    @api.depends("drawing_ids.state", "drawing_ids.move_id.state", "drawing_ids.move_id.reversal_move_ids.state",
                 "charge_ids.move_id.state", "charge_ids.move_id.reversal_move_ids.state")
    def _compute_evidence_needs_review(self):
        for instrument in self:
            drawings = instrument.drawing_ids.filtered(lambda row: row.state == "confirmed")
            moves = drawings.sudo().move_id | instrument.charge_ids.sudo().move_id
            instrument.evidence_needs_review = any(
                move.state != "posted" or move.reversal_move_ids.filtered(lambda reversal: reversal.state == "posted")
                for move in moves if move.company_id == instrument.company_id
            )

    @api.model
    def _require_finance(self, company):
        if self.env.su:
            return
        if (not company or company != self.env.company
                or not self.env.user.has_group(FINANCE) or not self.env.user.has_group(BILLING)
                or company.sudo().exim_finance_user_id.id != self.env.uid):
            raise AccessError(_("Only the assigned Finance reviewer with Billing access may manage trade finance in the active company."))

    def _verify_access(self, operation="write"):
        self.check_access(operation)
        for record in self:
            self._require_finance(record.company_id)

    def _serialize(self):
        self._verify_access()
        # Update this stable parent row, not just SELECT FOR UPDATE; PostgreSQL
        # rejects a competing stale repeatable-read snapshot after this commit.
        self.flush_recordset(["mutation_serial"])
        for record in self.sorted("id"):
            self.env.cr.execute(
                "UPDATE exim_trade_finance SET mutation_serial = mutation_serial + 1 WHERE id = %s",
                [record.id],
            )
        self.invalidate_recordset()

    @api.constrains(
        "name", "bank_reference", "direction", "instrument", "company_id", "partner_id",
        "currency_id", "amount", "issue_date", "expiry_date", "latest_shipment_date", "sale_id", "purchase_id",
    )
    def _check_terms(self):
        for record in self:
            if not (record.name or "").strip() or not _positive(record.amount, record.currency_id):
                raise ValidationError(_("Enter an internal reference and a positive instrument amount."))
            if record.issue_date and record.issue_date > record.expiry_date:
                raise ValidationError(_("Expiry cannot precede issuance."))
            if record.latest_shipment_date and (record.latest_shipment_date > record.expiry_date
                    or (record.issue_date and record.latest_shipment_date < record.issue_date)):
                raise ValidationError(_("Latest shipment date must fall within the instrument term."))
            if record.sale_id and record.direction != "export" or record.purchase_id and record.direction != "import":
                raise ValidationError(_("Link sales orders for exports and purchase orders for imports."))
            for order in (record.sale_id.sudo(), record.purchase_id.sudo()):
                if not order:
                    continue
                if order.company_id != record.company_id or order.partner_id.commercial_partner_id != record.partner_id.commercial_partner_id:
                    raise ValidationError(_("The linked order must match the company and commercial trade partner."))
                if order.state == "cancel":
                    raise ValidationError(_("A cancelled sale or purchase order cannot be linked."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            _protect_defaults(self.env, vals, PARENT_CONTROL)
            vals.setdefault("company_id", self.env.company.id)
            self._require_finance(self.env["res.company"].browse(vals["company_id"]))
            reference = (vals.get("name") or "").strip()
            if not reference or reference == "New":
                reference = self.env["ir.sequence"].next_by_code("exim.trade.finance")
                if not reference:
                    raise UserError(_("Configure the Trade Finance internal numbering sequence."))
            vals["name"] = reference
            vals["state"] = "draft"
            if "bank_reference" in vals:
                vals["bank_reference"] = (vals["bank_reference"] or "").strip().upper() or False
        return super().create(vals_list)

    def write(self, vals):
        if PARENT_CONTROL.intersection(vals) or "company_id" in vals:
            raise AccessError(_("Use the workflow to change controlled trade finance fields."))
        self._serialize()
        draft_terms = PARENT_TERMS.intersection(vals) - {"bank_reference", "issue_date"}
        bank_event = {"bank_reference", "issue_date"}.intersection(vals)
        if (draft_terms and any(record.state != "draft" for record in self)
                or bank_event and any(record.state not in ("draft", "submitted", "approved") for record in self)):
            raise UserError(_("Submitted terms are locked. Use a reasoned amendment after issuance."))
        if any(record.state in ("closed", "cancelled") for record in self):
            raise UserError(_("This trade finance instrument has been finalized."))
        vals = dict(vals)
        if "name" in vals:
            vals["name"] = (vals["name"] or "").strip()
        if "bank_reference" in vals:
            vals["bank_reference"] = (vals["bank_reference"] or "").strip().upper() or False
        return super().write(vals)

    def unlink(self):
        raise UserError(_("Use cancellation to preserve the instrument history."))

    def _transition(self, origin, target, values=None):
        self.ensure_one()
        self._serialize()
        if self.state not in origin:
            raise UserError(_("This instrument cannot move to %s from its current stage.", target))
        return super(TradeFinance, self).write(dict(values or {}, state=target, **{f"{target}_at": fields.Datetime.now()}))

    def action_submit(self):
        self.ensure_one()
        self._verify_access()
        self._check_terms()
        return self._transition(("draft",), "submitted")

    def action_approve(self):
        return self._transition(("submitted",), "approved")

    def action_issue(self):
        self.ensure_one()
        self._serialize()
        self._check_terms()
        if not self.bank_reference or not self.issue_date:
            raise UserError(_("Record the actual bank reference and issue date before filing issuance."))
        if self.issue_date > fields.Date.today():
            raise UserError(_("An actual issue date cannot be in the future."))
        return self._transition(("approved",), "issued")

    def action_close(self):
        self.ensure_one()
        self._serialize()
        if self.document_ids.filtered(lambda row: row.state != "reviewed"):
            raise UserError(_("Review the checklist documents before closure."))
        if self.drawing_ids.filtered(lambda row: row.state == "draft"):
            raise UserError(_("Confirm or cancel draft drawings before closure."))
        for row in self.drawing_ids.filtered(lambda row: row.state == "confirmed"):
            row._check_move()
        for row in self.charge_ids:
            row._check_move()
        return self._transition(("issued",), "closed")

    def action_cancel(self):
        self.ensure_one()
        self._serialize()
        if self.drawing_ids.filtered(lambda row: row.state == "confirmed") or self.charge_ids:
            raise UserError(_("Resolve confirmed drawings or recorded charges before cancellation."))
        return self._transition(("draft", "submitted", "approved", "issued"), "cancelled")

    def action_amend(self, amount, expiry_date, latest_shipment_date, reason):
        self.ensure_one()
        self._serialize()
        if self.state != "issued" or not isinstance(reason, str) or not reason.strip():
            raise UserError(_("An issued instrument and a documented amendment reason are required."))
        if (type(amount) not in (float, int) or not _positive(amount, self.currency_id)
                or self.currency_id.compare_amounts(amount, self.drawn_amount) < 0):
            raise ValidationError(_("An amended limit cannot be below confirmed drawings."))
        expiry_date = fields.Date.to_date(expiry_date)
        latest_shipment_date = fields.Date.to_date(latest_shipment_date)
        if not expiry_date or any(row.date > expiry_date for row in self.drawing_ids if row.state == "confirmed"):
            raise ValidationError(_("Expiry cannot precede a recorded confirmed drawing."))
        return super(TradeFinance, self).write({
            "amount": amount, "expiry_date": expiry_date, "latest_shipment_date": latest_shipment_date,
            "amendment_reason": reason.strip(), "amendment_count": self.amendment_count + 1,
        })


class TradeFinanceMoveClaim(models.Model):
    _name = "exim.trade.finance.move.claim"
    _description = "Internal Exclusive Trade Finance Accounting Evidence Claim"

    move_id = fields.Many2one("account.move", required=True, ondelete="restrict")
    drawing_id = fields.Many2one("exim.trade.finance.drawing", ondelete="cascade")
    charge_id = fields.Many2one("exim.trade.finance.charge", ondelete="cascade")

    _one_move_owner = models.Constraint("UNIQUE(move_id)", "The accounting document is already used in trade finance.")
    _exclusive_owner = models.Constraint(
        "CHECK ((drawing_id IS NOT NULL) <> (charge_id IS NOT NULL))",
        "The accounting document claim must have exactly one evidence owner.",
    )
    _one_drawing_claim = models.Constraint("UNIQUE(drawing_id)", "The drawing already claims accounting evidence.")
    _one_charge_claim = models.Constraint("UNIQUE(charge_id)", "The bank charge already claims accounting evidence.")


class FinanceEvidence(models.AbstractModel):
    _name = "exim.trade.finance.evidence.mixin"
    _description = "Trade finance child evidence protections"
    _allowed_edit_states = ("draft", "submitted", "approved", "issued")
    _evidence_controls = set()
    _claim_owner = None

    finance_id = fields.Many2one("exim.trade.finance", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="finance_id.company_id", readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        parents = self.env["exim.trade.finance"]
        for vals in vals_list:
            _protect_defaults(self.env, vals, self._evidence_controls | {"company_id"})
            parent_id = vals.get("finance_id") or self.env.context.get("default_finance_id")
            if type(parent_id) is not int or parent_id < 1:
                raise ValidationError(_("Select the trade finance instrument."))
            row = parents.browse(parent_id).exists()
            if not row:
                raise AccessError(_("This trade finance instrument cannot be accessed."))
            parents |= row
        parents._serialize()
        if any(parent.state not in self._allowed_edit_states for parent in parents):
            raise UserError(_("Evidence cannot be created at this instrument stage."))
        rows = super().create(vals_list)
        rows._sync_move_claims()
        return rows

    def _sync_move_claims(self):
        owner = self._claim_owner
        if not owner or not self:
            return
        claims = self.env["exim.trade.finance.move.claim"].sudo()
        for row in self.sorted("id"):
            claim = claims.search([(owner, "=", row.id)], limit=1)
            if not row.move_id:
                if claim:
                    claim.unlink()
                continue
            if claim.move_id == row.move_id:
                continue
            if claims.search_count([("move_id", "=", row.move_id.id)], limit=1):
                raise ValidationError(_("The accounting document is already used in trade finance."))
            if claim:
                claim.move_id = row.move_id
            else:
                claims.create({owner: row.id, "move_id": row.move_id.id})

    def _lock_evidence(self, operation="write"):
        self.check_access(operation)
        parents = self.finance_id
        parents._serialize()
        for row in self:
            if row.finance_id.state not in self._allowed_edit_states:
                raise UserError(_("Evidence cannot be changed at this instrument stage."))
        self.invalidate_recordset()

    def write(self, vals):
        if (self._evidence_controls | {"finance_id", "company_id"}).intersection(vals):
            raise AccessError(_("Use the evidence workflow to set protected fields."))
        self._lock_evidence()
        result = super().write(vals)
        if "move_id" in vals:
            self._sync_move_claims()
        return result

    def unlink(self):
        self._lock_evidence("unlink")
        if any(record.finance_id.state != "draft" for record in self):
            raise UserError(_("Evidence cannot be deleted after submission."))
        return super().unlink()

    def _documented_move(self, partner, move_types):
        self.ensure_one()
        move = self.move_id.sudo()
        if not move:
            return move
        if (move.company_id != self.finance_id.company_id
                or move.partner_id.commercial_partner_id != partner.commercial_partner_id
                or move.move_type not in move_types):
            raise ValidationError(_("Linked accounting evidence must match company, commercial party and document type."))
        if "reversed_entry_id" in move._fields and move.reversed_entry_id:
            raise ValidationError(_("A reversal document is not valid as original trade finance evidence."))
        if self.env["account.move"].sudo().search_count([
            ("company_id", "=", move.company_id.id), ("reversed_entry_id", "=", move.id),
            ("state", "=", "posted"),
        ], limit=1):
            raise ValidationError(_("Linked accounting evidence has a posted reversal. Review it before proceeding."))
        return move


class TradeFinanceDocument(models.Model):
    _name = "exim.trade.finance.document"
    _description = "Trade Finance Document Checklist"
    _inherit = ["exim.trade.finance.evidence.mixin"]
    _evidence_controls = {"state"}

    name = fields.Char(required=True)
    state = fields.Selection([("missing", "Missing"), ("received", "Received"), ("reviewed", "Reviewed")], default="missing", required=True, readonly=True)
    reference = fields.Char()
    _document_unique = models.Constraint("UNIQUE(finance_id, name)", "This checklist document is already recorded.")

    def write(self, vals):
        self._lock_evidence()
        if any(row.state == "reviewed" for row in self):
            raise UserError(_("Reviewed evidence is locked."))
        return super().write(vals)

    def _document_transition(self, source, target):
        self.ensure_one()
        self._lock_evidence()
        if self.state != source or not (self.reference or "").strip():
            raise UserError(_("Record an evidence reference and follow the document checklist steps."))
        return super(FinanceEvidence, self).write({"state": target})

    def action_receive(self):
        return self._document_transition("missing", "received")

    def action_review(self):
        return self._document_transition("received", "reviewed")


class TradeFinanceDrawing(models.Model):
    _name = "exim.trade.finance.drawing"
    _description = "Trade Finance Drawing"
    _inherit = ["exim.trade.finance.evidence.mixin"]
    _allowed_edit_states = ("issued",)
    _evidence_controls = {"state"}
    _claim_owner = "drawing_id"

    currency_id = fields.Many2one(related="finance_id.currency_id", readonly=True)
    amount = fields.Monetary(required=True)
    date = fields.Date(required=True, default=fields.Date.today)
    move_id = fields.Many2one("account.move", string="Posted invoice or bill", ondelete="restrict")
    reference = fields.Char(required=True)
    state = fields.Selection([("draft", "Draft"), ("confirmed", "Confirmed"), ("cancelled", "Cancelled")],
                             default="draft", required=True, readonly=True, index=True)
    _drawing_move_unique = models.Constraint("UNIQUE(move_id)", "An accounting document may only be linked to one drawing.")
    _drawing_reference_unique = models.Constraint("UNIQUE(finance_id, reference)", "This drawing reference is already recorded.")

    @api.constrains("amount", "reference", "date", "move_id")
    def _validate_drawing(self):
        for record in self:
            if not _positive(record.amount, record.currency_id) or not (record.reference or "").strip():
                raise ValidationError(_("Enter a positive drawing amount and a reference."))
            if record.move_id:
                record._check_move(require_posted=False)

    def _check_move(self, require_posted=True):
        self.ensure_one()
        instrument = self.finance_id
        move = self._documented_move(instrument.partner_id, ("out_invoice",) if instrument.direction == "export" else ("in_invoice",))
        if not move:
            return
        if move.state == "cancel" or (require_posted and move.state != "posted"):
            raise ValidationError(_("Confirm the drawing only against posted, active accounting evidence."))
        sale = instrument.sale_id.sudo()
        purchase = instrument.purchase_id.sudo()
        products = move.invoice_line_ids.filtered(lambda line: line.display_type == "product")
        if sale and (not products or any(line.sale_line_ids.order_id != sale for line in products)):
            raise ValidationError(_("Every invoice line must be allocated exclusively to the instrument's sales order."))
        if purchase and (not products or any(line.purchase_line_id.order_id != purchase for line in products)):
            raise ValidationError(_("Every bill line must be allocated exclusively to the instrument's purchase order."))
        if require_posted:
            capacity = _native_fx(move.amount_total, move.currency_id, self.currency_id.sudo(),
                                  instrument.company_id.sudo(), self.date)
            if self.currency_id.compare_amounts(self.amount, capacity) > 0:
                raise ValidationError(_("The drawing exceeds the linked invoice or bill total."))

    def write(self, vals):
        self._lock_evidence()
        if any(row.state != "draft" for row in self):
            raise UserError(_("Only draft drawings can be edited."))
        return super().write(vals)

    def action_confirm(self):
        self.ensure_one()
        self._lock_evidence()
        instrument = self.finance_id
        if self.state != "draft":
            raise UserError(_("Only a draft drawing may be confirmed."))
        if not instrument.issue_date or not instrument.issue_date <= self.date <= instrument.expiry_date or self.date > fields.Date.today():
            raise ValidationError(_("Drawing date must be historical or today and within the issued instrument term."))
        if instrument.currency_id.compare_amounts(self.amount, instrument.remaining_amount) > 0:
            raise ValidationError(_("The drawing exceeds the remaining instrument amount."))
        self._check_move()
        return super(FinanceEvidence, self).write({"state": "confirmed"})

    def action_cancel(self):
        self.ensure_one()
        self._lock_evidence()
        if self.state != "draft":
            raise UserError(_("Only draft drawings can be cancelled. A confirmed drawing is retained as historical evidence."))
        return super(FinanceEvidence, self).write({"state": "cancelled"})


class TradeFinanceCharge(models.Model):
    _name = "exim.trade.finance.charge"
    _description = "Trade Finance Bank Charge"
    _inherit = ["exim.trade.finance.evidence.mixin"]
    _allowed_edit_states = ("issued",)
    _evidence_controls = {"company_amount", "company_currency_id"}
    _claim_owner = "charge_id"

    currency_id = fields.Many2one("res.currency", required=True, default=lambda self: self.env.company.currency_id)
    company_currency_id = fields.Many2one(related="finance_id.company_id.currency_id", readonly=True)
    company_amount = fields.Monetary(currency_field="company_currency_id", compute="_compute_company_amount", store=True, readonly=True)
    amount = fields.Monetary(required=True)
    date = fields.Date(required=True, default=fields.Date.today)
    reference = fields.Char(required=True)
    move_id = fields.Many2one("account.move", string="Optional posted bank fee bill", ondelete="restrict")
    _charge_move_unique = models.Constraint("UNIQUE(move_id)", "An accounting document may only be linked to one bank charge.")
    _charge_reference_unique = models.Constraint("UNIQUE(finance_id, reference)", "This charge reference is already recorded.")

    @api.depends("amount", "date", "currency_id", "finance_id.company_id.currency_id")
    def _compute_company_amount(self):
        for row in self:
            company = row.finance_id.company_id
            row.company_amount = _native_fx(row.amount, row.currency_id, company.currency_id, company, row.date) if (
                row.amount and row.currency_id and company and row.date) else 0

    @api.constrains("amount", "currency_id", "date", "reference", "move_id")
    def _validate_charge(self):
        for row in self:
            if not _positive(row.amount, row.currency_id) or not (row.reference or "").strip():
                raise ValidationError(_("Enter a positive bank charge amount and a reference."))
            if row.date > fields.Date.today():
                raise ValidationError(_("A recorded bank charge cannot have a future date."))
            row._check_move()

    def _check_move(self):
        self.ensure_one()
        move = self._documented_move(self.finance_id.bank_id, ("in_invoice",))
        if not move:
            return
        products = move.invoice_line_ids.filtered(lambda line: line.display_type == "product")
        expense_types = ("expense", "expense_direct_cost", "expense_depreciation")
        if move.state != "posted" or not products or any(line.account_id.account_type not in expense_types for line in products):
            raise ValidationError(_("Link a posted bank bill with expense accounts on every billed line."))
        # Recorded fees are constrained by the actual tax-inclusive bank bill
        # total; taxes are not independently allocated here.
        amount = _native_fx(move.amount_total, move.currency_id, self.currency_id.sudo(),
                            self.finance_id.company_id.sudo(), self.date)
        if self.currency_id.compare_amounts(self.amount, amount) > 0:
            raise ValidationError(_("The recorded bank charge exceeds the linked bank bill total."))
