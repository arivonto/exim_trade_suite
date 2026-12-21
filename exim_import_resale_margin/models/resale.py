from collections import defaultdict

from odoo import _, api, models
from odoo.exceptions import AccessError
from odoo.addons.exim_workspace_ui.models.workspace import block, btn

REPORT = "import_resale_margin"
DETAIL = "import_resale_case"


class ImportResaleWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _import_resale_allowed(self):
        return self._roles()["billing"] and self.env.company.sudo().exim_finance_user_id.id == self.env.uid

    def _resale_posted_credit(self, moves, kind, company):
        return bool((moves | moves.reversal_move_ids).filtered(
            lambda x: x.company_id == company and x.state == "posted" and x.move_type == kind))

    def _resale_money(self, c, n):
        return "—" if n is None else f"{c.name} {n:,.{c.decimal_places}f}"

    def _resale_lot(self, case, receipt, lot, received):
        """Compute management contribution only from exact, company-scoped Odoo records."""
        po = case.purchase_id
        company = po.company_id
        currency = company.currency_id
        item = receipt.product_id
        unit = item.uom_id
        line = receipt.purchase_line_id
        mline = self.env["stock.move.line"].sudo()
        trace = mline.search([("company_id", "=", company.id), ("lot_id", "=", lot.id),
                              ("product_id", "=", item.id), ("state", "=", "done"), ("quantity", ">", 0)])
        q = self.env["stock.quant"].sudo().search([("company_id", "=", company.id),
                ("lot_id", "=", lot.id), ("product_id", "=", item.id), ("location_id.usage", "=", "internal"),
                ("owner_id", "=", False)])
        on_hand = sum(q.mapped("quantity"))
        out = trace.filtered(lambda ml: ml.location_id.usage == "internal" and ml.location_dest_id.usage == "customer")
        delivered = sum(out.mapped("quantity_product_uom"))
        bucket = dict(receipt=receipt.picking_id.name, lot=lot.name, item=item.display_name, received=received,
                      delivered=delivered, on_hand=on_hand, uom=unit.name, currency=currency.name,
                      status="Pending", reason="", base=None, landed=None, unit_cost=None, sold_cost=None,
                      sales=None, margin=None, invoices="", vendor="", allocations="")
        def finish(state, reason):
            return dict(bucket, status=state, reason=reason)

        # Lot numbers can be reused. Exactly one external-origin inventory receipt is required in this version.
        origins = trace.filtered(lambda ml: ml.location_dest_id.usage == "internal"
                                  and ml.location_id.usage in ("supplier", "production", "inventory"))
        all_line_receipts = line.move_ids.filtered(lambda m: m.state == "done" and m.company_id == company
                                and m.location_id.usage == "supplier" and m.location_dest_id.usage == "internal")
        customer_or_vendor_return = any(ml.move_id.origin_returned_move_id or
                (ml.location_id.usage == "customer" and ml.location_dest_id.usage == "internal") or
                (ml.location_id.usage == "internal" and ml.location_dest_id.usage == "supplier") for ml in trace)
        if customer_or_vendor_return:
            return finish("Review Returns", "A physical return exists for this lot. Reconcile it before using margin.")
        if (origins.move_id != receipt or all_line_receipts != receipt or
            receipt.move_line_ids.filtered(lambda ml: ml.quantity > 0).lot_id != lot or
            any(not ml.lot_id or ml.owner_id for ml in receipt.move_line_ids if ml.quantity > 0) or
            any(ml.owner_id or not ml.move_id.sale_line_id for ml in out) or
            unit.compare(delivered, received) > 0 or unit.compare(on_hand + delivered, received) > 0):
            return finish("Review Traceability", "Merged lots, split receipts, consigned stock, or unlinked deliveries cannot be attributed reliably.")

        vendor_lines = line.invoice_lines.filtered(lambda l: l.company_id == company and l.display_type == "product"
                                                   and l.move_id.state != "cancel")
        if self._resale_posted_credit(vendor_lines.move_id, "in_refund", company):
            return finish("Review Credit Notes", "The source vendor bill has a posted credit note.")
        goods = vendor_lines.filtered(lambda l: l.move_id.state == "posted" and l.move_id.move_type == "in_invoice"
                                      and not l.is_landed_costs_line and l.product_id == item)
        billed_qty = sum(l.product_uom_id._compute_quantity(l.quantity, unit, round=False) for l in goods)
        if not goods or unit.compare(billed_qty, received) or any(l.move_id.state == "draft" for l in vendor_lines):
            return finish("Pending Vendor Bill", "Match posted goods bill quantities to the received lot.")
        base = currency.round(sum(goods.mapped("balance")))
        if base < 0 or any(l.quantity <= 0 or l.balance < 0 for l in goods):
            return finish("Review Vendor Bill", "Negative or ambiguous goods bill amounts require review.")
        bucket.update(base=base, vendor=", ".join(goods.move_id.mapped("name")))

        adjustments = self.env["stock.valuation.adjustment.lines"].sudo().search([
            ("move_id", "=", receipt.id), ("cost_id.company_id", "=", company.id), ("cost_id.state", "=", "done")])
        expenses = adjustments.cost_id
        if not expenses:
            return finish("Pending Landed Cost", "Validate the native landed-cost allocation, even if costs are confirmed at zero.")
        if any(currency.compare_amounts(a.additional_landed_cost, 0) < 0 or unit.compare(a.quantity, received)
               for a in adjustments):
            return finish("Review Landed Cost", "Negative or quantity-mismatched receipt allocations require review.")
        for expense in expenses:
            bill = expense.vendor_bill_id
            posted_cost = bill.invoice_line_ids.filtered(lambda l: l.is_landed_costs_line and l.display_type == "product")
            if (not bill or bill.company_id != company or bill.state != "posted" or bill.move_type != "in_invoice" or
                not posted_cost or (posted_cost & goods) or self._resale_posted_credit(bill, "in_refund", company) or
                len(bill.landed_costs_ids.filtered(lambda lc: lc.state == "done")) != 1 or
                (expense.account_move_id and expense.account_move_id.state != "posted") or
                currency.compare_amounts(sum(posted_cost.mapped("balance")), expense.amount_total)):
                return finish("Review Landed Cost", "Reconcile each validated allocation to one posted cost bill and exclude duplicate or reversed charges.")
        landed = currency.round(sum(adjustments.mapped("additional_landed_cost")))
        unit_cost = (base + landed) / received
        bucket.update(landed=landed, unit_cost=unit_cost, allocations=", ".join(expenses.mapped("name")))
        if unit.is_zero(delivered):
            return finish("No Sales Yet", "No completed customer delivery was traced to this lot.")

        qty_by_sale = defaultdict(float)
        for ml in out:
            qty_by_sale[ml.move_id.sale_line_id.id] += ml.quantity_product_uom
        total_sales = 0.0
        sales_refs = self.env["account.move"].sudo().browse()
        for sol in self.env["sale.order.line"].sudo().browse(qty_by_sale):
            if sol.order_id.company_id != company or sol.product_id != item or sol.order_id.state != "sale":
                return finish("Review Sales Link", "The delivery is not linked to an active matching sales line.")
            goods_lines = sol.invoice_lines.filtered(lambda l: l.company_id == company
                              and l.display_type == "product" and l.move_id.state != "cancel")
            if self._resale_posted_credit(goods_lines.move_id, "out_refund", company):
                return finish("Review Credit Notes", "A linked resale invoice has a posted credit note.")
            posted = goods_lines.filtered(lambda l: l.move_id.state == "posted" and l.move_id.move_type == "out_invoice")
            if (any(len(l.sale_line_ids) != 1 or l.product_id != item or l.quantity <= 0 or l.balance > 0
                    for l in posted) or any(l.display_type == "product" and not l.sale_line_ids
                                           for l in posted.move_id.invoice_line_ids)):
                return finish("Review Invoice Mapping", "Invoice line allocation to delivered units is ambiguous.")
            own_moves = sol.move_ids.filtered(lambda m: m.state == "done" and m.company_id == company
                           and m.location_id.usage == "internal" and m.location_dest_id.usage == "customer")
            total_delivered = sum(own_moves.move_line_ids.mapped("quantity_product_uom"))
            all_billed = sum(l.product_uom_id._compute_quantity(l.quantity, unit, round=False) for l in posted)
            if (not posted or unit.is_zero(total_delivered) or unit.compare(total_delivered, all_billed) or
                unit.compare(qty_by_sale[sol.id], total_delivered) > 0 or
                any(l.move_id.state == "draft" for l in goods_lines)):
                return finish("Pending Customer Invoice", "Posted customer invoice quantities must match the completed deliveries for each sales line.")
            total_sales += -sum(posted.mapped("balance")) * qty_by_sale[sol.id] / total_delivered
            sales_refs |= posted.move_id
        sales = currency.round(total_sales)
        sold_cost = currency.round(unit_cost * delivered)
        bucket.update(sales=sales, sold_cost=sold_cost, margin=currency.round(sales - sold_cost),
                      invoices=", ".join(sales_refs.mapped("name")))
        return finish("Verified", "Recognizes only the traced delivered and invoiced units; unsold cost remains outside contribution.")

    def _resale_case_rows(self, case):
        elevated = case.sudo()
        po = elevated.purchase_id
        incoming = po.picking_ids.filtered(lambda p: p.company_id == po.company_id and p.state == "done"
                                                 and p.picking_type_code == "incoming")
        rows, untraced = [], []
        native = incoming.move_ids.filtered(lambda m: m.company_id == po.company_id and m.state == "done"
                    and m.purchase_line_id.order_id == po and m.location_id.usage == "supplier"
                    and m.location_dest_id.usage == "internal")
        for m in native:
            buckets = m.move_line_ids.filtered(lambda l: l.company_id == po.company_id and l.quantity > 0).grouped("lot_id")
            for lot, lot_lines in buckets.items():
                if not lot:
                    untraced.append(f"{m.picking_id.name}: {m.product_id.display_name}")
                    continue
                received = sum(lot_lines.mapped("quantity_product_uom"))
                if received > 0:
                    rows.append(self._resale_lot(elevated, m, lot, received))
        return rows, untraced

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        allowed = self._import_resale_allowed()
        if page not in (REPORT, DETAIL):
            result = super().get_screen(page, ident, term, payer)
            if allowed:
                result["nav"].append({"key": REPORT, "label": "Import Resale Margin"})
                if page == "import_case":
                    result["actions"].append(btn("Import Resale Margin", "screen:import_resale_case", True))
            return result
        if not allowed:
            raise AccessError(_("Only the assigned Exim Finance reviewer with Billing access may open this report."))
        company = self.env.company
        currency = company.currency_id
        cases = self.env["exim.import.case"]
        scope = [("company_id", "=", company.id)]
        base = super().get_screen("desk")
        base["nav"].append({"key": REPORT, "label": "Import Resale Margin"})
        base.update(page=page, ident=ident, active=REPORT, actions=[], metrics=[], queue=[], queue_view=False,
                    title="Import Resale Margin",
                    subtitle="Posted sales less the landed cost of the imported units delivered and invoiced.")
        if page == REPORT:
            if isinstance(term, str) and term.strip():
                scope += [("purchase_id.name", "ilike", term.strip()[:72])]
            found = cases.search(scope, limit=61)
            base.update(queue_view=True, queue_party_label="Import PO / Supplier",
                        queue=[dict(id=case.id,target=DETAIL,ref=case.purchase_id.sudo().name,
                                    partner=case.purchase_id.sudo().partner_id.name,status="Review resale",
                                    owner="Finance",next="Open lot breakdown",date=str(case.create_date.date()))
                               for case in found[:60]])
            if len(found) > 60:
                base["subtitle"] += " More than 60 cases match; search for the purchase order."
            return base
        if type(ident) is not int or ident < 1:
            raise AccessError(_("This import case is unavailable."))
        case = cases.search(scope + [("id", "=", ident)], limit=1)
        if not case:
            raise AccessError(_("This import case is unavailable in your active company."))
        rows, untraced = self._resale_case_rows(case)
        money = lambda value: self._resale_money(currency, value)
        verified = [r for r in rows if r["status"] == "Verified"]
        base.update(detail=True, ref=case.purchase_id.sudo().name, actions=[
            btn("All Import Cases", "screen:import_resale_margin", True),
            btn("Open Import Desk Case", "screen:import_case", True)],
            metrics=[["Verified Lots", str(len(verified)), f"of {len(rows)} traced lots"],
                     ["Posted Net Sales", money(sum(r["sales"] for r in verified) if verified else None), "Verified lots only"],
                     ["Cost of Units Sold", money(sum(r["sold_cost"] for r in verified) if verified else None), "Verified lots only"],
                     ["Resale Contribution", money(sum(r["margin"] for r in verified) if verified else None), f"{currency.name} · Management reporting"]],
            main=[block("Lot Allocation", heads=["Lot / Product", "Received", "Delivered", "On Hand", "Status"],
                        rows=[[f'{r["lot"]} · {r["item"]}',f'{r["received"]:g} {r["uom"]}',
                               f'{r["delivered"]:g} {r["uom"]}',f'{r["on_hand"]:g} {r["uom"]}',r["status"]] for r in rows],
                        text=("No lot-tracked receipt is available for this case." if not rows else
                              "On hand is current internal stock, not a historical balance."),
                        warning=("Receipts missing lot trace: " + ", ".join(untraced)) if untraced else ""),
                  block("Cost and sales evidence", heads=["Lot", "Goods Bill", "Landed Cost", "Unit Cost", "Contribution"],
                        rows=[[r["lot"],money(r["base"]),money(r["landed"]),money(r["unit_cost"]),money(r["margin"])] for r in rows])]
                  + [block(r["lot"], pill=r["status"],
                           pairs=[["Receipt",r["receipt"]],["Goods bills",r["vendor"] or "—"],
                                  ["Validated landed allocations",r["allocations"] or "—"],["Sales invoices",r["invoices"] or "—"],
                                  ["Posted net sales",money(r["sales"])],["Cost of units sold",money(r["sold_cost"])]],
                           text=r["reason"]) for r in rows],
            side=[block("Indonesia-focused basis",text="Company currency; posted book amounts, not today's exchange rate. Use validated allocations for qualifying duty, freight, insurance or clearance. Import Desk estimates are not booked costs.",
                        warning="Internal contribution only. No automatic customs, VAT, income tax, or statutory filing calculation.")])
        return base
