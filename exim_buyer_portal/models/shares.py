from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.addons.exim_trade_documents.models.trade_documents import KINDS


def buyer_only(user):
    return (
        user.active and user.all_group_ids == user.env.ref("exim_buyer_portal.group_buyer_portal")
    )


class BuyerCaseShare(models.Model):
    _name = "exim.buyer.case.share"
    _description = "Explicit buyer access to one export order"
    _rec_name = "order_id"
    _order = "id desc"

    order_id = fields.Many2one("sale.order", required=True, ondelete="restrict", index=True)
    buyer_id = fields.Many2one("res.users", string="Buyer Login", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="order_id.company_id", store=True, index=True)
    revoked_at = fields.Datetime(readonly=True, copy=False)
    revoked_by = fields.Many2one("res.users", readonly=True, copy=False)
    release_ids = fields.One2many("exim.buyer.document.release", "share_id", readonly=True)

    def init(self):
        self.env.cr.execute("""CREATE UNIQUE INDEX IF NOT EXISTS exim_buyer_case_share_active_unique
            ON exim_buyer_case_share (order_id, buyer_id) WHERE revoked_at IS NULL""")

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create([{k: v for k, v in vals.items()
                                   if k in ("order_id", "buyer_id")} for vals in vals_list])
        for share in records:
            if not share._eligible():
                raise ValidationError(_("Select an eligible portal-only buyer of the order's company and customer account."))
            if share.revoked_at or share.revoked_by:
                raise ValidationError(_("New shares cannot start revoked."))
        return records

    def write(self, vals):
        raise AccessError(_("Case shares are fixed. Revoke and create a new share to change access."))

    def action_revoke(self):
        self.ensure_one()
        self.check_access("write")
        self.lock_for_update()
        self.invalidate_recordset(["revoked_at"])
        if not self.revoked_at:
            super(BuyerCaseShare, self).write({
                "revoked_at": fields.Datetime.now(), "revoked_by": self.env.uid})
            self.flush_recordset(["revoked_at", "revoked_by"])
        return True

    def _eligible(self):
        self.ensure_one()
        share = self.sudo()
        buyer = share.buyer_id
        return bool(share.order_id and buyer_only(buyer)
                    and share.company_id in buyer.company_ids
                    and share.order_id.partner_id.commercial_partner_id == buyer.partner_id.commercial_partner_id)

    @api.model
    def _visible_to(self, user, ident=None):
        if self.env.uid != user.id or not buyer_only(user.sudo()):
            return self.sudo().browse()
        domain = [("buyer_id", "=", user.id), ("revoked_at", "=", False)]
        if ident is not None:
            domain += [("id", "=", ident)]
        return self.sudo().search(domain, limit=100 if ident is None else 1).filtered(lambda s: s._eligible())

    def _buyer_projection(self):
        self.ensure_one()
        order = self.order_id
        pickings = order.picking_ids.filtered(lambda p: p.picking_type_code == "outgoing"
                                              and p.state != "cancel")
        if order.state == "cancel":
            status = "Cancelled"
        elif pickings and all(p.state == "done" and p.exim_milestone == "delivered" for p in pickings):
            status = "Delivered"
        elif any(p.exim_milestone in ("in_transit", "delivered") for p in pickings):
            status = "Shipping in progress"
        elif any(p.exim_milestone == "booked" for p in pickings):
            status = "Shipment booked"
        elif order.state == "sale":
            status = "Order confirmed"
        else:
            status = "Order in preparation"
        return {"id": self.id, "reference": order.name, "status": status,
                "files": [{"id": row.id, "kind": dict(KINDS)[row.version_id.document_id.kind],
                           "filename": row.version_id.filename}
                          for row in self.release_ids.filtered(lambda row: row._downloadable())]}


class BuyerDocumentRelease(models.Model):
    _name = "exim.buyer.document.release"
    _description = "Explicit publication of a reviewed document revision to one buyer"
    _rec_name = "version_id"
    _order = "id desc"

    share_id = fields.Many2one("exim.buyer.case.share", string="Case Share", required=True,
                               ondelete="restrict", index=True)
    company_id = fields.Many2one(related="share_id.company_id", store=True, index=True)
    version_id = fields.Many2one("exim.trade.document.version", string="Reviewed PDF Revision",
                                 required=True, ondelete="restrict", index=True)
    revoked_at = fields.Datetime(readonly=True, copy=False)
    revoked_by = fields.Many2one("res.users", readonly=True, copy=False)

    def init(self):
        self.env.cr.execute("""CREATE UNIQUE INDEX IF NOT EXISTS exim_buyer_document_release_active_unique
            ON exim_buyer_document_release (share_id, version_id) WHERE revoked_at IS NULL""")

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create([{k: v for k, v in vals.items() if k in ("share_id", "version_id")}
                                   for vals in vals_list])
        for release in records:
            release.share_id.check_access("write")
            if not release._downloadable() or not release.share_id._eligible() or release.revoked_by:
                raise ValidationError(_("Release only the current reviewed PDF from an outbound shipment on this case."))
        return records

    def write(self, vals):
        raise AccessError(_("Document releases are fixed. Revoke and create a new release to share another revision."))

    def action_revoke(self):
        self.ensure_one()
        self.check_access("write")
        self.lock_for_update()
        self.invalidate_recordset(["revoked_at"])
        if not self.revoked_at:
            super(BuyerDocumentRelease, self).write({
                "revoked_at": fields.Datetime.now(), "revoked_by": self.env.uid})
            self.flush_recordset(["revoked_at", "revoked_by"])
        return True

    def _downloadable(self):
        self.ensure_one()
        v = self.sudo().version_id
        share = self.sudo().share_id
        d = v.document_id
        p = d.picking_id
        return bool(not self.revoked_at and not share.revoked_at and v.reviewed_at
                    and d.current_version_id == v and p.company_id == share.company_id
                    and p.picking_type_code == "outgoing" and p.state != "cancel"
                    and p in share.order_id.picking_ids)


class TradeDocumentVersion(models.Model):
    _inherit = "exim.trade.document.version"

    @api.depends("document_id.kind", "document_id.picking_id.name", "number", "filename")
    def _compute_display_name(self):
        for version in self:
            doc = version.document_id
            version.display_name = "%s · %s · v%s · %s" % (
                doc.picking_id.name, dict(KINDS).get(doc.kind, ""), version.number, version.filename)


class ResGroups(models.Model):
    _inherit = "res.groups"

    @api.model
    def _get_light_group_xmlids(self):
        """Do not inherit Odoo's regular-user marker for this external role."""
        return [*super()._get_light_group_xmlids(), "exim_buyer_portal.group_buyer_portal"]
