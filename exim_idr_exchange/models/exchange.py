from datetime import date
import math
import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_workspace_ui.models.workspace import block

PAGE = "idr_exchange"
TAX = {"pph": "Pajak Penghasilan (PPh)", "ppn": "Pajak Pertambahan Nilai (PPN)",
       "import": "Pajak dalam Rangka Impor / Kepabeanan", "other": "Pajak Lainnya"}


class WorkspaceIDRExchange(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _rate_on(self, cur, day):
        company = self.env.company.root_id
        Rate = self.env["res.currency.rate"].sudo()
        domains = [("currency_id", "=", cur.id), ("name", "<=", day)]
        if cur == company.currency_id:
            base_rate = (Rate.search(domains + [("company_id", "=", company.id)], limit=1, order="name desc")
                         or Rate.search(domains + [("company_id", "=", False)], limit=1, order="name desc"))
            return (base_rate.rate or 1, base_rate.name or day)
        row = (Rate.search(domains + [("company_id", "=", company.id)], limit=1, order="name desc")
               or Rate.search(domains + [("company_id", "=", False)], limit=1, order="name desc"))
        return (row.rate, row.name) if row else (None, None)

    def _idr_exchange_values(self, data):
        def clean(key, default="", limit=60):
            value = data.get(key, default)
            if not isinstance(value, str) or len(value) > limit:
                raise UserError(_("Invalid exchange input."))
            return value.strip()
        def parse_day(value):
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    raise ValueError()
                return date.fromisoformat(value)
            except ValueError as exc:
                raise UserError(_("Select a valid date.")) from exc
        def number(value, cap):
            if not re.fullmatch(r"[0-9]{1,13}(\.[0-9]{1,10})?", value) or not 0 < float(value) <= cap:
                raise UserError(_("Use a positive amount or rate with a decimal point and no grouping separators."))
            return float(value)

        today = fields.Date.context_today(self.with_context(tz="Asia/Jakarta"))
        inputs = {"currency": clean("currency","USD",3).upper(), "amount": clean("amount","",26),
                  "on": clean("on",str(today),10), "mode":clean("mode","stored",6),
                  "kmk":clean("kmk","",90), "kmk_rate":clean("kmk_rate","",26),
                  "valid_from":clean("valid_from","",10), "valid_to":clean("valid_to","",10),
                  "tax_type":clean("tax_type","other",10)}
        if not inputs["amount"]:
            return inputs, {}
        if not re.fullmatch(r"[A-Z]{3}",inputs["currency"]):
            raise UserError(_("Enter a three-letter source currency."))
        Cur = self.env["res.currency"].sudo()
        source = Cur.search([("name","=",inputs["currency"])],limit=1)
        target = Cur.with_context(active_test=False).search([("name","=","IDR")],limit=1)
        if not source or not target:
            raise UserError(_("Activate the source currency in Odoo first."))
        on = parse_day(inputs["on"])
        value = number(inputs["amount"],1e12)
        mode = inputs["mode"]
        if mode == "stored":
            if on > today:
                raise UserError(_("A future date has no recorded rate."))
            if source == target:
                rate, stamp, note = 1.0, on, "Same currency. No exchange rate applied."
            else:
                first, fd = self._rate_on(source,on)
                last, ld = self._rate_on(target,on)
                if not first or not last or not fd or not ld:
                    return inputs, dict(missing=True, note="No configured Odoo rate is available for this currency and date. No 1:1 fallback was used.")
                rate, stamp = last / first, min(fd,ld)
                note = "Calculated on demand from recorded Odoo rates. This is not a live market feed or a tax rate."
                if (on-stamp).days > 7:
                    note += " Rate is more than 7 days older than the requested date."
        elif mode == "kmk":
            if source == target:
                raise UserError(_("An IDR transaction needs no foreign-exchange worksheet."))
            start, end = parse_day(inputs["valid_from"]), parse_day(inputs["valid_to"])
            if not start <= on <= end or not inputs["kmk"] or inputs["tax_type"] not in TAX:
                raise UserError(_("Enter the KMK reference and a validity period that covers the transaction date."))
            rate, stamp = number(inputs["kmk_rate"],1e8), start
            note = "User-entered KMK reference; verify the currency, rate unit and effective period against the official source. Does not determine taxable base or tax due."
        else:
            raise UserError(_("Select a supported rate source."))
        if not math.isfinite(rate * value) or not 0 < rate * value < 1e16:
            raise UserError(_("The converted amount is outside the supported range."))
        converted = target.round(value * rate)
        result = dict(rate=f"{rate:,.8f}".rstrip("0").rstrip("."),
                      date=str(stamp), on=str(on), note=note, value=f"{source.name} {value:,.2f}",
                      converted=f"IDR {converted:,.{target.decimal_places}f}", tax={})
        if mode == "kmk":
            local = lambda val: val.translate(str.maketrans(",.",".,"))
            result["tax"] = {
                "title":"Lembar Kerja Konversi Kurs Pajak · EXIM TRADE SUITE",
                "notice":"Dokumen pendukung internal. Bukan formulir resmi, bukti pengajuan, penetapan dasar pengenaan pajak, atau perhitungan pajak terutang.",
                "rows":[["Perusahaan",self.env.company.name],["Jenis dokumen",TAX[inputs["tax_type"]]],
                        ["Tanggal transaksi",str(on)],["Mata uang asal",source.name],
                        ["Nilai valuta asal",local(f"{value:,.2f}")],["Nomor / referensi KMK",inputs["kmk"]],
                        ["Masa berlaku",f"{start} s.d. {end}"],
                        ["Kurs input (IDR per 1 unit valuta)",local(result["rate"])],
                        ["Hasil konversi rupiah","Rp " + local(f"{converted:,.{target.decimal_places}f}")],
                        ["Verifikasi","Nilai kurs dimasukkan pengguna. Periksa sumber resmi, satuan kurs dan masa berlaku sebelum digunakan."]],
            }
        return inputs, result

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        roles = self._roles()
        allowed = roles["billing"] and self.env.company.sudo().exim_finance_user_id.id == self.env.uid
        if page != PAGE:
            result=super().get_screen(page,ident,term,payer)
            if allowed:
                result["nav"].append({"key":PAGE,"label":"IDR Exchange"})
            return result
        if not allowed:
            raise AccessError(_("Only assigned Exim Finance with Billing access may use IDR Exchange."))
        base=super().get_screen("desk")
        base["nav"].append({"key":PAGE,"label":"IDR Exchange"})
        inputs,result=self._idr_exchange_values(payer if isinstance(payer,dict) else {})
        base.update(page=page,ident=None,active=PAGE,queue=[],queue_view=False,detail=bool(result) and not result.get("missing"),
                    actions=[],metrics=[],title="IDR Exchange",
                    subtitle="On-demand supplier estimates and a separate Indonesian tax exchange worksheet.",
                    idr_inputs=inputs,idr_result=result,main=[],side=[])
        if result and not result.get("missing"):
            base["main"]=[block("IDR conversion",pairs=[["Source amount",result["value"]],
                ["IDR per source unit",result["rate"]],["Rate as of",result["date"]],["Converted amount",result["converted"]]],
                text=result["note"])]
        return base
