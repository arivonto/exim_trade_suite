import math
import re
from collections import defaultdict
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.orm.domains import Domain
from odoo.addons.exim_workspace_ui.models.workspace import block

REPORT, CASE = "margin_report", "margin_case"
LIMIT = 100


class EximWorkspaceMargin(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _margin_allowed(self, roles):
        return bool(roles["billing"] and self.env.company.sudo().exim_finance_user_id.id == self.env.uid)

    def _margin_filters(self, params):
        params = params if isinstance(params, dict) else {}
        out = {}
        for key in ("reference", "currency", "from", "to"):
            val = params.get(key, "")
            if not isinstance(val, str):
                raise UserError(_("Invalid report filter."))
            out[key] = val.strip()
        out["reference"] = out["reference"][:72]
        out["currency"] = out["currency"].upper()
        if out["currency"] and not re.fullmatch(r"[A-Z]{3}", out["currency"]):
            raise UserError(_("Enter a three-letter currency code, such as USD."))
        for key in ("from", "to"):
            val = out[key]
            if val:
                try:
                    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", val):
                        raise ValueError()
                    date = fields.Date.to_date(val)
                    if not 1900 <= date.year <= 9998:
                        raise ValueError()
                except (ValueError, OverflowError) as exc:
                    raise UserError(_("Select a valid order date.")) from exc
        if out["from"] and out["to"] and out["from"] > out["to"]:
            raise UserError(_("The start date must not follow the end date."))
        return out

    def _margin_orders(self, filters, ident=None):
        company = self.env.company
        model = self.env["sale.order"]
        domain = [("company_id", "=", company.id), ("state", "in", ("sale", "cancel")),
                  ("exim_finance_decision", "=", "approved")]
        if ident is not None:
            if type(ident) is not int or ident < 1:
                raise AccessError(_("This export order is not available."))
            result = model.search(domain + [("id", "=", ident)], limit=1)
            if not result:
                raise AccessError(_("This export order is not available."))
            return result
        if filters["from"]:
            domain += [("date_order", ">=", filters["from"] + " 00:00:00")]
        if filters["to"]:
            day_after = fields.Date.to_date(filters["to"]) + timedelta(days=1)
            domain += [("date_order", "<", str(day_after) + " 00:00:00")]
        if filters["currency"]:
            domain += [("currency_id.name", "=", filters["currency"])]
        if filters["reference"]:
            ref = filters["reference"].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            needle = "%" + ref + "%"
            # Supported shipment references select an accessible parent order, never a cross-company order.
            shipment_match = Domain("picking_ids", "any!", [
                ("company_id", "=", company.id), ("picking_type_code", "=", "outgoing"),
                ("name", "=ilike", needle)])
            domain = Domain(domain) & (Domain("name", "=ilike", needle) | shipment_match)
        return model.search(domain, order="date_order desc,id desc", limit=LIMIT+1)

    def _margin_case(self, visible_order):
        # Only called with an order checked through normal ACL, current company and assigned Finance.
        visible_order.ensure_one()
        o = visible_order.sudo()
        c = o.currency_id
        snap = o.exim_review_snapshot or {}
        selling, quoted_cost = snap.get("selling"), snap.get("seller_cost")
        valid = (snap.get("currency") == c.name and all(
            type(value) in (float, int) and math.isfinite(value) and value >= 0
            for value in (selling, quoted_cost)))
        quoted = c.round(selling - quoted_cost) if valid else None
        pickings = o.picking_ids.filtered(lambda p: p.company_id == o.company_id and p.picking_type_code == "outgoing")
        active = pickings.filtered(lambda p: p.state != "cancel")
        actual_ready = bool(active and all(p.state == "done" and p.exim_milestone == "delivered"
                                          and p.exim_actual_costs_confirmed for p in active))
        ready_pickings = active.filtered(lambda p: p.state == "done" and p.exim_milestone == "delivered"
                                                   and p.exim_actual_costs_confirmed)
        actual_cost = c.round(sum(ready_pickings.mapped("exim_actual_seller_cost"))) if actual_ready else None
        native_invoices = o.invoice_ids.filtered(lambda i: i.company_id == o.company_id and i.state != "cancel")
        posted = native_invoices.filtered(lambda i: i.state == "posted" and i.move_type == "out_invoice")
        refunds = (native_invoices | posted.reversal_move_ids).filtered(
            lambda i: i.company_id == o.company_id and i.state == "posted" and i.move_type == "out_refund")
        returned = bool(pickings.move_ids and self.env["stock.move"].sudo().search_count([
            ("company_id", "=", o.company_id.id), ("origin_returned_move_id", "in", pickings.move_ids.ids),
            ("state", "=", "done"), ("quantity", ">", 0)], limit=1))
        cancelled_cost = any(p.exim_actual_costs_confirmed or p.exim_actual_seller_cost
                             for p in pickings - active)
        mixed = any(i.currency_id != c for i in posted)
        lines = posted.invoice_line_ids.filtered(
            lambda ln: ln.display_type == "product" and bool(o & ln.sale_line_ids.order_id))
        ambiguous = (
            any(len(ln.sale_line_ids.order_id) != 1 for ln in lines)
            or any(ln.display_type == "product" and not ln.sale_line_ids
                   for ln in posted.invoice_line_ids))
        net = c.round(sum(lines.mapped("price_subtotal"))) if lines and not (mixed or ambiguous or refunds) else None
        status, reason = "Verified", "Delivered shipment costs and posted invoice lines match the report basis."
        if o.state == "cancel" or refunds or returned:
            status, reason = "Reversed / Review", "Cancelled order, posted credit note, or completed stock return. Excluded from verified totals."
        elif not valid or mixed or ambiguous or cancelled_cost:
            status, reason = "Review", "Invalid approval basis, mixed invoice currency, ambiguous invoice allocation, or costs on a cancelled delivery."
        elif not actual_ready:
            status, reason = "Pending", "All active outbound deliveries must be delivered and seller costs confirmed."
        elif (net is None or o.invoice_status != "invoiced"
              or any(i.state == "draft" and i.move_type == "out_invoice" for i in native_invoices)):
            status, reason = "Pending", "Full invoicing with posted, linked net sales is required."
        actual = c.round(net - actual_cost) if status == "Verified" else None
        variance = c.round(actual - quoted) if actual is not None else None
        return dict(id=o.id, reference=o.name, day=str(o.date_order.date()), currency=c.name, decimals=c.decimal_places,
                    quoted_sales=selling if valid else None, quoted_cost=quoted_cost if valid else None,
                    quoted=quoted, net=net, actual_cost=actual_cost, actual=actual, variance=variance,
                    status=status, reason=reason, shipment_refs=", ".join(pickings.mapped("name")),
                    shipments=[(p.name, p.exim_milestone.replace("_"," ").title() if p.state != "cancel" else "Cancelled",
                                p.exim_actual_seller_cost if p in ready_pickings else None) for p in pickings],
                    invoice_refs=", ".join(posted.mapped("name")), refund_refs=", ".join(refunds.mapped("name")))

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        roles = self._roles()
        allowed = self._margin_allowed(roles)
        if page not in (REPORT, CASE):
            result = super().get_screen(page, ident, term, payer)
            if allowed:
                result["nav"].append({"key": REPORT, "label": "Export Margin Report"})
            return result
        if not allowed:
            raise AccessError(_("Only the assigned Finance reviewer with Billing access can open the Export Margin Report."))
        filters = self._margin_filters(payer)
        result = super().get_screen("orders")
        result["nav"].append({"key": REPORT, "label": "Export Margin Report"})
        result.update(page=page, ident=ident, active=REPORT, queue=[], queue_view=False, detail=False,
                      actions=[], metrics=[], ref="", margin_filters=filters,
                      title="Export Margin Report", subtitle="Approved quotation versus verified contribution. Internal management reporting.")
        if page == CASE:
            row = self._margin_format(self._margin_case(self._margin_orders(filters, ident)))
            result.update(title="Export Margin Detail", subtitle=row["reason"], ref=row["reference"],
                          detail=True, main=[
                block("Contribution comparison", pill=row["status"], heads=["Basis", "Approved", "Verified / posted"],
                      rows=[["Net sales", row["quoted_sales"], row["net"]],
                            ["Seller costs", row["quoted_cost"], row["actual_cost"]],
                            ["Contribution", row["quoted"], row["actual"]],
                            ["Variance", "—", row["variance"] + (" · " + row["direction"] if row["direction"] else "")]]),
                block("Outbound shipments", heads=["Reference", "Milestone", "Confirmed seller costs"],
                      rows=row["shipments"], text="Shipment costs roll up once to the order. No invoice revenue is allocated to individual shipments.")],
                side=[block("Source references", pairs=[["Order date (UTC)", row["day"]],
                      ["Posted invoices", row["invoice_refs"] or "—"], ["Posted credit notes", row["refund_refs"] or "—"]],
                      text="Net sales uses untaxed posted invoice lines, not cash received. Buyer-paid costs are not included. This is not a statutory profit statement.")])
            return result
        orders = self._margin_orders(filters)
        over = len(orders) > LIMIT
        rows = [self._margin_case(order) for order in orders[:LIMIT]]
        groups = defaultdict(list)
        for row in rows:
            groups[row["currency"]].append(row)
        totals = []
        if not over:
            for code, values in sorted(groups.items()):
                good = [r for r in values if r["status"] == "Verified"]
                totals.append(dict(currency=code, count=len(good), orders=len(values),
                    **{key: self._margin_money(code, sum(r[key] for r in good) if good else None, values[0]["decimals"])
                       for key in ("quoted", "net", "actual_cost", "actual", "variance")}))
        result.update(margin_rows=[self._margin_format(row) for row in rows],
                      margin_totals=totals, margin_over=over,
                      margin_count=len(rows), margin_verified=sum(r["status"] == "Verified" for r in rows))
        return result

    def _margin_money(self, currency, value, decimals):
        return "—" if value is None else f"{currency} {value:,.{decimals}f}"

    def _margin_format(self, row):
        money = lambda val: self._margin_money(row["currency"], val, row["decimals"])
        direction = {None: "", True: "Favorable", False: "Unfavorable"}
        value = row["variance"]
        return dict(row, **{key: money(row[key]) for key in
                            ("quoted_sales", "quoted_cost", "quoted", "net", "actual_cost", "actual", "variance")},
                    direction=("On plan" if value == 0 else direction[None if value is None else value > 0]),
                    shipments=[[ref, state, money(cost)] for ref, state, cost in row["shipments"]])
