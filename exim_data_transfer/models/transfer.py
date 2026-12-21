import csv
from datetime import date
import hashlib
from io import StringIO
import re

from odoo import _, api, fields, models, tools
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.binary import BinaryValue
from odoo.addons.exim_quote_review.models.quote_review import can_run_exim_sales
from odoo.addons.exim_workspace_ui.models.workspace import ORDER_SCOPE, block, btn

PAGE = "data_transfer"
BUYER = "buyer"
RFQ = "rfq"
MAX_BYTES = 256 * 1024
MAX_ROWS = 200
MAX_EXPORT = 2000
HEADERS = {
    BUYER: ("reference", "title", "buyer_reference", "commodity", "business_email", "business_whatsapp"),
    RFQ: ("reference", "supplier_reference", "product_code", "quantity", "unit_price", "currency", "expected_arrival"),
}
MODES = [(BUYER, "Buyer inquiries"), (RFQ, "Supplier RFQs")]
ACTIONS = {
    "buyer_template": ("buyer", "Download buyer-inquiry template"),
    "rfq_template": ("rfq", "Download import-RFQ template"),
    "export_orders": ("sale", "Export trade orders CSV"),
    "import_orders": ("purchase", "Export import cases CSV"),
}


def quote_cell(value):
    if not isinstance(value, str):
        return value
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def make_csv(headers, rows):
    result = StringIO(newline="")
    w = csv.writer(result)
    w.writerow(headers)
    w.writerows([quote_cell(element) for element in row] for row in rows)
    return result.getvalue().encode("utf-8-sig")


class TransferReceipt(models.Model):
    _name = "exim.data.transfer.receipt"
    _description = "Exim CSV import reference audit"

    company_id = fields.Many2one("res.company", required=True, index=True, ondelete="cascade")
    actor_id = fields.Many2one("res.users", required=True, ondelete="restrict")
    dataset = fields.Selection(MODES, required=True)
    reference = fields.Char(required=True)
    lead_id = fields.Many2one("crm.lead", ondelete="set null")
    purchase_id = fields.Many2one("purchase.order", ondelete="set null")
    _one_reference = models.Constraint("unique(company_id,dataset,reference)",
                                        "This import reference was already used in the active company.")


class WorkspaceTransfer(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _transfer_rights(self):
        u = self.env.user
        internal = u.has_group("base.group_user")
        return {
            "buyer": internal and can_run_exim_sales(u),
            "rfq": internal and u.has_group("purchase.group_purchase_user"),
            "sale": internal and (can_run_exim_sales(u) or u.has_group("exim_quote_review.group_exim_finance")),
            "purchase": internal and u.has_group("purchase.group_purchase_user"),
        }

    def _transfer_require(self, key, importing=False):
        if not self._transfer_rights().get(key):
            raise AccessError(_("Your active role does not allow this data transfer."))
        if importing and self.env["ir.config_parameter"].sudo().get_bool("exim_data_transfer.import_disabled"):
            raise AccessError(_("CSV imports are disabled on this database."))

    def _transfer_csv(self, key):
        if key not in ACTIONS:
            raise AccessError(_("This download is not available."))
        self._transfer_require(ACTIONS[key][0])
        if key.endswith("_template"):
            return make_csv(HEADERS[ACTIONS[key][0]], [])
        company = self.env.company.id
        if key == "export_orders":
            records = self.env["sale.order"].search([("company_id", "=", company)] + ORDER_SCOPE,
                                                      order="id", limit=MAX_EXPORT+1)
            headers = ("order", "buyer", "state", "order_date", "currency", "untaxed_total")
            extract = lambda o: (o.name, o.partner_id.name, o.state,
                                 fields.Datetime.to_string(o.date_order), o.currency_id.name, o.amount_untaxed)
        else:
            cases = self.env["exim.import.case"].search([("company_id", "=", company)],
                                                         order="id", limit=MAX_EXPORT+1)
            case_orders = cases.mapped("purchase_id").ids
            records = self.env["purchase.order"].search([("id", "in", case_orders), ("company_id", "=", company)],
                                                          order="id", limit=MAX_EXPORT+1)
            if len(cases) > MAX_EXPORT:
                raise ValidationError(_("This selection exceeds 2,000 cases. Use the authorized Odoo list export for narrower selections."))
            headers = ("purchase_order","supplier","state","order_date","currency","untaxed_total")
            extract = lambda o: (o.name, o.partner_id.name, o.state,
                                 fields.Datetime.to_string(o.date_order), o.currency_id.name, o.amount_untaxed)
        if len(records) > MAX_EXPORT:
            raise ValidationError(_("This export exceeds 2,000 records. Use the authorized Odoo list export for narrower selections."))
        return make_csv(headers, (extract(record) for record in records))

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        rights = self._transfer_rights()
        if page != PAGE:
            result = super().get_screen(page, ident, term, payer)
            if any(rights.values()):
                result["nav"].append({"key": PAGE, "label": "Data Transfer"})
            return result
        if not any(rights.values()):
            raise AccessError(_("You do not have access to Data Transfer."))
        base = super().get_screen("desk")
        base["nav"].append({"key": PAGE, "label": "Data Transfer"})
        actions = []
        for key, (role, label) in ACTIONS.items():
            if rights[role]:
                actions.append(btn(label, key, True))
        if not self.env["ir.config_parameter"].sudo().get_bool("exim_data_transfer.import_disabled"):
            for mode, label in MODES:
                if rights[mode]:
                    actions.append(btn("Import " + label, "upload_" + mode))
        base.update(page=PAGE,active=PAGE,ident=None,queue=[],queue_view=False,detail=True,metrics=[],ref="",
                    title="Data Transfer",subtitle="Import trade drafts and download active-company CSV summaries.",
                    actions=actions,main=[block("Draft imports",
                        text="Use the matching UTF-8 CSV template. Validate it, review the row count, then explicitly create drafts. Buyer inquiries are unqualified; import RFQs are not confirmed or sent.")],
                    side=[block("Controls",text="200 rows per upload. References prevent accidental repeat imports. CSV exports respect your role and the active company. No payments, approvals or external filings can be imported here.")])
        return base

    @api.model
    def run_step(self, page, ident, key, data=None):
        if page != PAGE:
            return super().run_step(page, ident, key, data)
        if not isinstance(key, str):
            raise AccessError(_("This data transfer action is not available."))
        if key in ACTIONS:
            self._transfer_require(ACTIONS[key][0])
            return {"type":"ir.actions.act_url","url":"/exim/data-transfer/"+key,"target":"download"}
        if key in ("upload_buyer", "upload_rfq"):
            mode = key.removeprefix("upload_")
            self._transfer_require(mode, importing=True)
            wizard = self.env["exim.data.transfer.wizard"].create({"dataset":mode})
            return self._overlay(wizard._open())
        raise AccessError(_("This data transfer action is not available."))


class TransferWizard(models.TransientModel):
    _name = "exim.data.transfer.wizard"
    _description = "Validate and import Exim CSV records"

    company_id = fields.Many2one("res.company", required=True, readonly=True, default=lambda s:s.env.company)
    dataset = fields.Selection(MODES, required=True, readonly=True)
    payload = fields.Binary(string="CSV file", attachment=False)
    filename = fields.Char()
    seal = fields.Char(readonly=True, copy=False)
    validated_rows = fields.Integer(readonly=True, copy=False)

    @api.model
    def _check_file_size(self, value):
        if not value:
            return
        if type(value) is dict:
            value = value.get("content")
        if isinstance(value, BinaryValue):
            ok = value.size <= MAX_BYTES
        else:
            ok = isinstance(value, (str, bytes)) and len(value) <= 4 * ((MAX_BYTES+2)//3)
        if not ok:
            raise ValidationError(_("Choose a CSV file no larger than 256 KB."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if {"seal", "validated_rows"} & vals.keys() or any(
                    key in self.env.context for key in ("default_seal","default_validated_rows")):
                raise AccessError(_("Validate the file to set the preview."))
            self._check_file_size(vals.get("payload",self.env.context.get("default_payload")))
        return super().create(vals_list)

    def write(self, vals):
        if {"seal", "validated_rows", "company_id", "dataset"} & vals.keys():
            raise AccessError(_("Preview and import scope cannot be edited directly."))
        if "payload" in vals or "filename" in vals:
            self._check_file_size(vals.get("payload"))
            vals = dict(vals, seal=False, validated_rows=0)
        return super().write(vals)

    def _open(self):
        self.ensure_one()
        return {"type":"ir.actions.act_window","name":"CSV Data Import","res_model":self._name,
                "res_id":self.id,"target":"new","views":[[self.env.ref("exim_data_transfer.transfer_wizard_form").id,"form"]]}

    def _unique_visible(self, model, name, value, row):
        if not value:
            raise ValidationError(_("Row %s: enter an existing reference.",row))
        records = self.env[model].search([(name, "=", value), ("company_id", "in", [False,self.env.company.id])],
                                         limit=2)
        if len(records)!=1:
            raise ValidationError(_("Row %s: select an exact, unique existing reference in this company.",row))
        return records

    def _parse(self):
        self.ensure_one()
        self.check_access("read")
        self.env["exim.workspace.ui"]._transfer_require(self.dataset, importing=True)
        if self.company_id != self.env.company:
            raise AccessError(_("Return to the company that opened this import."))
        if not self.payload or not (self.filename or "").lower().endswith(".csv"):
            raise ValidationError(_("Upload a UTF-8 .csv file using the supplied template."))
        if self.payload.size > MAX_BYTES:
            raise ValidationError(_("The file exceeds 256 KB."))
        raw = self.payload.content
        company = self.env.company.id
        allowed = HEADERS[self.dataset]
        out = []
        keys = set()
        try:
            reader = csv.reader(StringIO(raw.decode("utf-8-sig"),newline=""),strict=True)
            if tuple(next(reader, [])) != allowed:
                raise ValidationError(_("The CSV header does not match the template."))
            for index,values in enumerate(reader,2):
                if len(out) >= MAX_ROWS or len(values) != len(allowed):
                    raise ValidationError(_("Row %s: wrong column count or over the 200-row limit.",index))
                if any(len(v)>255 or any(ord(c)<32 or ord(c)==127 for c in v) for v in values):
                    raise ValidationError(_("Row %s contains control characters or a value over 255 characters.",index))
                data = dict(zip(allowed, (v.strip() for v in values)))
                ref = data["reference"].upper()
                if not re.fullmatch(r"[A-Z0-9][A-Z0-9_.-]{0,47}",ref) or ref in keys:
                    raise ValidationError(_("Row %s: missing, invalid or repeated batch reference.",index))
                keys.add(ref)
                if self.dataset == BUYER:
                    vals = self._buyer_values(data,ref,index)
                else:
                    vals = self._rfq_values(data,index)
                out.append((ref,vals))
        except (UnicodeError,csv.Error) as exc:
            raise ValidationError(_("The file must be well-formed UTF-8 CSV.")) from exc
        if not out:
            raise ValidationError(_("The file has no data rows."))
        audit = self.env["exim.data.transfer.receipt"].sudo()
        if audit.search_count([("company_id","=",company),("dataset","=",self.dataset),("reference","in",list(keys))],limit=1):
            raise ValidationError(_("At least one reference has already been imported in this company."))
        if self.dataset == BUYER and any(self.env["crm.lead"].sudo().with_context(active_test=False).search_count([
                ("company_id","=",company),("exim_is_buyer_inquiry","=",True),("exim_inquiry_reference","=ilike",key.replace("_","\\_"))
                ],limit=1) for key in keys):
            raise ValidationError(_("An existing buyer inquiry already uses a supplied reference in this company."))
        return out, hashlib.sha256(raw).hexdigest()

    def _buyer_values(self,data,ref,row):
        p = self._unique_visible("res.partner","ref",data["buyer_reference"],row)
        email = tools.email_normalize(data["business_email"]) if data["business_email"] else False
        phone = data["business_whatsapp"]
        if ((data["business_email"] and not email) or (phone and not re.fullmatch(r"\+[1-9][0-9]{7,14}",phone))
                or not (email or phone) or not data["title"] or not data["commodity"]):
            raise ValidationError(_("Row %s: enter a title, commodity and valid business email or international WhatsApp.",row))
        return dict(name=data["title"],type="opportunity",company_id=self.env.company.id,user_id=self.env.uid,
                    partner_id=p.id,exim_is_buyer_inquiry=True,exim_inquiry_reference=ref,
                    exim_commodity_interest=data["commodity"],email_from=email or False,
                    exim_whatsapp=phone or False,exim_contact_verified=False)

    def _rfq_values(self,data,row):
        p = self._unique_visible("res.partner","ref",data["supplier_reference"],row)
        product = self._unique_visible("product.product","default_code",data["product_code"],row)
        cur = self.env["res.currency"].search([("name","=",data["currency"].upper()),("active","=",True)],limit=1)
        try:
            qty,price = [float(data[k]) for k in ("quantity","unit_price")
                        if re.fullmatch(r"[0-9]{1,10}(\.[0-9]{1,6})?",data[k])]
            when = date.fromisoformat(data["expected_arrival"]) if data["expected_arrival"] else fields.Date.context_today(self)
        except ValueError as exc:
            raise ValidationError(_("Row %s: quantity and price must be decimals, and arrival must use YYYY-MM-DD.",row)) from exc
        if (not p.supplier_rank or not product.is_storable or not product.purchase_ok or not cur
                or not 0 < qty <= 1000000 or not 0 < price <= 1000000000 or not 1900 <= when.year <= 9998):
            raise ValidationError(_("Row %s: require a supplier, purchasable stock product, active currency and valid positive amounts.",row))
        return dict(mode="rfq",supplier_id=p.id,product_id=product.id,quantity=qty,price=price,
                    rfq_currency_id=cur.id,expected_on=when)

    def action_validate(self):
        rows, seal = self._parse()
        super(TransferWizard,self).write({"seal":seal,"validated_rows":len(rows)})
        return self._open()

    def action_import(self):
        self.ensure_one()
        self.check_access("write")
        self.lock_for_update()
        self.invalidate_recordset()
        rows, seal = self._parse()
        if not self.seal or seal != self.seal:
            raise ValidationError(_("Validate this exact file before importing."))
        audit = self.env["exim.data.transfer.receipt"].sudo()
        context = {"allowed_company_ids":[self.env.company.id], "lang":self.env.lang,
                   "tracking_disable":True,"mail_create_nosubscribe":True}
        with self.env.cr.savepoint():
            for ref, vals in rows:
                common = dict(company_id=self.env.company.id, actor_id=self.env.uid,dataset=self.dataset,reference=ref)
                if self.dataset == BUYER:
                    lead = self.env["crm.lead"].with_context(context).create(vals)
                    common["lead_id"] = lead.id
                else:
                    w = self.env["exim.import.wizard"].with_context(context).create(vals)
                    po = w._create_draft_rfq()
                    w._register_purchase(po)
                    w.unlink()
                    common["purchase_id"] = po.id
                audit.create(common)
            self.write({"payload":False,"filename":False})
        return {"type":"ir.actions.client","tag":"display_notification",
                "params":{"type":"success","message":_("%s drafts created. Nothing was approved or sent.",len(rows)),
                          "next":{"type":"ir.actions.act_window_close"}}}
