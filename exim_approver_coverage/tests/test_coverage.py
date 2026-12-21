from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.addons.exim_approver_coverage.models.coverage import GROUP, ADMIN, FINANCE, MENU, DETAIL


@tagged("post_install","-at_install")
class TestCoverage(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company=cls.env.company
        cls.other_company=cls.env["res.company"].create({"name":"G07 Separate Company"})

        def staff(name,ids,company=None):
            company=company or cls.company
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name":name,"login":name.lower().replace(" ","-"),
                "company_id":company.id,"company_ids":[Command.set(company.ids)],
                "group_ids":[Command.set([cls.env.ref(g).id for g in ["base.group_user"]+ids])]})
        cls.seller=staff("G07 Sales",["sales_team.group_sale_salesman",GROUP])
        cls.finance=staff("G07 Primary",[FINANCE])
        cls.proxy=staff("G07 Delegate",[GROUP])
        cls.stranger=staff("G07 No Role",[])
        cls.outside=staff("G07 Outside",[GROUP],cls.other_company)
        cls.admin=staff("G07 Authorized Admin",[ADMIN,"sales_team.group_sale_manager"])
        cls.company.exim_finance_user_id=cls.finance
        cls.buyer=cls.env["res.partner"].create({"name":"G07 Fictional Buyer"})
        cls.product=cls.env["product.product"].create({"name":"G07 Fictional Coffee"})
        cls.cov=cls.env["exim.approver.coverage"]

    def _as(self, record,u):
        return record.with_user(u).with_context(allowed_company_ids=[u.company_id.id])

    def _work(self,u):
        return self._as(self.env["exim.workspace.ui"],u)

    def _quote(self):
        q=self.env["sale.order"].with_user(self.seller).create({
            "company_id":self.company.id,"user_id":self.seller.id,"partner_id":self.buyer.id,
            "exim_trade_term":"FOB","exim_route":"Fictional route","exim_goods_cost":110,
            "exim_costs_complete":True,"exim_freight_cost":20,
            "order_line":[Command.create({"product_id":self.product.id,"product_uom_qty":2,"price_unit":100,
                                         "tax_ids":[Command.clear()]})]})
        self._as(q,self.seller).action_exim_submit_review()
        return q

    def _create(self,q,delegate=None,start=None,end=None):
        now=fields.Datetime.now()
        cm=self._as(self.cov,self.admin)
        return cm._assign(q.id,(delegate or self.proxy).id,start or now-timedelta(minutes=1),
                          end or now+timedelta(hours=2),"Temporary coverage in synthetic QA.")

    def _wizard(self,who,page,ident,key,**data):
        action=self._work(who).run_step(page,ident,key)
        wizard=self._as(self.env[action["res_model"]],who).browse(action["res_id"])
        wizard.write(data)
        wizard.action_apply()

    def test_exact_request_and_native_approval_audit(self):
        q, unrelated=self._quote(),self._quote()
        self.assertFalse(self._as(q,self.proxy).has_access("read"))
        now=fields.Datetime.now()
        self._wizard(self.admin,MENU,None,"cv_assign",order_id=q.id,delegate_id=self.proxy.id,
                     start_at=now-timedelta(minutes=1),end_at=now+timedelta(hours=1),reason="Coverage in synthetic QA")
        c=self.cov.sudo().search([("order_id","=",q.id)],limit=1)
        self.assertTrue(c)
        queue=self._work(self.proxy).get_screen(MENU)["queue"]
        self.assertEqual([r["id"] for r in queue],[c.id])
        with self.assertRaises(UserError):
            self._create(q)
        for who in (self.outside,self.stranger):
            with self.assertRaises(AccessError):
                self._work(who).get_screen(DETAIL,c.id)
        with self.assertRaises(AccessError):
            self._as(c,self.proxy).read(["reason"])
        with self.assertRaises(AccessError):
            self._as(q,self.proxy).action_exim_finance_approve()
        self._wizard(self.proxy,DETAIL,c.id,"cv_decide",decision="approved",note="Checked submitted quote.")
        q=q.sudo()
        self.assertEqual(q.exim_finance_decision,"approved")
        self.assertEqual(q.exim_finance_history[-1]["reviewer_id"],self.proxy.id)
        self.assertEqual(q.exim_finance_history[-1]["coverage"]["primary_reviewer_id"],self.finance.id)
        self.assertTrue(unrelated.sudo().exim_review_activity_id)
        self.assertFalse(q.exim_review_activity_id)
        self.assertFalse(self._work(self.proxy).get_screen(MENU)["queue"])

    def test_expiry_revocation_and_self_approval_are_enforced(self):
        q=self._quote()
        with self.assertRaises(UserError):
            self._create(q,self.seller)
        with self.assertRaises(UserError):
            self._create(q,self.outside)
        now=fields.Datetime.now()
        scheduled=self._create(q,start=now+timedelta(days=1),end=now+timedelta(days=2))
        active=self._create(q)
        self.assertEqual(active._stage(now),"Active")
        self.assertEqual(scheduled._stage(now),"Scheduled")
        with self.assertRaises(AccessError):
            self._as(self.cov,self.proxy)._decide(scheduled.id,"approved","Too soon")
        self._wizard(self.admin,DETAIL,active.id,"cv_revoke",reason="Primary approver is back.")
        self.assertEqual(active._stage(now),"Revoked")
        held=self._create(q)
        held.sudo().write({"start_at":now-timedelta(days=1),"end_at":now-timedelta(seconds=60)})
        self.assertEqual(held._stage(now),"Expired")
        for rec in (active,held):
            with self.assertRaises(AccessError):
                self._as(self.cov,self.proxy)._decide(rec.id,"approved","Not authorized")
        self.assertFalse(q.sudo().exim_finance_decision)
        self.assertTrue(q.sudo().exim_review_activity_id)

    def test_snapshot_and_reissued_review_do_not_inherit_access(self):
        q=self._quote()
        c=self._create(q)
        q.exim_freight_cost=31
        with self.assertRaises(UserError):
            self._as(self.cov,self.proxy)._decide(c.id,"approved","Changed quote.")
        self._as(self.cov,self.proxy)._decide(c.id,"changes","Have Sales resubmit the changed costs.")
        self._as(q,self.seller).action_exim_submit_review()
        self.assertNotEqual(c.activity_ref,q.sudo().exim_review_activity_id.id)
        with self.assertRaises(AccessError):
            self._as(self.cov,self.proxy)._decide(c.id,"approved","Old request no longer authorized.")
        self.assertFalse(self._work(self.proxy).get_screen(MENU)["queue"])
        self._as(q,self.finance).action_exim_finance_approve()
        self.assertEqual(q.sudo().exim_finance_history[-1]["reviewer_id"],self.finance.id)
        self.assertNotIn("coverage",q.sudo().exim_finance_history[-1])
