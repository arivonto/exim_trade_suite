import re
from urllib.parse import urlencode

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

AIRIV_WHATSAPP = "+6287807081972"

MAIL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+\-]{0,63}@[A-Za-z0-9][A-Za-z0-9.\-]{0,100}\.[A-Za-z]{2,24}\Z")
PHONE = re.compile(r"\+[1-9][0-9]{6,14}\Z")


class Company(models.Model):
    _inherit = "res.company"

    exim_developer_email = fields.Char(string="EXIM support email", groups="base.group_system",
        help="Optional. Shown to internal EXIM users; buyers see it only when public buyer support is enabled.")
    exim_developer_whatsapp = fields.Char(string="EXIM support WhatsApp", groups="base.group_system", default=AIRIV_WHATSAPP,
        help="Optional. Add a public business number in international format, e.g. +62 followed by digits.")

    exim_buyer_support_public = fields.Boolean(string="Show support to Buyer Portal users", groups="base.group_system",
        default=False, help="Enable only when both configured support contacts are intended to be public to external buyers.")

    def _exim_buyer_support_links(self):
        self.ensure_one()
        company = self.sudo()
        if not company.exim_buyer_support_public:
            return {"email": "", "whatsapp": "", "qr": ""}
        return company._exim_support_links()

    @api.constrains("exim_developer_email", "exim_developer_whatsapp")
    def _check_exim_support_contacts(self):
        for company in self.sudo():
            email = (company.exim_developer_email or "").strip()
            phone = (company.exim_developer_whatsapp or "").strip()
            if email and not MAIL.fullmatch(email):
                raise ValidationError(_("Enter a valid support email address."))
            if phone and not PHONE.fullmatch(phone):
                raise ValidationError(_("Use international WhatsApp format, starting with + and digits only."))

    def _exim_support_links(self):
        self.ensure_one()
        c = self.sudo()
        email = (c.exim_developer_email or "").strip()
        phone = (c.exim_developer_whatsapp or "").strip()
        whatsapp = "https://wa.me/" + phone[1:] if PHONE.fullmatch(phone) else ""
        qr = "/report/barcode/?" + urlencode({"barcode_type": "QR", "value": whatsapp,
             "width": 176, "height": 176, "quiet": 1, "barLevel": "M"}) if whatsapp else ""
        return {"email": email if MAIL.fullmatch(email) else "", "whatsapp": whatsapp, "qr": qr}
