import math
import re
from urllib.parse import urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL


OPS = "exim_export_operations.group_exim_operations"
FIN = "exim_quote_review.group_exim_finance"
BILLING = "account.group_account_invoice"
MODES = [("fcl", "Sea FCL"), ("lcl", "Sea LCL"), ("bulk", "Sea Bulk"),
         ("air", "Air"), ("road", "Road")]
SEA = {"fcl", "lcl", "bulk"}
STATES = [("draft", "Planning"), ("booked", "Booked"), ("transit", "In Transit"),
          ("arrived", "Arrived"), ("delivered", "Delivered"), ("review", "Finance Review"),
          ("closed", "Closed")]
COST_KINDS = [("surcharge", "Surcharge"), ("base", "Carrier freight"), ("handling", "Handling"),
              ("demurrage", "Demurrage"), ("detention", "Detention"), ("other", "Other")]


def normalized_container(number):
    return re.sub(r"\s+", "", (number or "").upper())


def valid_container(number):
    number = normalized_container(number)
    if not re.fullmatch(r"[A-Z]{3}[UJZ][0-9]{7}", number):
        return False
    alphabet = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", (i for i in range(10, 39) if i % 11)))
    weighted = sum((int(c) if c.isdigit() else alphabet[c]) * (2 ** p)
                   for p, c in enumerate(number[:10]))
    return weighted % 11 % 10 == int(number[10])


def valid_imo(value):
    match = re.fullmatch(r"(?:IMO\s*)?([0-9]{7})", (value or "").strip().upper())
    if not match:
        return False
    number = match.group(1)
    return sum(int(c) * (7 - i) for i, c in enumerate(number[:6])) % 10 == int(number[6])


def _bounded(value, high=10_000_000_000_000):
    return math.isfinite(value) and 0 <= value <= high


class FreightLocation(models.Model):
    _name = "exim.freight.location"
    _description = "Source-attributed transport location"
    _order = "code"

    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company, index=True)
    name = fields.Char(required=True)
    code = fields.Char(required=True)
    country_id = fields.Many2one("res.country", required=True, ondelete="restrict")
    source_url = fields.Char(required=True, help="Official UN/LOCODE publication used to check this location.")
    verified_on = fields.Date(required=True, default=fields.Date.context_today)
    active = fields.Boolean(default=True)
    _unique_location = models.Constraint("unique(company_id,code)", "This location code already exists in the company.")

    @api.constrains("code", "country_id", "source_url", "verified_on")
    def _check_code(self):
        for row in self:
            if not re.fullmatch(r"[A-Z]{2}[A-Z2-9]{3}", row.code or "") or row.code[:2] != row.country_id.code:
                raise ValidationError(_("Enter a 5-character UN/LOCODE matching the selected country."))
            parsed = urlsplit(row.source_url or "")
            if parsed.scheme != "https" or parsed.hostname not in {"unece.org", "unlocode.unece.org", "service.unece.org"} or parsed.username or parsed.password:
                raise ValidationError(_("Use an official HTTPS UNECE source. The source is recorded, not fetched."))
            if row.verified_on > fields.Date.context_today(row):
                raise ValidationError(_("The verification date cannot be in the future."))

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(v, code=(v.get("code") or "").strip().upper(),
                          company_id=v.get("company_id", self.env.company.id)) for v in vals_list]
        if not self.env.su and any(v.get("company_id", self.env.company.id) != self.env.company.id for v in vals_list):
            raise AccessError(_("Record locations only in the active company."))
        return super().create(vals_list)

    def write(self, vals):
        if set(vals) - {"active"}:
            raise UserError(_("Historical source and code cannot be edited. Archive obsolete locations."))
        return super().write(vals)


class AdvancedFreight(models.Model):
    _name = "exim.advanced.freight"
    _description = "Advanced freight operations file"
    _inherit = ["mail.thread"]
    _order = "id desc"
    _check_company_auto = True

    name = fields.Char(required=True, readonly=True, default="New", copy=False)
    picking_id = fields.Many2one("stock.picking", required=True, index=True, check_company=True, ondelete="restrict")
    company_id = fields.Many2one(related="picking_id.company_id", store=True, index=True)
    partner_id = fields.Many2one(related="picking_id.partner_id", store=True)
    carrier_id = fields.Many2one("res.partner", check_company=True, ondelete="restrict")
    owner_id = fields.Many2one("res.users", required=True, default=lambda self: self.env.user, readonly=True)
    mode = fields.Selection(MODES, required=True, default="fcl", tracking=True)
    state = fields.Selection(STATES, required=True, default="draft", tracking=True, readonly=True)
    booking_reference = fields.Char(tracking=True)
    transport_document = fields.Char(string="B/L, AWB or road consignment reference", tracking=True)
    vessel_name = fields.Char()
    imo_number = fields.Char()
    voyage = fields.Char()
    currency_id = fields.Many2one("res.currency", required=True, readonly=True, default=lambda self: self.env.company.currency_id)
    rate_source = fields.Char(help="Carrier quote/ref and rate terms; not live rates.")
    rate_valid_until = fields.Date()
    rate_basis = fields.Selection([("flat", "Lump sum"), ("kg", "Per chargeable kg"),
                                   ("cbm", "Per CBM"), ("box", "Per container")], required=True, default="flat")
    rate_amount = fields.Monetary(help="Base rate in the file currency, excluding separate surcharges.")
    cost_source = fields.Selection([("manual", "Advanced Freight charges"), ("desk", "Freight Desk booking and actuals")],
                                   required=True, default="manual", tracking=True)
    freight_booking_id = fields.Many2one("exim.freight.booking", readonly=True, ondelete="restrict")
    desk_reference = fields.Char(readonly=True)
    desk_estimate = fields.Monetary(readonly=True)
    air_divisor = fields.Float(default=6000, help="cm³/kg; use the documented carrier divisor.")
    leg_ids = fields.One2many("exim.advanced.freight.leg", "freight_id")
    cargo_ids = fields.One2many("exim.advanced.freight.cargo", "freight_id")
    container_ids = fields.One2many("exim.advanced.freight.container", "freight_id")
    cost_ids = fields.One2many("exim.advanced.freight.cost", "freight_id")
    gross_kg = fields.Float(compute="_compute_totals")
    cbm = fields.Float(compute="_compute_totals")
    chargeable_kg = fields.Float(compute="_compute_totals")
    estimated_cost = fields.Monetary(compute="_compute_totals")
    actual_cost = fields.Monetary(compute="_compute_totals")
    actual_recorded = fields.Boolean(compute="_compute_totals")
    nominal_teu = fields.Float(compute="_compute_operations", digits=(16, 2))
    late_legs = fields.Integer(compute="_compute_operations")
    variance = fields.Monetary(compute="_compute_totals")
    dd_exposure = fields.Monetary(compute="_compute_totals", help="Estimated only; not automatically charged to the ledger.")
    review_note = fields.Text(tracking=True)
    reviewed_by = fields.Many2one("res.users", readonly=True, tracking=True)
    reviewed_at = fields.Datetime(readonly=True)
    approved_estimate = fields.Monetary(readonly=True)
    approved_actual = fields.Monetary(readonly=True)
    mutation_serial = fields.Integer(default=0, readonly=True, copy=False)
    _one_picking = models.Constraint("unique(picking_id)", "A freight file already exists for this transfer.")
    _protected = {"name", "state", "owner_id", "company_id", "currency_id", "freight_booking_id",
                  "desk_reference", "desk_estimate", "reviewed_by", "reviewed_at", "approved_estimate", "approved_actual", "mutation_serial"}

    @api.depends("cargo_ids.volume_cbm", "cargo_ids.total_kg", "mode", "air_divisor",
                 "container_ids.demurrage", "container_ids.detention", "rate_basis", "rate_amount",
                 "cost_ids.stage", "cost_ids.amount", "cost_source", "desk_estimate", "currency_id",
                 "freight_booking_id.charge_ids.amount", "state", "approved_actual", "approved_estimate")
    def _compute_totals(self):
        for row in self:
            row.gross_kg = sum(row.cargo_ids.mapped("total_kg"))
            row.cbm = sum(row.cargo_ids.mapped("volume_cbm"))
            vol_kg = row.cbm * 1_000_000 / row.air_divisor if row.air_divisor > 0 else 0
            row.chargeable_kg = max(vol_kg, row.gross_kg) if row.mode == "air" else row.gross_kg
            row.dd_exposure = row.currency_id.round(sum(row.container_ids.mapped("demurrage"))
                                                    + sum(row.container_ids.mapped("detention")))
            if row.state == "closed":
                est, actual, recorded = row.approved_estimate, row.approved_actual, True
            elif row.cost_source == "desk":
                # Read only charge amounts on the exact same authorized picking's booking.
                charges = row.freight_booking_id.sudo().filtered(
                    lambda b: b.company_id == row.company_id and b.picking_id == row.picking_id
                    and b.currency_id == row.currency_id).charge_ids
                est, actual, recorded = row.desk_estimate, sum(charges.mapped("amount")), bool(charges)
            else:
                factor = {"flat": 1, "kg": row.chargeable_kg, "cbm": row.cbm, "box": len(row.container_ids)}.get(row.rate_basis, 1)
                actuals = row.cost_ids.filtered(lambda c: c.stage == "actual")
                est = row.rate_amount * factor + sum(row.cost_ids.filtered(lambda c: c.stage == "estimate").mapped("amount"))
                actual, recorded = sum(actuals.mapped("amount")), bool(actuals)
            row.estimated_cost = row.currency_id.round(est)
            row.actual_cost = row.currency_id.round(actual)
            row.actual_recorded = recorded
            row.variance = row.currency_id.round(actual - est) if recorded else 0

    @api.depends("container_ids.size", "leg_ids.planned_arrival", "leg_ids.actual_arrival")
    def _compute_operations(self):
        now = fields.Datetime.now()
        for row in self:
            row.nominal_teu = sum({"20": 1., "40": 2., "45": 2.25}.get(c.size, 0.) for c in row.container_ids)
            row.late_legs = sum(1 for l in row.leg_ids if l.planned_arrival and (l.actual_arrival or now) > l.planned_arrival)

    @api.model
    def _check_operator(self):
        if not self.env.su and not self.env.user.has_group(OPS):
            raise AccessError(_("Advanced Freight is edited by Operations."))

    def _check_reviewer(self):
        self.ensure_one()
        if not self.env.su and (self.company_id != self.env.company
                or self.company_id.sudo().exim_finance_user_id != self.env.user
                or not self.env.user.has_group(FIN) or not self.env.user.has_group(BILLING)):
            raise AccessError(_("Only the assigned Finance reviewer with Billing may decide this file."))

    @api.model
    def _checked_picking(self, pid):
        if type(pid) is not int or pid <= 0:
            raise ValidationError(_("Select a native transfer."))
        picking = self.env["stock.picking"].search([
            ("id", "=", pid), ("company_id", "=", self.env.company.id), ("state", "!=", "cancel")], limit=1)
        if not picking:
            raise AccessError(_("This transfer is not available in the active company."))
        if picking.picking_type_code == "outgoing":
            picking._check_exim_operator()
        self._check_native_link(picking)
        return picking

    @api.model
    def _check_native_link(self, picking):
        # Caller already established the freight file/transfer scope before using this narrow read.
        if picking.company_id != self.env.company or picking.state == "cancel":
            raise AccessError(_("Select an active transfer in the current company."))
        if picking.picking_type_code == "outgoing":
            if not picking.exim_is_export_delivery:
                raise ValidationError(_("Select an approved export delivery."))
        elif picking.picking_type_code == "incoming":
            po = picking.sudo().purchase_id
            if not po or po.company_id != self.env.company or po.state != "purchase":
                raise ValidationError(_("Select an active receipt from a confirmed purchase order."))
            if not self.env["exim.import.case"].sudo().search_count([
                ("purchase_id", "=", po.id), ("company_id", "=", self.env.company.id)], limit=1):
                raise ValidationError(_("Link the purchase order to Import Desk first."))
        else:
            raise ValidationError(_("Choose an approved export delivery or linked import receipt."))

    @api.model_create_multi
    def create(self, vals_list):
        self._check_operator()
        rows = []
        for raw in vals_list:
            if not self.env.su and (set(raw) & self._protected or any("default_" + x in self.env.context for x in self._protected)):
                raise AccessError(_("Freight audit and currency fields are set by the application."))
            vals = dict(raw)
            p = self._checked_picking(vals.get("picking_id") or self.env.context.get("default_picking_id"))
            book = self.env["exim.freight.booking"].sudo().search([
                ("picking_id", "=", p.id), ("company_id", "=", p.company_id.id)], limit=1)
            currency = book.currency_id or p.sudo().sale_id.currency_id or p.sudo().purchase_id.currency_id or p.company_id.currency_id
            vals.update(picking_id=p.id, name=self.env["ir.sequence"].sudo().next_by_code("exim.advanced.freight"),
                        state="draft", owner_id=self.env.uid, currency_id=currency.id,
                        freight_booking_id=book.id or False, desk_reference=book.booking_reference,
                        desk_estimate=book.agreed_total)
            if book and not vals.get("booking_reference"):
                vals["booking_reference"] = book.booking_reference
            if book and not vals.get("carrier_id"):
                vals["carrier_id"] = book.offer_id.forwarder_id.id
            rows.append(vals)
        return super().create(rows)

    def _serialize_freight(self):
        # An actual row mutation, not a row lock alone, conflicts with a stale
        # REPEATABLE READ snapshot in simultaneous capacity/state changes.
        rows = self.sorted("id")
        rows.flush_recordset(["mutation_serial"])
        for row in rows:
            self.env.cr.execute(SQL("UPDATE %s SET mutation_serial = mutation_serial + 1 WHERE id = %s",
                                    SQL.identifier(self._table), row.id))
        rows.invalidate_recordset(["mutation_serial"])
        rows.invalidate_recordset()

    def _ops_editable(self):
        self._check_operator()
        self.check_access("write")
        self._serialize_freight()
        if any(f.company_id != self.env.company or f.state in ("review", "closed") for f in self):
            raise AccessError(_("Only active-company files outside Finance review may be edited."))
        for f in self:
            self._checked_picking(f.picking_id.id)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & (self._protected | {"picking_id"}):
                raise AccessError(_("Use workflow actions; the shipment and audit fields are fixed."))
            self._ops_editable()
            if set(vals) & {"mode", "cost_source", "rate_basis", "rate_amount", "rate_source", "rate_valid_until", "air_divisor"}:
                if any(row.state != "draft" for row in self):
                    raise UserError(_("Rate basis, source and mode are locked after booking."))
        return super().write(vals)

    def unlink(self):
        raise AccessError(_("Freight files are retained for audit."))

    @api.constrains("mode", "rate_amount", "air_divisor", "rate_basis", "imo_number", "cost_source",
                    "freight_booking_id", "rate_valid_until", "container_ids", "cost_ids")
    def _check_terms(self):
        for row in self:
            if not _bounded(row.rate_amount) or not _bounded(row.air_divisor, 100_000) or row.air_divisor < 1000:
                raise ValidationError(_("Enter a valid nonnegative rate and air divisor of 1,000–100,000 cm³/kg."))
            if row.imo_number and (row.mode not in SEA or not valid_imo(row.imo_number)):
                raise ValidationError(_("Enter a valid seven-digit IMO ship identifier for a sea file."))
            if row.mode not in ("fcl", "lcl") and (row.container_ids or row.rate_basis == "box"):
                raise ValidationError(_("Container records and per-container rates require FCL or LCL."))
            if row.rate_basis == "kg" and row.mode != "air":
                raise ValidationError(_("Chargeable-kg rate basis is for air shipments."))
            if row.cost_source == "desk" and not row.freight_booking_id:
                raise ValidationError(_("Freight Desk cost source requires an existing booking captured at file creation."))
            if row.cost_source == "desk" and row.cost_ids:
                raise ValidationError(_("Keep Advanced Freight charges separate from Freight Desk costs."))

    def _change_state(self, expected, target):
        self.ensure_one()
        self._ops_editable()
        if self.state != expected:
            raise UserError(_("This action is not available from the current stage."))
        return super(AdvancedFreight, self).write({"state": target})

    def action_book(self):
        self.ensure_one()
        self._ops_editable()
        if not (self.carrier_id and (self.booking_reference or "").strip() and self.leg_ids and self.cargo_ids):
            raise UserError(_("Record a carrier, booking reference, routing legs and cargo before marking booked."))
        if self.mode == "fcl" and (not self.container_ids or any(not c.container_id for c in self.cargo_ids)):
            raise UserError(_("Assign all FCL cargo to recorded containers before booking."))
        if self.cost_source == "manual" and (
            not (self.rate_source or "").strip() or not self.rate_valid_until
            or self.rate_valid_until < fields.Date.context_today(self)):
            raise UserError(_("Record an unexpired rate reference before booking."))
        self.leg_ids._check_times()
        self.container_ids._check_container()
        return self._change_state("draft", "booked")

    def action_depart(self):
        self.ensure_one()
        self._ops_editable()
        if not self.leg_ids.sorted("sequence")[:1].actual_departure:
            raise UserError(_("Record actual departure on the first leg."))
        return self._change_state("booked", "transit")

    def action_arrive(self):
        self.ensure_one()
        self._ops_editable()
        if not self.leg_ids or any(not l.actual_departure or not l.actual_arrival for l in self.leg_ids):
            raise UserError(_("Record actual departure and arrival for all routing legs."))
        return self._change_state("transit", "arrived")

    def action_deliver(self):
        self.ensure_one()
        self._ops_editable()
        if self.picking_id.state != "done":
            raise UserError(_("Validate the native Inventory transfer before recording freight delivery."))
        if not (self.transport_document or "").strip():
            raise UserError(_("Record the B/L, AWB or consignment document reference."))
        return self._change_state("arrived", "delivered")

    def action_submit_review(self):
        self.ensure_one()
        self._ops_editable()
        if not self.actual_recorded:
            raise UserError(_("Record actual freight cost evidence before requesting review."))
        if self.mode == "fcl" and any(not c.container_id for c in self.cargo_ids):
            raise UserError(_("Assign all FCL cargo to its containers before review."))
        return self._change_state("delivered", "review")

    def _review(self, approve, reason):
        self.ensure_one()
        self.check_access("read")
        self._check_reviewer()
        row = self.sudo()
        row._serialize_freight()
        row._check_native_link(row.picking_id)
        if row.picking_id.state != "done":
            raise UserError(_("The native Inventory transfer must remain completed."))
        if row.state != "review":
            raise UserError(_("Only submitted freight files can be reviewed."))
        reason = (reason or "").strip()
        if not 5 <= len(reason) <= 1000:
            raise UserError(_("Document the Finance decision in 5–1,000 characters."))
        vals = {"state": "closed" if approve else "delivered", "review_note": reason,
                "reviewed_by": self.env.uid, "reviewed_at": fields.Datetime.now()}
        if approve:
            if not row.actual_recorded or not (row.transport_document or "").strip():
                raise UserError(_("Actual freight charges and a transport reference are required."))
            if not row.leg_ids or any(not l.actual_departure or not l.actual_arrival for l in row.leg_ids):
                raise UserError(_("All routing legs must have actual timestamps before closure."))
            row.leg_ids._check_times()
            row.container_ids._check_container()
            vals.update(approved_estimate=row.estimated_cost, approved_actual=row.actual_cost)
        return super(AdvancedFreight, row).write(vals)


class AdvancedFreightLine(models.AbstractModel):
    _name = "exim.advanced.freight.line.mixin"
    _description = "Company-scoped freight detail"

    freight_id = fields.Many2one("exim.advanced.freight", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="freight_id.company_id", store=True, index=True)
    currency_id = fields.Many2one(related="freight_id.currency_id")

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su:
            if any("company_id" in v or "currency_id" in v for v in vals_list):
                raise AccessError(_("Freight detail company and currency follow the file."))
            parent_ids = {v.get("freight_id", self.env.context.get("default_freight_id")) for v in vals_list}
            if any(type(v) is not int or v <= 0 for v in parent_ids):
                raise AccessError(_("A freight file is required."))
            parents = self.env["exim.advanced.freight"].browse(sorted(parent_ids))
            parents._ops_editable()
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su:
            if set(vals) & {"freight_id", "company_id", "currency_id"}:
                raise AccessError(_("A freight detail cannot be moved to another file."))
            self.freight_id._ops_editable()
        return super().write(vals)

    def unlink(self):
        if not self.env.su:
            self.freight_id._ops_editable()
            if any(r.freight_id.state != "draft" for r in self):
                raise UserError(_("Only planning details can be removed. Correct booked data without deleting its evidence."))
        return super().unlink()


class FreightLeg(models.Model):
    _name = "exim.advanced.freight.leg"
    _inherit = "exim.advanced.freight.line.mixin"
    _description = "Freight routing leg and dated milestones"
    _order = "sequence,id"
    _check_company_auto = True

    sequence = fields.Integer(required=True, default=10)
    from_id = fields.Many2one("exim.freight.location", required=True, check_company=True, ondelete="restrict")
    to_id = fields.Many2one("exim.freight.location", required=True, check_company=True, ondelete="restrict")
    planned_departure = fields.Datetime(required=True)
    planned_arrival = fields.Datetime(required=True)
    actual_departure = fields.Datetime()
    actual_arrival = fields.Datetime()
    service_reference = fields.Char(string="Voyage, flight or road service reference")
    _sequence_unique = models.Constraint("unique(freight_id,sequence)", "Leg sequence must be unique on this freight file.")

    @api.constrains("sequence", "from_id", "to_id", "planned_departure", "planned_arrival",
                    "actual_departure", "actual_arrival")
    def _check_times(self):
        for row in self:
            if (row.sequence < 1 or row.from_id == row.to_id
                    or row.planned_departure >= row.planned_arrival):
                raise ValidationError(_("Use a positive sequence, different locations, and arrival after departure."))
            if (row.freight_id.state in ("arrived", "delivered", "review", "closed")
                    and (not row.actual_departure or not row.actual_arrival)):
                raise ValidationError(_("Arrived freight retains actual times for each leg."))
            if row.actual_arrival and (not row.actual_departure or row.actual_arrival <= row.actual_departure):
                raise ValidationError(_("Actual arrival requires an earlier actual departure."))
            if any(d and d > fields.Datetime.now() for d in (row.actual_departure, row.actual_arrival)):
                raise ValidationError(_("Actual timestamps may not be in the future."))
        for f in self.freight_id:
            legs = f.leg_ids.sorted("sequence")
            if f.state in ("transit", "arrived", "delivered", "review", "closed") and not legs[:1].actual_departure:
                raise ValidationError(_("The first actual departure is required after dispatch."))
            for a, b in zip(legs, legs[1:]):
                if a.to_id != b.from_id or a.planned_arrival > b.planned_departure:
                    raise ValidationError(_("Consecutive legs must join the same transshipment point and cannot overlap."))
                if b.actual_departure and (not a.actual_arrival or a.actual_arrival > b.actual_departure):
                    raise ValidationError(_("Record the previous actual arrival no later than the next actual departure."))


    def unlink(self):
        parents = self.freight_id
        result = super().unlink()
        parents.leg_ids._check_times()
        return result


class FreightContainer(models.Model):
    _name = "exim.advanced.freight.container"
    _inherit = "exim.advanced.freight.line.mixin"
    _description = "Container record and configurable free time"

    number = fields.Char(required=True)
    size = fields.Selection([("20", "20 ft"), ("40", "40 ft"), ("45", "45 ft")], required=True, default="20")
    seal = fields.Char()
    capacity_cbm = fields.Float(required=True, help="Actual offered capacity in m³, not a universal rating.")
    payload_kg = fields.Float(required=True, help="Verified net payload limit, kg.")
    cargo_ids = fields.One2many("exim.advanced.freight.cargo", "container_id")
    used_cbm = fields.Float(compute="_compute_usage")
    used_kg = fields.Float(compute="_compute_usage")
    discharge_on = fields.Date()
    gate_out_on = fields.Date()
    empty_return_on = fields.Date()
    demurrage_free_days = fields.Integer()
    detention_free_days = fields.Integer()
    demurrage_day_rate = fields.Monetary()
    detention_day_rate = fields.Monetary()
    demurrage = fields.Monetary(compute="_compute_usage")
    detention = fields.Monetary(compute="_compute_usage")
    _one_number = models.Constraint("unique(freight_id,number)", "Container number is already recorded in this file.")

    @api.depends("cargo_ids.volume_cbm", "cargo_ids.total_kg", "discharge_on", "gate_out_on",
                 "empty_return_on", "demurrage_free_days", "detention_free_days",
                 "demurrage_day_rate", "detention_day_rate", "currency_id")
    def _compute_usage(self):
        for c in self:
            c.used_cbm = sum(c.cargo_ids.mapped("volume_cbm"))
            c.used_kg = sum(c.cargo_ids.mapped("total_kg"))
            dem = max(0, (c.gate_out_on - c.discharge_on).days - c.demurrage_free_days) if c.gate_out_on and c.discharge_on else 0
            det = max(0, (c.empty_return_on - c.gate_out_on).days - c.detention_free_days) if c.empty_return_on and c.gate_out_on else 0
            c.demurrage = c.currency_id.round(dem * c.demurrage_day_rate)
            c.detention = c.currency_id.round(det * c.detention_day_rate)

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(v, number=normalized_container(v.get("number"))) for v in vals_list]
        seen = set()
        for vals in vals_list:
            parent = vals.get("freight_id", self.env.context.get("default_freight_id"))
            key = (parent, vals["number"])
            if key in seen or self.search_count([("freight_id", "=", parent), ("number", "=", vals["number"])], limit=1):
                raise ValidationError(_("Container number is already recorded in this file."))
            seen.add(key)
        return super().create(vals_list)

    def write(self, vals):
        if "number" in vals:
            vals = dict(vals, number=normalized_container(vals["number"]))
            if any(self.search_count([("freight_id","=",r.freight_id.id),("number","=",vals["number"]),
                                      ("id","!=",r.id)],limit=1) for r in self):
                raise ValidationError(_("Container number is already recorded in this file."))
        return super().write(vals)

    @api.constrains("number", "freight_id", "capacity_cbm", "payload_kg", "discharge_on", "gate_out_on",
                    "empty_return_on", "demurrage_free_days", "detention_free_days",
                    "demurrage_day_rate", "detention_day_rate")
    def _check_container(self):
        for c in self:
            if c.freight_id.mode not in ("fcl", "lcl") or not valid_container(c.number):
                raise ValidationError(_("FCL/LCL container must pass the ISO 6346 check digit."))
            if (not _bounded(c.capacity_cbm, 200) or not c.capacity_cbm
                    or not _bounded(c.payload_kg, 100_000) or not c.payload_kg
                    or c.used_cbm > c.capacity_cbm + 1e-8 or c.used_kg > c.payload_kg + 1e-8):
                raise ValidationError(_("Manifest cargo exceeds this container's CBM or payload limit, or its capacity is invalid."))
            if (c.gate_out_on and (not c.discharge_on or c.gate_out_on < c.discharge_on)
                    or c.empty_return_on and (not c.gate_out_on or c.empty_return_on < c.gate_out_on)):
                raise ValidationError(_("Dates must follow discharge, gate out, then empty return."))
            if any(d and d > fields.Date.context_today(c) for d in (c.discharge_on, c.gate_out_on, c.empty_return_on)):
                raise ValidationError(_("Actual container dates cannot be in the future."))
            if not (0 <= c.demurrage_free_days <= 365 and 0 <= c.detention_free_days <= 365
                    and _bounded(c.demurrage_day_rate) and _bounded(c.detention_day_rate)):
                raise ValidationError(_("Free days and daily charges must be nonnegative and within range."))


class FreightCargo(models.Model):
    _name = "exim.advanced.freight.cargo"
    _inherit = "exim.advanced.freight.line.mixin"
    _description = "Measured freight manifest line"

    name = fields.Char(required=True, string="Cargo description")
    pieces = fields.Integer(required=True, default=1)
    length_cm = fields.Float(required=True)
    width_cm = fields.Float(required=True)
    height_cm = fields.Float(required=True)
    gross_kg_piece = fields.Float(required=True, string="Gross kg per piece")
    container_id = fields.Many2one("exim.advanced.freight.container", ondelete="restrict")
    volume_cbm = fields.Float(compute="_compute_measurements", digits=(16, 6))
    total_kg = fields.Float(compute="_compute_measurements", digits=(16, 3))

    @api.depends("pieces", "length_cm", "width_cm", "height_cm", "gross_kg_piece")
    def _compute_measurements(self):
        for l in self:
            l.volume_cbm = l.pieces * l.length_cm * l.width_cm * l.height_cm / 1_000_000
            l.total_kg = l.pieces * l.gross_kg_piece

    @api.constrains("pieces", "length_cm", "width_cm", "height_cm", "gross_kg_piece", "container_id", "freight_id")
    def _check_measurements(self):
        for row in self:
            if not 1 <= row.pieces <= 1_000_000 or any(not _bounded(v, 100_000) or not v for v in (
                    row.length_cm, row.width_cm, row.height_cm, row.gross_kg_piece)):
                raise ValidationError(_("Enter positive dimensions in cm and gross weight in kg per piece."))
            if row.container_id and row.container_id.freight_id != row.freight_id:
                raise ValidationError(_("A manifest line must use a container on the same freight file."))
        self.container_id._check_container()


class FreightCost(models.Model):
    _name = "exim.advanced.freight.cost"
    _inherit = "exim.advanced.freight.line.mixin"
    _description = "Referenced estimated or actual freight charge"

    kind = fields.Selection(COST_KINDS, required=True, default="surcharge")
    stage = fields.Selection([("estimate", "Estimated surcharge"), ("actual", "Actual supplier charge")],
                             required=True, default="estimate")
    reference = fields.Char(required=True)
    charge_on = fields.Date(required=True, default=fields.Date.context_today)
    amount = fields.Monetary(required=True)
    _unique_ref = models.Constraint("unique(freight_id,stage,reference)", "Charge reference is already recorded.")

    @api.constrains("stage", "amount", "reference", "charge_on", "freight_id", "kind")
    def _check_cost(self):
        for line in self:
            if not _bounded(line.amount) or not (line.reference or "").strip():
                raise ValidationError(_("Enter a nonnegative amount and evidence reference."))
            if line.freight_id.cost_source == "desk":
                raise ValidationError(_("Record actual charges in Freight Desk; they are not summed twice."))
            if line.stage == "actual" and line.charge_on > fields.Date.context_today(line):
                raise ValidationError(_("An actual charge cannot be dated in the future."))
            if line.stage == "estimate" and (line.kind == "base" or line.freight_id.state != "draft"):
                raise ValidationError(_("Base rate is entered on the file; estimate surcharges are locked after booking."))

    def write(self, vals):
        if not self.env.su and any(l.stage == "estimate" and l.freight_id.state != "draft" for l in self):
            raise UserError(_("Estimate surcharges are locked after booking."))
        return super().write(vals)


class FreightReview(models.TransientModel):
    _name = "exim.advanced.freight.review"
    _description = "Record a reasoned Finance freight decision"

    freight_id = fields.Many2one("exim.advanced.freight", required=True, readonly=True)
    reason = fields.Text(required=True)

    def action_approve(self):
        self.ensure_one()
        self.check_access("read")
        self.freight_id._review(True, self.reason)
        return {"type": "ir.actions.act_window_close"}

    def action_return(self):
        self.ensure_one()
        self.check_access("read")
        self.freight_id._review(False, self.reason)
        return {"type": "ir.actions.act_window_close"}
