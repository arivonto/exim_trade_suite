from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestIDRExchange(TransactionCase):
    def test_configured_date_future_and_no_fallback(self):
        usd = self.env.ref("base.USD")
        idr = self.env.ref("base.IDR")
        self.env.company.currency_id = idr
        usd.active = True
        fx = self.env["exim.workspace.ui"]
        rates=self.env["res.currency.rate"]
        rates.create({"currency_id":usd.id,"company_id":self.env.company.id,"name":"2020-01-03","rate":1/16250})
        clean,res=fx._idr_exchange_values({"currency":"USD","amount":"100","on":"2020-01-03"})
        self.assertIn("1,625,000",res["converted"])
        self.assertEqual(res["date"],"2020-01-03")
        _,past=fx._idr_exchange_values({"currency":"USD","amount":"100","on":"2019-12-31"})
        self.assertTrue(past["missing"])
        with self.assertRaises(UserError):
            fx._idr_exchange_values({"currency":"USD","amount":"100","on":"2099-06-10"})

    def test_kmk_is_explicit_non_posting_and_indonesian(self):
        c=self.env.ref("base.USD")
        c.active=True
        fx=self.env["exim.workspace.ui"]
        data={"currency":"USD","amount":"250","on":"2026-12-18","mode":"kmk","kmk_rate":"16000",
              "valid_from":"2026-12-16","valid_to":"2026-12-22","kmk":"SIMULASI QA",
              "tax_type":"ppn"}
        before=self.env["res.currency.rate"].search_count([])
        _,result=fx._idr_exchange_values(data)
        self.assertEqual(dict(result["tax"]["rows"])["Jenis dokumen"],"Pajak Pertambahan Nilai (PPN)")
        self.assertIn("Rp 4.000.000",dict(result["tax"]["rows"])["Hasil konversi rupiah"])
        self.assertEqual(self.env["res.currency.rate"].search_count([]),before)
        with self.assertRaises(UserError):
            fx._idr_exchange_values(dict(data,on="2026-12-23"))
        with self.assertRaises(UserError):
            fx._idr_exchange_values(dict(data,kmk=""))
