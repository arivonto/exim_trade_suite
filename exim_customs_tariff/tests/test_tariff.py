from datetime import timedelta
from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged


@tagged("post_install","-at_install")
class TestCustomsTariff(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.day = fields.Date.today()
        cls.usd = cls.env.ref("base.USD")
        cls.usd.active = True
        cls.vn = cls.env.ref("base.vn")
        cls.cn = cls.env.ref("base.cn")
        def staff(login, groups):
            return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name":login,"login":login,"company_id":cls.company.id,"company_ids":[Command.set(cls.company.ids)],
                "group_ids":[Command.set([cls.env.ref(g).id for g in ["base.group_user",*groups]])],
            })
        fin_roles=["exim_quote_review.group_exim_finance","account.group_account_invoice"]
        cls.fin=staff("g13-fin",fin_roles)
        cls.unassigned=staff("g13-unassigned-fin",fin_roles)
        cls.buy=staff("g13-buy",["purchase.group_purchase_user"])
        cls.other_buy=staff("g13-other-buy",["purchase.group_purchase_user"])
        cls.company.exim_finance_user_id=cls.fin
        cls.good=cls.env["product.product"].sudo().create({
            "name":"G13 Fictional Commodity","type":"consu","is_storable":True,"purchase_ok":True,
            "purchase_method":"receive","categ_id":cls.product_category.id,"supplier_taxes_id":[Command.clear()]})
        wiz=cls.env["exim.import.wizard"].with_user(cls.buy).create({
            "mode":"rfq","supplier_id":cls.partner_a.id,"product_id":cls.good.id,"quantity":10,"price":900,
            "rfq_currency_id":cls.usd.id,"expected_on":cls.day})
        wiz.action_apply()
        cls.case=cls.env["exim.import.case"].sudo().search([("purchase_id.partner_id","=",cls.partner_a.id)],limit=1)
        cls.po=cls.case.purchase_id
        cls.po.user_id=cls.buy
        cls.ref=dict(name="Illustrative QA reference", valid_from=cls.day-timedelta(days=7),
                     valid_to=cls.day+timedelta(days=1), source_url="https://qa.invalid/illustrative",
                     source_reference="FICTIONAL TRAINING ONLY",verified_note="Fictional reviewed assumptions",is_fixture=True)

    def _rule(self, **vals):
        return self.env["exim.customs.tariff.rule"].with_user(self.fin).create({
            **self.ref,"hs_code":"01010101","btki_version":"FICTIONAL test version","commodity_description":"Fixture","duty_rate":5,
            "vat_rate":12,"vat_factor_mode":"eleven_twelfths","vat_recoverable":100,"withholding_rate":2,
            "withholding_recoverable":100,**vals})
    def _rate(self, **vals):
        return self.env["exim.customs.fx"].with_user(self.fin).create({
            **self.ref,"currency_id":self.usd.id,"idr_per_unit":16000,**vals})
    def _estimate(self, rule, rate, **vals):
        return self.env["exim.customs.tariff.estimate"].with_user(self.fin).create({
            "name":"G13 QA estimate","purchase_id":self.po.id,"purchase_line_id":self.po.order_line.id,
            "origin_id":self.vn.id,"assessed_on":self.day,"currency_id":self.usd.id,"quantity":10,
            "goods":9000,"freight":900,"insurance":100,"tariff_id":rule.id,"fx_id":rate.id,**vals})
    def _approved_data(self):
        rule=self._rule()
        rule.action_approve()
        rate=self._rate()
        rate.action_approve()
        return rule,rate

    def test_cif_duty_pdri_and_recovery(self):
        row=self._estimate(*self._approved_data())
        row.action_approve()
        self.assertEqual(row.cif_idr,160000000)
        self.assertEqual(row.duty_idr,8000000)
        self.assertEqual(row.ppn_idr,18480000)
        self.assertEqual(row.snapshot["bases"]["vat"],154000000)
        self.assertEqual(row.snapshot["basis_factors"]["vat"],{"mode":"eleven_twelfths","numerator":11,"denominator":12})
        self.assertEqual(row.pph22_idr,3360000)
        self.assertEqual(row.cash_idr,189840000)
        self.assertEqual(row.landed_idr,168000000)
        self.assertEqual(row.unit_idr,16800000)
        self.assertTrue(row.fictional)
        with self.assertRaises(UserError):
            row.goods=50
        self.assertIsNone(row._actual_native())

    def test_reference_overlap_and_immutability(self):
        rule,rate=self._approved_data()
        with self.assertRaises(ValidationError),self.env.cr.savepoint():
            self._rule().action_approve()
        with self.assertRaises(ValidationError),self.env.cr.savepoint():
            self._rate().action_approve()
        self._rate(valid_from=self.day+timedelta(days=2),valid_to=False).action_approve()
        with self.assertRaises(UserError):
            rate.idr_per_unit=1
        with self.assertRaises(ValidationError),self.env.cr.savepoint():
            self._rule(hs_code="123456789")

    def test_missing_approval_origin_and_fiscal_period(self):
        pref=self._rule(regime="preferential",origin_id=self.vn.id,agreement="Training scheme",eligibility_note="Training declaration")
        pref.action_approve()
        rate=self._rate()
        draft=self._estimate(pref,rate)
        with self.assertRaises(ValidationError):
            draft.action_approve()
        rate.action_approve()
        with self.assertRaises(ValidationError):
            draft.action_approve()
        draft.write({"origin_reference":"Fictional evidence 1","origin_evidence_note":"Reviewed simulated eligibility","origin_id":self.cn.id})
        with self.assertRaises(ValidationError):
            draft.action_approve()
        draft.origin_id=self.vn
        draft.assessed_on=self.day+timedelta(days=2)
        with self.assertRaises(ValidationError):
            draft.action_approve()
        draft.assessed_on=self.day
        draft.action_approve()

    def test_role_and_workspace_boundary(self):
        rule,rate=self._approved_data()
        row=self._estimate(rule,rate)
        workspace=self.env["exim.workspace.ui"]
        with self.assertRaises(AccessError):
            row.with_user(self.buy).read(["goods"])
        row.action_approve()
        self.assertEqual(row.with_user(self.buy).read(["landed_idr"])[0]["landed_idr"],168000000)
        with self.assertRaises(AccessError):
            row.with_user(self.buy).read(["snapshot"])
        with self.assertRaises(AccessError):
            row.with_user(self.other_buy).read(["landed_idr"])
        with self.assertRaises(AccessError):
            rate.with_user(self.unassigned).read(["idr_per_unit"])
        with self.assertRaises(AccessError):
            row.with_user(self.buy).write({"additional_duty":1})
        self.assertEqual(workspace.with_user(self.buy).get_screen("tariff_case",row.id)["title"],"Customs Estimate")
        self.assertEqual(workspace.with_user(self.fin).run_step("import_case",self.case.id,"ct_new_import")["context"]["default_purchase_id"],self.po.id)

    def test_state_bypass_and_undocumented_adjustments(self):
        rule,rate=self._approved_data()
        with self.assertRaises(AccessError):
            self._estimate(rule,rate,state="approved")
        with self.assertRaises(ValidationError),self.env.cr.savepoint():
            self._estimate(rule,rate,customs_adjustment=-10)
        with self.assertRaises(ValidationError),self.env.cr.savepoint():
            self._estimate(rule,rate,excise=40)
        row=self._estimate(rule,rate,customs_adjustment=-10,adjustment_reference="QA valuation note",
                           excise=40,additional_reference="QA duty note")
        row.action_approve()
        self.assertAlmostEqual(row.cif_idr,159840000)

    def test_indonesian_print_approved_and_scope(self):
        row=self._estimate(*self._approved_data())
        with self.assertRaises(UserError):
            row.action_print_worksheet()
        row.action_approve()
        action=row.action_print_worksheet()
        self.assertEqual(action["type"],"ir.actions.report")
        self.assertEqual(action["report_name"],"exim_customs_tariff.estimate_report")
        report=self.env["report.exim_customs_tariff.estimate_report"].with_user(self.fin)
        values=report._get_report_values(row.ids)
        self.assertEqual(values["docs"].ids,row.ids)
        for user in (self.buy,self.other_buy,self.unassigned):
            with self.assertRaises(AccessError):
                report.with_user(user)._get_report_values(row.ids)
        html,kind=self.env["ir.actions.report"].with_user(self.fin)._render_qweb_html(
            "exim_customs_tariff.action_estimate_worksheet",row.ids)
        self.assertEqual(kind,"html")
        self.assertIn(b"Simulasi Bea Masuk dan PDRI",html)
        self.assertIn(b"DATA FIKTIF",html)
        self.assertIn(b"bukan PIB",html)
        for rendered in (b"01010101",b"FICTIONAL TRAINING ONLY",b"16,000.0000",
                         b"154,000,000.00",b"18,480,000.00",b"189,840,000.00"):
            self.assertIn(rendered,html)

    def test_validated_native_landed_cost_for_single_idr_po_line(self):
        idr=self.env.ref("base.IDR")
        idr.active=True
        company=self._create_company(name="G13 Native IDR Allocation QA",currency_id=idr.id)
        self.fin.sudo().write({"company_ids":[Command.link(company.id)]})
        self.buy.sudo().write({"company_ids":[Command.link(company.id)]})
        company.exim_finance_user_id=self.fin
        env=self.env(context={**self.env.context,"allowed_company_ids":[company.id]})
        category=env["product.category"].sudo().create({
            "name":"G13 periodical average cost","property_valuation":"periodic","property_cost_method":"average"})
        product=env["product.product"].sudo().create({
            "name":"G13 Accounting Fixture Commodity","type":"consu","is_storable":True,"purchase_ok":True,
            "categ_id":category.id,"supplier_taxes_id":[Command.clear()]})
        buyer=env["exim.import.wizard"].with_user(self.buy)
        buyer.create({
            "mode":"rfq","supplier_id":self.partner_a.id,"product_id":product.id,"quantity":10,
            "price":1000,"rfq_currency_id":idr.id,"expected_on":self.day}).action_apply()
        case=env["exim.import.case"].sudo().search([
            ("company_id","=",company.id),("purchase_id.partner_id","=",self.partner_a.id)],limit=1)
        self.assertTrue(case)
        po=case.purchase_id.sudo()
        po.button_confirm()
        pick=po.picking_ids
        self.assertEqual(len(pick),1)
        pick.move_ids.quantity=10
        pick.move_ids.picked=True
        pick.with_context(skip_backorder=True).button_validate()
        self.assertEqual(pick.state,"done")
        finance_env=env(user=self.fin.id)
        rule=finance_env["exim.customs.tariff.rule"].create({
            **self.ref,"hs_code":"01010101","btki_version":"Fictional verification","commodity_description":"QA only"})
        rate=finance_env["exim.customs.fx"].create({**self.ref,"currency_id":idr.id,"idr_per_unit":1})
        rule.action_approve()
        rate.action_approve()
        est=finance_env["exim.customs.tariff.estimate"].create({
            "name":"G13 allocated IDR test","purchase_id":po.id,"purchase_line_id":po.order_line.id,"quantity":10,
            "origin_id":self.vn.id,"currency_id":idr.id,"assessed_on":self.day,
            "goods":10000,"tariff_id":rule.id,"fx_id":rate.id})
        est.action_approve()
        self.assertIsNone(est._actual_native())
        journal=env["account.journal"].sudo().search([("company_id","=",company.id),("type","=","purchase")],limit=1)
        fee=env["product.product"].sudo().create({"name":"G13 Valuation Fee","type":"service","landed_cost_ok":True})
        cost=env["stock.landed.cost"].sudo().create({
            "company_id":company.id,"picking_ids":[Command.set(pick.ids)],"account_journal_id":journal.id,
            "cost_lines":[Command.create({"name":"Verified Fee","product_id":fee.id,"price_unit":2000,"split_method":"equal"})]})
        cost.compute_landed_cost()
        cost.button_validate()
        self.assertEqual(cost.state,"done")
        self.assertEqual(cost.valuation_adjustment_lines.move_id,pick.move_ids)
        self.assertAlmostEqual(cost.valuation_adjustment_lines.former_cost,10000,places=0)
        self.assertAlmostEqual(est._actual_native(),12000,places=0)

    def test_explicit_decimal_factor_is_preserved(self):
        rule=self._rule(vat_factor_mode="decimal",vat_factor=0.75)
        rule.action_approve()
        rate=self._rate()
        rate.action_approve()
        row=self._estimate(rule,rate)
        row.action_approve()
        self.assertEqual(row.snapshot["basis_factors"]["vat"],{"mode":"decimal","factor":"0.75"})
        self.assertEqual(row.snapshot["bases"]["vat"],126000000)
        self.assertEqual(row.ppn_idr,15120000)
