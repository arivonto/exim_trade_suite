from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install","-at_install")
class TestReadiness(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company

        def staff(key, groups, company=None):
            company = company or cls.company
            groups = ["base.group_user"] + groups
            return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name":key,"login":key.replace(" ","-"),"company_id":company.id,"company_ids":[Command.set(company.ids)],
                "group_ids":[Command.set([cls.env.ref(g).id for g in groups])]})

        fin=["exim_quote_review.group_exim_finance","account.group_account_invoice"]
        reviewer=["exim_coretax_readiness.group_coretax_reviewer"]
        cls.preparer=staff("G06 Finance",fin)
        cls.reviewer=staff("G06 Reviewer",reviewer)
        cls.other=staff("G06 Other Company",reviewer,cls.env["res.company"].sudo().create({"name":"G06 Outside"}))
        cls.sales=staff("G06 Sales",["sales_team.group_sale_salesman"])
        cls.unlicensed=staff("G06 Finance Without Billing",fin[:1])

    def _move(self):
        m=self.env["account.move"].create({
            "move_type":"out_invoice","partner_id":self.partner_a.id,"invoice_date":fields.Date.today(),
            "invoice_line_ids":[Command.create({"product_id":self.product_a.id,"quantity":2,"price_unit":135})]})
        m.action_post()
        return m

    def _w(self,user):
        return self.env["exim.workspace.ui"].with_user(user)

    def _save(self, user, move, key, **data):
        act=self._w(user).run_step("coretax_invoice",move.id,key)
        w=self.env[act["res_model"]].with_user(user).browse(act["res_id"])
        w.write(data)
        w.action_apply()

    def test_exceptions_review_versions_download_and_determinism(self):
        m=self._move()
        packet=self.env["exim.coretax.packet"]
        self._save(self.preparer,m,"ct_prepare")
        p1=packet._history(m)[:1]
        self.assertEqual(p1.state,"incomplete")
        self.assertIn("Supporting record reference",p1.exceptions)
        with self.assertRaises(AccessError):
            packet.with_user(self.preparer)._download(p1.id)
        self._save(self.preparer,m,"ct_prepare",evidence="Internal example REF-A",treatment="Example internal treatment note.")
        p2=packet._history(m)[:1]
        self.assertEqual(p2.previous_id,p1)
        self.assertEqual(p2.snapshot,p1.snapshot)
        self.assertEqual(p2.mapping,p1.mapping)
        with self.assertRaises(AccessError):
            self._w(self.preparer).run_step("coretax_invoice",m.id,"ct_review")
        self._save(self.reviewer,m,"ct_review",decision="return",note="Check supporting record.")
        self.assertEqual(p2.state,"returned")
        self._save(self.preparer,m,"ct_prepare",evidence="Updated example REF-B",treatment="Same treatment, corrected support.")
        p3=packet._history(m)[:1]
        self._save(self.reviewer,m,"ct_review",decision="approve",note="Internal check completed.")
        self.assertEqual(p3.state,"approved")
        self.assertEqual(p3.reviewer_id,self.reviewer)
        body = packet.with_user(self.preparer)._download(p3.id)
        self.assertIn("BUKAN FORMULIR RESMI",body)
        self.assertIn("Tanggal pembukuan",body)
        action=self._w(self.preparer).run_step("coretax_invoice",m.id,"ct_version:"+str(p1.id))
        form=self._w(self.preparer).get_screen(action["params"]["page"],action["params"]["ident"])
        self.assertIn(["Revision","1"],form["main"][2]["pairs"])
        for user in (self.sales,self.other,self.unlicensed):
            with self.assertRaises(AccessError):
                self._w(user).get_screen("coretax_invoice",m.id)
            with self.assertRaises(AccessError):
                packet.with_user(user)._download(p3.id)
        with self.assertRaises(AccessError):
            p3.with_user(self.preparer).write({"state":"returned"})
        with self.assertRaises(AccessError):
            p3.with_user(self.preparer).read(["snapshot"])
        with self.assertRaises(UserError):
            packet.with_user(self.preparer)._prepare(m.id,p2.id,"Example","Example")
        self.assertEqual(p1.state,"incomplete")

    def test_independent_review_corrections_and_demo_read_only(self):
        m=self._move()
        packet=self.env["exim.coretax.packet"]
        self._save(self.reviewer,m,"ct_prepare",evidence="QA evidence",treatment="QA treatment")
        p=packet._history(m)[:1]
        with self.assertRaises(AccessError):
            packet.with_user(self.reviewer)._review(m.id,p.id,"approve","Not independent.")
        reverse=m._reverse_moves(default_values_list=[{"invoice_date":fields.Date.today()}],cancel=True)
        self.assertEqual(reverse.state,"posted")
        self.assertEqual(self._w(self.reviewer).get_screen("coretax_invoice",m.id)["side"][0]["pill"],"Check Accounting Correction")
        with self.assertRaises(UserError):
            packet.with_user(self.preparer)._prepare(m.id,p.id,"Obsolete","Obsolete")
        self._save(self.preparer,reverse,"ct_prepare",evidence="QA correction evidence",treatment="Linked accounting correction.")
        r=packet._history(reverse)[:1]
        self.assertEqual(r.snapshot["related_original"],m.name)
        self.assertEqual(r.state,"pending")
        self.env["ir.config_parameter"].sudo().set_bool("exim_coretax_readiness.demo_read_only",True)
        with self.assertRaises(AccessError):
            packet.with_user(self.reviewer)._review(reverse.id,r.id,"approve","Demo writes disallowed.")
        self.assertEqual(p.state,"pending")

    def test_stale_invoice_invalidates_review(self):
        m=self._move()
        packet=self.env["exim.coretax.packet"]
        self._save(self.preparer,m,"ct_prepare",evidence="A",treatment="B")
        p=packet._history(m)[:1]
        m.partner_id.name="G06 Changed Source Name"
        self.assertEqual(self._w(self.preparer).get_screen("coretax_invoice",m.id)["side"][0]["pill"],"Source Changed")
        with self.assertRaises(UserError):
            packet.with_user(self.reviewer)._review(m.id,p.id,"approve","Stale.")
