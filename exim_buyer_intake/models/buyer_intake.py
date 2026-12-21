import re

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, UserError, ValidationError

from odoo.addons.exim_quote_review.models.quote_review import can_run_exim_sales
CONTROLLED = {"exim_qualified_by_id", "exim_qualified_at", "exim_qualified_email", "exim_qualified_whatsapp"}
QUALIFICATION_INPUTS = {
    "company_id", "partner_id", "partner_name", "exim_is_buyer_inquiry", "email_from",
    "exim_whatsapp", "exim_contact_verified", "exim_inquiry_reference",
    "exim_commodity_interest",
}


class CrmLead(models.Model):
    _inherit = "crm.lead"

    exim_is_buyer_inquiry = fields.Boolean(string="Export buyer inquiry", copy=False)
    exim_inquiry_reference = fields.Char(string="Inquiry document reference", copy=False)
    exim_commodity_interest = fields.Char(string="Commodity interest", copy=False)
    exim_whatsapp = fields.Char(string="Business WhatsApp", copy=False)
    exim_contact_verified = fields.Boolean(string="Business contact and relevance checked", copy=False)
    exim_qualified_by_id = fields.Many2one("res.users", string="Qualified by", readonly=True, copy=False)
    exim_qualified_at = fields.Datetime(string="Qualified on", readonly=True, copy=False)
    exim_qualified_email = fields.Char(readonly=True, copy=False)
    exim_qualified_whatsapp = fields.Char(readonly=True, copy=False)

    _unique_exim_email = models.Constraint(
        "UNIQUE(company_id, exim_qualified_email)",
        "An export buyer with this business email is already qualified in this company.",
    )
    _unique_exim_whatsapp = models.Constraint(
        "UNIQUE(company_id, exim_qualified_whatsapp)",
        "An export buyer with this business WhatsApp is already qualified in this company.",
    )

    @api.model_create_multi
    def create(self, values):
        if not self.env.su and (any(CONTROLLED.intersection(vals) for vals in values)
                or any("default_" + name in self.env.context for name in CONTROLLED)):
            raise AccessError(_("Qualification fields can only be set by the workflow."))
        flag = self.default_get(["exim_is_buyer_inquiry"]).get("exim_is_buyer_inquiry")
        if not self.env.su and not can_run_exim_sales(self.env.user) and any(
                vals.get("exim_is_buyer_inquiry", flag) for vals in values):
            raise AccessError(_("Only Exim Sales may create an export buyer inquiry."))
        return super().create(values)

    def write(self, values):
        if not self.env.su and CONTROLLED.intersection(values):
            raise AccessError(_("Qualification fields can only be set by the workflow."))
        if not self.env.su and not can_run_exim_sales(self.env.user) and (
                values.get("exim_is_buyer_inquiry") or any(self.sudo().mapped("exim_is_buyer_inquiry"))):
            raise AccessError(_("Only Exim Sales may edit an export buyer inquiry."))
        if QUALIFICATION_INPUTS.intersection(values) and any(self.sudo().mapped("exim_qualified_at")):
            if any(any(lead[name] != values[name] and (
                    not hasattr(lead[name], "ids") or (lead[name].id or False) != values[name])
                    for name in QUALIFICATION_INPUTS.intersection(values)) for lead in self.sudo()
                    if lead.exim_qualified_at):
                raise UserError(_("Qualification details are locked. Use the inquiry chatter for correspondence."))
        return super().write(values)

    def unlink(self):
        if not self.env.su and not can_run_exim_sales(self.env.user) and any(
                self.sudo().mapped("exim_is_buyer_inquiry")):
            raise AccessError(_("Only Exim Sales may remove an export buyer inquiry."))
        return super().unlink()

    def _check_exim_qualified(self):
        for lead in self.sudo():
            if lead.exim_is_buyer_inquiry and not lead.exim_qualified_at:
                raise UserError(_("Qualify this buyer inquiry before creating an export quotation."))

    def action_exim_qualify_inquiry(self):
        self.ensure_one()
        self.check_access("write")
        if not can_run_exim_sales(self.env.user) or self.company_id not in self.env.companies:
            raise AccessError(_("Only Sales in the inquiry's company can qualify it."))
        if self.exim_qualified_at:
            return True
        if not self.exim_is_buyer_inquiry or not self.partner_id or not (
            self.exim_commodity_interest or ""
        ).strip() or not (self.exim_inquiry_reference or "").strip() or not self.exim_contact_verified:
            raise UserError(_("Select the buyer company, enter the commodity and document reference, and check the business contact."))
        email = tools.email_normalize((self.email_from or "").strip()) or False
        if self.email_from and not email:
            raise ValidationError(_("Enter a valid business email address."))
        whatsapp = re.sub(r"[\s().-]", "", self.exim_whatsapp or "")
        if whatsapp and not re.fullmatch(r"\+[1-9][0-9]{7,14}", whatsapp):
            raise ValidationError(_("Enter a business WhatsApp number with a country code, starting with +."))
        if not email and not whatsapp:
            raise UserError(_("Provide a business email or business WhatsApp number."))
        # Check company-wide duplicates without exposing another salesperson's inquiry.
        company_scope = [("company_id", "=", self.company_id.id), ("id", "!=", self.id)]
        leads = self.sudo().with_context(active_test=False)
        duplicate = ((email and leads.search_count(company_scope + [("exim_qualified_email", "=", email)], limit=1))
                     or (whatsapp and leads.search_count(company_scope + [("exim_qualified_whatsapp", "=", whatsapp)], limit=1)))
        if duplicate:
            raise ValidationError(_("This business contact already has a qualified inquiry in your company. Ask a Sales manager to find and reuse it."))
        # Unique keys also prevent duplicates in concurrent transactions.
        self.sudo().write({
            "exim_qualified_at": fields.Datetime.now(), "exim_qualified_by_id": self.env.uid,
            "exim_qualified_email": email, "exim_qualified_whatsapp": whatsapp or False,
        })
        return True

    def action_new_quotation(self):
        if not self.env.su and not can_run_exim_sales(self.env.user) and any(
                self.sudo().mapped("exim_is_buyer_inquiry")):
            raise AccessError(_("Only Exim Sales may create a quotation from an export inquiry."))
        self._check_exim_qualified()
        return super().action_new_quotation()


class SaleOrder(models.Model):
    _inherit = "sale.order"

    exim_inquiry_reference = fields.Char(related="opportunity_id.exim_inquiry_reference", string="Inquiry document reference")

    def _exim_requires_finance(self):
        self.ensure_one()
        return bool(self.opportunity_id.exim_is_buyer_inquiry or super()._exim_requires_finance())

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not can_run_exim_sales(self.env.user):
            defaults = self.default_get(["opportunity_id", "exim_trade_term", "exim_route"])
            for vals in vals_list:
                prospect = self.env["crm.lead"].sudo().browse(vals.get("opportunity_id", defaults.get("opportunity_id")) or [])
                if (prospect.exim_is_buyer_inquiry or vals.get("exim_trade_term", defaults.get("exim_trade_term"))
                        or vals.get("exim_route", defaults.get("exim_route"))):
                    raise AccessError(_("Only Exim Sales may create an export quotation."))
        return super().create(vals_list)

    def write(self, vals):
        commercial = {"opportunity_id", "partner_id", "company_id", "pricelist_id", "currency_id",
                      "order_line", "validity_date", "payment_term_id", "partner_shipping_id",
                      "partner_invoice_id", "warehouse_id", "user_id"}
        if not self.env.su and not can_run_exim_sales(self.env.user) and (
                commercial.intersection(vals) or any(k.startswith("exim_") for k in vals)):
            prospect = self.env["crm.lead"].sudo().browse(vals.get("opportunity_id") or [])
            if (vals.get("exim_trade_term") or vals.get("exim_route") or prospect.exim_is_buyer_inquiry
                    or any(order._exim_requires_finance() for order in self.sudo())):
                raise AccessError(_("Only Exim Sales may edit export quotation terms."))
        if "opportunity_id" in vals:
            for order in self.sudo():
                if order.opportunity_id.exim_is_buyer_inquiry and vals["opportunity_id"] != order.opportunity_id.id:
                    raise UserError(_("The linked export inquiry cannot be removed or replaced. Create a new quotation for another inquiry."))
        return super().write(vals)

    @api.constrains("opportunity_id", "partner_id", "company_id")
    def _check_exim_linked_inquiry(self):
        for order in self.sudo():
            lead = order.opportunity_id
            if not lead.exim_is_buyer_inquiry:
                continue
            lead._check_exim_qualified()
            if order.company_id != lead.company_id or order.partner_id != lead.partner_id:
                raise ValidationError(_("An export quotation must match the inquiry's buyer and company."))


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _check_exim_line_sales(self, orders):
        if not self.env.su and not can_run_exim_sales(self.env.user) and any(
                order._exim_requires_finance() for order in orders.sudo()):
            raise AccessError(_("Only Exim Sales may edit commercial lines on an export quotation."))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not can_run_exim_sales(self.env.user):
            default_order = self.default_get(["order_id"]).get("order_id")
            for vals in vals_list:
                order = self.env["sale.order"].sudo().browse(vals.get("order_id", default_order) or []).exists()
                self._check_exim_line_sales(order)
        return super().create(vals_list)

    def write(self, vals):
        commercial = {"order_id", "name", "product_id", "product_uom_id", "product_uom_qty",
                      "price_unit", "discount", "tax_ids", "is_downpayment", "display_type"}
        if commercial.intersection(vals):
            new_order = self.env["sale.order"].sudo().browse(vals.get("order_id") or []).exists()
            self._check_exim_line_sales(self.sudo().order_id | new_order)
        return super().write(vals)

    def unlink(self):
        self._check_exim_line_sales(self.sudo().order_id)
        return super().unlink()
