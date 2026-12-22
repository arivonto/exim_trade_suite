from odoo import models
from odoo.addons.exim_advanced_freight.models.advanced import MODES


class BuyerTrackingProjection(models.Model):
    _inherit = "exim.buyer.case.share"

    def _buyer_projection(self):
        self.ensure_one()
        data = super()._buyer_projection()
        # Reuse the explicit, exact existing buyer grant; this is not a public
        # shipping lookup. Never expose route identifiers, documents or costs.
        if self.revoked_at or not self._eligible() or self.order_id.state != "sale":
            return data
        picking_ids = self.order_id.picking_ids.filtered(
            lambda p: p.company_id == self.company_id
            and p.picking_type_code == "outgoing" and p.state == "done").ids
        if not picking_ids:
            return data
        records = self.env["exim.advanced.freight"].sudo().search([
            ("company_id", "=", self.company_id.id),
            ("picking_id", "in", picking_ids),
            ("state", "=", "closed"),
        ], limit=100, order="id")
        rows = []
        for rec in records:
            # Explicitly match native transfer to this exact order again.
            if rec.picking_id.sale_id != self.order_id:
                continue
            departed = [leg.actual_departure for leg in rec.leg_ids if leg.actual_departure]
            arrived = [leg.actual_arrival for leg in rec.leg_ids if leg.actual_arrival]
            if not departed or not arrived:
                continue
            rows.append({"mode": dict(MODES).get(rec.mode, "Freight"),
                         "status": "Completed freight record",
                         "departed": min(departed).strftime("%Y-%m-%d %H:%M UTC"),
                         "arrived": max(arrived).strftime("%Y-%m-%d %H:%M UTC")})
        if rows:
            data["advanced_tracking"] = rows
        return data
