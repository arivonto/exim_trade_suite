from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEximQuoteReview(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.other_company = cls.env["res.company"].create({"name": "Exim QA Other Company"})
        sales = cls.env.ref("sales_team.group_sale_salesman")
        finance = cls.env.ref("exim_quote_review.group_exim_finance")
        internal = cls.env.ref("base.group_user")
        def user(label, company, groups):
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "name": label, "login": label.lower().replace(" ", "_"),
                "company_id": company.id, "company_ids": [Command.set(company.ids)],
                "group_ids": [Command.set(groups.ids)],
            })
        cls.seller = user("Exim QA Seller", cls.company, internal | sales)
        cls.approver = user("Exim QA Finance", cls.company, internal | finance)
        cls.outsider = user("Exim QA Outside Seller", cls.other_company, internal | sales)
        cls.no_role = user("Exim QA No Sales", cls.company, internal)
        cls.company.exim_finance_user_id = cls.approver
        buyer = cls.env["res.partner"].create({"name": "Exim QA Demo Buyer"})
        product = cls.env["product.product"].create({"name": "Exim QA Demo Coffee", "list_price": 10})
        cls.order = cls.env["sale.order"].create({
            "partner_id": buyer.id, "company_id": cls.company.id, "user_id": cls.seller.id,
            "exim_trade_term": "CIF Jebel Ali", "exim_route": "Jakarta to Jebel Ali",
            "exim_goods_cost": 11000, "exim_freight_cost": 1700, "exim_insurance_cost": 500,
            "exim_origin_cost": 875, "exim_other_cost": 500, "exim_costs_complete": True,
            "order_line": [Command.create({
                "product_id": product.id, "product_uom_qty": 2500,
                "price_unit": 10, "tax_ids": [Command.clear()],
            })],
        })

    def _as(self, user):
        return self.order.with_user(user).with_context(allowed_company_ids=user.company_ids.ids)

    def test_finance_task_is_native_and_idempotent(self):
        quotation = self._as(self.seller)
        action = quotation.action_exim_open_quote_review()
        self.assertEqual(action["tag"], "exim_quote_review.screen")
        self.assertEqual(action["params"], {"order_id": self.order.id})
        before = quotation.get_exim_quote_review()
        self.assertAlmostEqual(before["selling"], 25000)
        self.assertAlmostEqual(before["seller_cost"], 14575)
        self.assertAlmostEqual(before["contribution"], 10425)
        self.assertAlmostEqual(before["margin"], 41.7)
        tasks = self.env["mail.activity"].sudo()
        task_domain = [
            ("res_model", "=", "sale.order"), ("res_id", "=", self.order.id),
            ("activity_type_id", "=", self.env.ref("exim_quote_review.activity_type_finance_review").id),
        ]
        self.assertFalse(tasks.search(task_domain))
        mail_count = self.env["mail.mail"].sudo().search_count([])
        self.assertTrue(quotation.action_exim_request_approval()["requested"])
        self.assertTrue(quotation.action_exim_request_approval()["requested"])
        task = tasks.search(task_domain)
        self.assertEqual(len(task), 1)
        self.assertEqual(task.user_id, self.approver)
        self.assertEqual(self.order.exim_review_activity_id, task)
        self.assertEqual(self.order.exim_review_requester_id, self.seller)
        self.assertEqual(self.order.exim_review_snapshot["seller_cost"], 14575)
        self.assertTrue(self._as(self.approver).get_exim_quote_review()["requested"])
        self.assertEqual(self.env["mail.mail"].sudo().search_count([]), mail_count)

    def test_other_company_and_non_sales_roles_are_denied(self):
        for user in (self.no_role, self.outsider):
            order = self._as(user)
            with self.assertRaises(AccessError):
                order.get_exim_quote_review()
            with self.assertRaises(AccessError):
                order.action_exim_request_approval()

    def test_only_workflow_can_write_review_status(self):
        with self.assertRaises(AccessError):
            self._as(self.seller).write({"exim_review_requested_at": "2026-12-20 12:00:00"})

    def test_incomplete_costs_do_not_create_approval(self):
        self.order.exim_costs_complete = False
        with self.assertRaises(UserError):
            self._as(self.seller).action_exim_request_approval()
        self.assertFalse(self.order.exim_review_requested_at)

    def test_native_review_revision_approval_and_stale_snapshot(self):
        quotation = self._as(self.seller)
        finance_quote = self._as(self.approver)
        with self.assertRaises(UserError):
            quotation.action_confirm()
        quotation.action_exim_submit_review()
        self.assertEqual(quotation.exim_review_status, "pending")
        with self.assertRaises(AccessError):
            quotation.action_exim_finance_approve()
        with self.assertRaises(UserError):
            finance_quote._exim_finance_decide("changes", " ")
        wizard = self.env["exim.finance.changes"].with_user(self.approver).create({
            "order_id": self.order.id, "reason": "Verify freight cost."
        })
        wizard.action_request_changes()
        self.assertEqual(quotation.exim_review_status, "changes")
        self.assertEqual(quotation.exim_last_finance_reason, "Verify freight cost.")
        quotation.exim_freight_cost = 1890
        quotation.action_exim_submit_review()
        finance_quote.action_exim_finance_approve()
        self.assertEqual(quotation.exim_review_status, "approved")
        self.assertEqual(len(quotation.exim_finance_history), 2)
        self.assertIn("Verify freight cost.", quotation.exim_review_decision_log)
        self.assertIn("Approved", quotation.exim_review_decision_log)
        self.assertIn("Confirm this quotation", quotation.exim_review_next_action)
        self.assertEqual(quotation.exim_finance_history[0]["snapshot"]["seller_cost"], 14575)
        quotation.exim_freight_cost += 50
        self.assertEqual(quotation.exim_review_status, "stale")
        with self.assertRaises(UserError):
            quotation.action_confirm()

    def test_snapshot_changed_while_pending_cannot_be_approved(self):
        self._as(self.seller).action_exim_submit_review()
        self._as(self.seller).exim_freight_cost += 1
        with self.assertRaises(UserError):
            self._as(self.approver).action_exim_finance_approve()
