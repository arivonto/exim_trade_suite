from collections import Counter
from datetime import date, datetime, time, timedelta
import re

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_advanced_freight.models.advanced import MODES, STATES
from odoo.addons.exim_trade_documents.models.trade_documents import CORE_KINDS, KINDS

PAGE = "trade_control_tower"
SCAN_LIMIT = 500
ROW_LIMIT = 18
FIN = "exim_quote_review.group_exim_finance"
ACCOUNT = "account.group_account_invoice"
OPS = "exim_export_operations.group_exim_operations"


def _row(ref, category, status, target, ident, when=None, note="", tone="normal"):
    return dict(ref=ref, category=category, status=status, target=target, id=ident,
                when=fields.Datetime.to_string(when)[:16] if when else None, note=note, tone=tone)


def _series(counts, choices):
    return [dict(label=label, amount=counts.get(key, 0)) for key, label in choices]


class ControlTowerWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _tower_roles(self):
        user = self.env.user
        internal = user.has_group("base.group_user")
        ops = internal and user.has_group(OPS)
        finance = (internal and user.has_group(FIN) and user.has_group(ACCOUNT)
                   and self.env.company.sudo().exim_finance_user_id == user)
        return ops, finance

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        if page != PAGE:
            data = super().get_screen(page, ident, term, payer)
            if any(self._tower_roles()):
                data["nav"].insert(1, {"key": PAGE, "label": "Trade Control Tower"})
            return data
        ops, finance = self._tower_roles()
        if not (ops or finance):
            raise AccessError(_("Control Tower is restricted to Operations and assigned Finance."))
        data = super().get_screen("desk")
        data["nav"].insert(1, {"key": PAGE, "label": "Trade Control Tower"})
        data.update(page=PAGE, active=PAGE, ident=None, title="Trade Control Tower",
                    subtitle="Monitor operational exceptions and open the source records.",
                    queue_view=False, detail=False, actions=[], metrics=[], main=[], side=[], queue=[],
                    tower=self.get_trade_control_tower())
        return data

    def _tower_dates(self, start, end):
        today = fields.Date.context_today(self)
        zone = pytz.timezone(self.env.user.tz or "UTC")
        def parse(value):
            if value in (None, False, ""):
                return None
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise UserError(_("Enter dates as YYYY-MM-DD."))
            try:
                result = date.fromisoformat(value)
            except ValueError:
                raise UserError(_("Enter valid calendar dates.")) from None
            if not date(1900, 1, 1) <= result <= today + timedelta(days=3660):
                raise UserError(_("Choose a date within the supported range."))
            return result
        since, through = parse(start), parse(end)
        if since and through and since > through:
            raise UserError(_("The end date must be on or after the start date."))
        def midnight(day):
            value = datetime.combine(day, time.min)
            return zone.localize(value).astimezone(pytz.utc).replace(tzinfo=None)
        return midnight(since) if since else None, midnight(through + timedelta(days=1)) if through else None

    def _tower_range(self, name, bounds):
        start, end = bounds
        return ([(name, ">=", start)] if start else []) + ([(name, "<", end)] if end else [])

    def _tower_warehouses(self, ident, ops):
        model = self.env["stock.warehouse"]
        records = model.search([("company_id", "=", self.env.company.id)]) if ops and model.has_access("read") else model
        if ident is None or ident is False:
            return records, model
        if not ops or type(ident) is not int or ident < 1 or ident not in records.ids:
            raise AccessError(_("Select an available warehouse in your active company."))
        return records, records.browse(ident)

    def _tower_stock_domain(self, warehouse):
        return [("company_id", "=", self.env.company.id), ("location_id.usage", "=", "internal"),
                ("location_id", "child_of", warehouse.view_location_id.id),
                "|", ("quantity", "!=", 0), ("reserved_quantity", "!=", 0)]

    def _tower_stock(self, warehouse, term):
        model = self.env["stock.quant"]
        if not model.has_access("read") or not self.env["product.product"].has_access("read"):
            return dict(status="unavailable", rows=[], truncated=False)
        if not warehouse:
            return dict(status="choose_warehouse", rows=[], truncated=False)
        domain = self._tower_stock_domain(warehouse)
        if term:
            domain += ["|", ("product_id.name", "ilike", term), ("product_id.default_code", "ilike", term)]
        groups = model._read_group(domain, ["product_id"], ["quantity:sum", "reserved_quantity:sum"],
                                   order="product_id", limit=ROW_LIMIT + 1)
        products = self.env["product.product"].search([("id", "in", [p.id for p, _, _ in groups]),
                           ("company_id", "in", [False, self.env.company.id])])
        return dict(status="ok", warehouse_id=warehouse.id, warehouse_name=warehouse.name, truncated=len(groups) > ROW_LIMIT, rows=[
            dict(id=p.id, ref=p.display_name, uom=p.uom_id.name, on_hand=on_hand, reserved=reserved,
                 free=on_hand-reserved, negative=p.uom_id.compare(on_hand-reserved, 0) < 0)
            for p, on_hand, reserved in groups[:ROW_LIMIT] if p in products])

    def _tower_transfers(self, warehouse, direction, bounds, now):
        model = self.env["stock.picking"]
        if not model.has_access("read"):
            return None, [], [], []
        domain = [("company_id", "=", self.env.company.id), ("state", "!=", "cancel"),
                  ("picking_type_code", "in", {"all": ["incoming", "outgoing"], "incoming": ["incoming"], "outgoing": ["outgoing"]}[direction])]
        if warehouse:
            domain += [("picking_type_id.warehouse_id", "=", warehouse.id)]
        domain += self._tower_range("scheduled_date", bounds)
        transfer_stats = dict(
            incoming=model.search_count(domain + [("picking_type_code", "=", "incoming"), ("state", "!=", "done")]),
            outgoing=model.search_count(domain + [("picking_type_code", "=", "outgoing"), ("state", "!=", "done")]),
            completed=model.search_count(domain + [("state", "=", "done")]),
            late=model.search_count(domain + [("state", "!=", "done"), ("scheduled_date", "<", now)]))
        state_labels = dict(model._fields["state"]._description_selection(self.env))
        active = model.search(domain + [("state", "!=", "done")], order="scheduled_date asc, id", limit=ROW_LIMIT)
        shelves = model.search(domain + self._scope("shipping")[1], order="scheduled_date asc, id", limit=SCAN_LIMIT+1) if direction != "incoming" else model
        outbound = model.search(self._scope("shipping")[1] + [("id", "in", active.ids)], limit=ROW_LIMIT)
        queues = []
        for p in active:
            kind = "Inbound receipt" if p.picking_type_code == "incoming" else "Outbound delivery"
            late = p.scheduled_date and p.scheduled_date < now
            queues.append(_row(p.name, kind, "Overdue transfer" if late else state_labels[p.state],
                               "shipment" if p in outbound else "native_transfer", p.id, p.scheduled_date, p.origin or "",
                               "critical" if late else "normal"))
        return transfer_stats, queues, shelves, outbound

    def _tower_documents(self, shipments, today):
        model = self.env["exim.trade.document"]
        if not model.has_access("read"):
            return None, []
        limited = len(shipments) > SCAN_LIMIT
        ships = shipments[:SCAN_LIMIT]
        docs = model.search([("company_id", "=", self.env.company.id), ("picking_id", "in", ships.ids)])
        done = missing = pending = late = not_started = 0
        alerts = []
        labels = dict(KINDS)
        by_ship = docs.grouped("picking_id")
        base = set(dict(CORE_KINDS))
        for ship in ships:
            rows = by_ship.get(ship, model)
            if not rows:
                not_started += 1
                alerts.append(_row(ship.name, "Documents", "Checklist not started", "td_shipment", ship.id, ship.scheduled_date, "Core shipment documents", "warning"))
            missing += len(base - set(rows.mapped("kind")))
            for doc in rows:
                reviewed = bool(doc.current_version_id.reviewed_at)
                status = ("Reviewed" if reviewed else "Pending review" if doc.current_version_id
                          else "Required file missing" if doc.required_item else "Optional file missing")
                done += reviewed
                pending += bool(doc.current_version_id and not reviewed)
                missing += bool(doc.required_item and not doc.current_version_id)
                overdue = not reviewed and doc.required_item and doc.due_date and doc.due_date < today
                if overdue:
                    late += 1
                if overdue or status in ("Required file missing", "Pending review"):
                    alerts.append(_row(ship.name, "Documents", "Overdue checklist item" if overdue else status,
                                       "td_document", doc.id, doc.due_date and datetime.combine(doc.due_date, time.min),
                                       labels[doc.kind], "critical" if overdue else "warning"))
        return dict(reviewed=done, missing=missing, pending=pending, overdue=late,
                    not_started=not_started, sample=len(ships), truncated=limited), alerts

    def _tower_freight(self, ops, finance, warehouse, direction, bounds, now):
        model = self.env["exim.advanced.freight"]
        if not model.has_access("read"):
            return None, [], []
        domain = [("company_id", "=", self.env.company.id)]
        if finance and not ops:
            domain += [("state", "=", "review")]
        if warehouse:
            domain += [("picking_id.picking_type_id.warehouse_id", "=", warehouse.id)]
        if direction != "all":
            domain += [("picking_id.picking_type_code", "=", direction)]
        if any(bounds):
            domain += self._tower_range("picking_id.scheduled_date", bounds)
        counts = Counter(dict(model._read_group(domain, ["state"], ["__count"])))
        cases = model.search(domain, order="state, write_date desc, id", limit=SCAN_LIMIT + 1)
        late = 0
        rows = []
        alerts = []
        for freight in cases[:SCAN_LIMIT]:
            delay = sum(bool(leg.planned_arrival and (leg.actual_arrival or now) > leg.planned_arrival)
                        for leg in freight.leg_ids)
            late += delay
            rows.append(_row(freight.name, dict(MODES)[freight.mode], dict(STATES)[freight.state],
                             "advanced_freight_case", freight.id, freight.write_date,
                             _("%s late leg(s)", delay) if delay else _("No recorded late legs"),
                             "warning" if delay else "normal"))
            if delay or freight.state == "review":
                alerts.append(_row(freight.name, "Freight", "Late routing leg" if delay else "Awaiting Finance review",
                                   "advanced_freight_case", freight.id, freight.write_date, rows[-1]["note"] if delay else "",
                                   "warning" if delay else "normal"))
        return dict(stages=_series(counts, STATES if ops else [("review", "Finance Review")]), late_legs=late,
                    sample=min(len(cases), SCAN_LIMIT), truncated=len(cases)>SCAN_LIMIT), rows[:ROW_LIMIT], alerts

    def _tower_orders(self, ops, finance, direction, bounds):
        cases = self.env["exim.import.case"]
        order_rows, counts = [], {}
        if direction != "outgoing" and cases.has_access("read"):
            domain = [("company_id", "=", self.env.company.id), ("purchase_id.state", "!=", "cancel")]
            domain += self._tower_range("purchase_id.date_order", bounds)
            records = cases.search(domain, order="id desc", limit=SCAN_LIMIT+1)
            counts["imports"] = dict(count=0, truncated=len(records)>SCAN_LIMIT)
            for case in records[:SCAN_LIMIT]:
                po, lines, picks, moves = case._related()
                status, owner, _bill = case._current_status(po, lines, picks, moves)
                if owner not in ({"Operations"} if ops and not finance else {"Finance"} if finance and not ops else {"Operations", "Finance"}):
                    continue
                counts["imports"]["count"] += 1
                order_rows.append(_row(po.name, "Supplier order", status, "import_case", case.id, po.date_order, owner, "warning"))
        if finance and direction != "incoming" and self.env["sale.order"].has_access("read"):
            model, domain = self._scope("review")
            domain += [("exim_finance_decision", "=", False), "|", ("exim_requested_reviewer_id", "=", False),
                       ("exim_requested_reviewer_id", "=", self.env.uid)] + self._tower_range("exim_review_requested_at", bounds)
            # Status also depends on reviewer eligibility; the assigned reviewer is evaluated above.
            valid = model.search(domain, order="exim_review_requested_at asc, id", limit=ROW_LIMIT)
            counts["quotes"] = model.search_count(domain)
            order_rows += [_row(order.name, "Buyer quotation", "Awaiting Finance review", "approval", order.id,
                                order.exim_review_requested_at, "Finance", "warning") for order in valid]
        return counts, order_rows

    @api.model
    def get_trade_control_tower(self, warehouse_id=None, direction="all", start=None, end=None, product_term=""):
        ops, finance = self._tower_roles()
        if not (ops or finance):
            raise AccessError(_("Control Tower is restricted to Operations and assigned Finance."))
        if not isinstance(direction, str) or direction not in ("all", "incoming", "outgoing"):
            raise UserError(_("Choose an available direction."))
        if not isinstance(product_term, str) or len(product_term) > 80:
            raise UserError(_("Enter a product name or SKU up to 80 characters."))
        bounds = self._tower_dates(start, end)
        warehouses, warehouse = self._tower_warehouses(warehouse_id, ops)
        now, today = fields.Datetime.now(), fields.Date.context_today(self)
        transfers, transfer_rows, docs, doc_alerts = None, [], None, []
        if ops:
            transfers, transfer_rows, ships, _outbound = self._tower_transfers(warehouse, direction, bounds, now)
            if transfers is not None and direction != "incoming":
                docs, doc_alerts = self._tower_documents(ships, today)
        freight, freight_rows, freight_alerts = self._tower_freight(ops, finance, warehouse, direction, bounds, now)
        # Order-level queues have no reliable warehouse unless they have a transfer; avoid false assignment.
        orders, order_rows = self._tower_orders(ops, finance, direction, bounds) if not warehouse else ({}, [])
        alerts = [x for x in transfer_rows if x["tone"] == "critical"] + doc_alerts + freight_alerts + order_rows
        alerts.sort(key=lambda x: ({"critical":0, "warning":1, "normal":2}[x["tone"]], x["when"] or "9999", x["ref"]))
        return dict(ops=ops, finance=finance, warehouses=[dict(id=w.id, name=w.name) for w in warehouses],
                    company=self.env.company.display_name, applied_warehouse=warehouse.name or "", updated=fields.Datetime.to_string(now),
                    transfers=transfers, transfer_rows=transfer_rows, documents=docs, freight=freight,
                    freight_rows=freight_rows, orders=orders, order_rows=order_rows[:ROW_LIMIT],
                    alerts=alerts[:ROW_LIMIT], more_alerts=len(alerts) > ROW_LIMIT,
                    stock=self._tower_stock((warehouse or warehouses if len(warehouses) == 1 else warehouse), product_term.strip()) if ops else None)

    @api.model
    def open_trade_control_source(self, target, ident, warehouse_id=None):
        ops, finance = self._tower_roles()
        if not (ops or finance) or type(ident) is not int or ident < 1 or not isinstance(target, str):
            raise AccessError(_("This source record is unavailable."))
        if target == "stock" and ops:
            _warehouses, warehouse = self._tower_warehouses(warehouse_id, ops)
            product = self.env["product.product"].search([("id", "=", ident),
                ("company_id", "in", [False, self.env.company.id])], limit=1)
            if not warehouse or not product:
                raise AccessError(_("This stock record is unavailable."))
            domain = self._tower_stock_domain(warehouse) + [("product_id", "=", product.id)]
            if not self.env["stock.quant"].search_count(domain, limit=1):
                raise AccessError(_("No matching stock remains in this warehouse."))
            view = self.env.ref("exim_trade_control_tower.tower_quant_list")
            return dict(type="ir.actions.act_window", name=_("Stock by location"), res_model="stock.quant",
                        views=[[view.id, "list"]], domain=domain, target="new")
        if target == "native_transfer" and ops:
            row = self.env["stock.picking"].search([("id", "=", ident), ("company_id", "=", self.env.company.id),
                       ("picking_type_code", "in", ["incoming", "outgoing"]), ("state", "!=", "cancel")], limit=1)
            if not row:
                raise AccessError(_("This native transfer is unavailable."))
            view = self.env.ref("exim_trade_control_tower.tower_receipt_form")
            return dict(type="ir.actions.act_window", name=_("Native transfer"), res_model="stock.picking",
                        views=[[view.id, "form"]], res_id=row.id, target="new", context={"form_view_initial_mode": "readonly"})
        raise AccessError(_("This source record is unavailable."))
