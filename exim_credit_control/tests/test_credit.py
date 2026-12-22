from datetime import timedelta
from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged

@tagged("post_install", "-at_install")
class TestEximCredit(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.buyer = cls.env["res.partner"].create({"name": "Credit QA Buyer"})
        cls.product = cls.product_a
        def staff(name, groups, company):
            return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name": name, "login": name, "company_id": company.id,
                "company_ids": [Command.set(company.ids)],
                "group_ids": [Command.set([cls.env.ref(g).id for g in ["base.group_user"] + groups])],
            })
        cls.fin = staff("credit-fin", ["exim_quote_review.group_exim_finance", "account.group_account_invoice"], cls.company)
        cls.sales = staff("credit-sales", ["sales_team.group_sale_salesman"], cls.company)
        cls.other_company = cls.env["res.company"].create({"name": "Credit QA Other"})
        cls.outside = staff("credit-other", ["exim_quote_review.group_exim_finance", "account.group_account_invoice"], cls.other_company)
        cls.company.exim_finance_user_id = cls.fin
        cls.policy = cls.env["exim.credit.policy"].with_user(cls.fin).create({"company_id": cls.company.id, "partner_id": cls.buyer.id,
                                                         "limit_amount": 100, "reason": "QA approved cap"})

    def _quote(self, amount):
        return self.env["sale.order"].with_user(self.sales).create({
            "company_id": self.company.id, "partner_id": self.buyer.id, "user_id": self.sales.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 1,
                                           "price_unit": amount, "tax_ids": [Command.clear()]})]})

    def _invoice(self, amount, due=None):
        m = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": self.buyer.id, "invoice_date": fields.Date.today(),
            "invoice_date_due": due or fields.Date.today(),
            "invoice_line_ids": [Command.create({"product_id": self.product.id, "quantity": 1,
                                                  "price_unit": amount, "tax_ids": [Command.clear()]})]})
        m.action_post()
        return m

    def test_limit_batch_and_unbilled(self):
        first, second = self._quote(60), self._quote(50)
        with self.assertRaises(UserError):
            (first | second).action_confirm()
        first.action_confirm()
        self.assertAlmostEqual(self.policy._exposure()["unbilled"], 60)
        with self.assertRaises(UserError):
            second.action_confirm()
        self.assertEqual(second.state, "draft")
        self.policy.write({"limit_amount": 110, "reason": "QA limit adjustment"})
        second.action_confirm()
        self.assertAlmostEqual(self.policy._exposure()["exposure"], 110)

    def test_posted_receivable_and_credit_note(self):
        m = self._invoice(60)
        self.assertAlmostEqual(self.policy._exposure()["receivables"], 60)
        with self.assertRaises(UserError):
            self._quote(50).action_confirm()
        reversal = m._reverse_moves([{"date": fields.Date.today()}], cancel=True)
        if reversal.state != "posted":
            reversal.action_post()
        self.assertAlmostEqual(self.policy._exposure()["receivables"], 0)
        self._quote(50).action_confirm()

    def test_overdue_policy(self):
        self._invoice(10, fields.Date.today() - timedelta(days=3))
        self.assertAlmostEqual(self.policy._exposure()["overdue"], 10)
        self.policy.write({"block_overdue": True, "reason": "QA overdue hold"})
        with self.assertRaises(UserError):
            self._quote(5).action_confirm()

    def test_role_access_and_compact_view(self):
        w = self.env["exim.workspace.ui"]
        fin = w.with_user(self.fin)
        result = fin.get_screen("credit_control")
        self.assertTrue(any(n["key"] == "credit_control" for n in result["nav"]))
        self.assertEqual(fin.get_screen("credit_buyer", self.policy.id)["metrics"][0][0], "Credit Limit")
        self.assertEqual(fin.run_step("credit_buyer", self.policy.id, "credit_edit")["res_id"], self.policy.id)
        for actor in (self.sales, self.outside):
            with self.assertRaises(AccessError):
                w.with_user(actor).get_screen("credit_buyer", self.policy.id)
            with self.assertRaises(AccessError):
                self.policy.with_user(actor).write({"limit_amount": 300, "reason": "Unauthorized"})
        self.policy.with_user(self.fin).write({"limit_amount": 200, "reason": "Approved adjustment"})
        self.assertEqual(self.policy.limit_amount, 200)

    def test_foreign_currency_recorded_rate(self):
        currency = self.env.ref("base.EUR")
        if currency == self.company.currency_id:
            currency = self.env.ref("base.USD")
        currency.active = True
        self.env["res.currency.rate"].create({"currency_id": currency.id, "company_id": self.company.id,
                                              "name": fields.Date.today(), "rate": 0.5})
        self.assertAlmostEqual(self.policy._convert(20, currency, fields.Date.today()), 40)

    def test_linked_invoice_is_not_counted_twice_and_partial_payment(self):
        first = self._quote(60)
        first.action_confirm()
        line = first.order_line[:1]
        invoice = self.env["account.move"].create({
            "move_type": "out_invoice", "partner_id": self.buyer.id,
            "invoice_date": fields.Date.today(),
            "invoice_line_ids": [Command.create({
                "product_id": self.product.id, "quantity": 1, "price_unit": 60,
                "tax_ids": [Command.clear()], "sale_line_ids": [Command.set(line.ids)],
            })],
        })
        self.assertAlmostEqual(self.policy._exposure()["unbilled"], 60)
        invoice.action_post()
        d = self.policy._exposure()
        self.assertAlmostEqual(d["receivables"], 60)
        self.assertAlmostEqual(d["unbilled"], 0)
        self.assertAlmostEqual(d["exposure"], 60)
        journal = self.company_data["default_journal_bank"]
        wizard = self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=invoice.ids,
        ).create({
            "journal_id": journal.id, "payment_date": fields.Date.today(), "amount": 20,
            "payment_method_line_id": journal.inbound_payment_method_line_ids[:1].id,
        })
        wizard._create_payments()
        self.assertAlmostEqual(self.policy._exposure()["exposure"], 40)

    def _linked_invoice(self, order, amount, kind="out_invoice", other_line=None):
        lines = order.order_line[:1].ids + (other_line.ids if other_line else [])
        move = self.env["account.move"].create({
            "move_type": kind, "partner_id": self.buyer.id, "invoice_date": fields.Date.today(),
            "invoice_line_ids": [Command.create({"product_id": self.product.id, "quantity": 1, "price_unit": amount,
                "tax_ids": [Command.clear()], "sale_line_ids": [Command.set(lines)]})]})
        move.action_post()
        return move

    def test_partial_invoice_and_reversal(self):
        order = self._quote(80)
        order.action_confirm()
        part = self._linked_invoice(order, 30)
        data = self.policy._exposure()
        self.assertAlmostEqual(data["receivables"], 30)
        self.assertAlmostEqual(data["unbilled"], 50)
        self.assertAlmostEqual(data["exposure"], 80)
        reversed_move = part._reverse_moves([{"date": fields.Date.today()}], cancel=True)
        if reversed_move.state != "posted":
            reversed_move.action_post()
        data = self.policy._exposure()
        self.assertAlmostEqual(data["receivables"], 0)
        self.assertTrue(data["ambiguous"] or data["unbilled"] >= 80)

    def test_ambiguous_shared_invoice_holds(self):
        one, two = self._quote(30), self._quote(40)
        (one | two).action_confirm()
        self._linked_invoice(one, 30, other_line=two.order_line[:1])
        data = self.policy._exposure()
        self.assertTrue(data["ambiguous"])
        with self.assertRaises(UserError):
            self._quote(1).action_confirm()

    def test_confirmed_order_price_increase_cannot_bypass_limit(self):
        order = self._quote(60)
        order.action_confirm()
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.order_line[:1].write({"price_unit": 120})
        self.assertAlmostEqual(order.amount_total, 60)

    def test_direct_state_write_cannot_bypass_limit(self):
        order = self._quote(120)
        with self.assertRaises(UserError), self.env.cr.savepoint():
            order.write({"state":"sale"})
        self.assertEqual(order.state, "draft")

    def test_missing_rate_held_and_recorded_foreign_rate(self):
        currency = self.env["res.currency"].create({"name":"XQA", "symbol":"X", "rounding":0.01, "active":True})
        price = self.env["product.pricelist"].sudo().create({"name":"Synthetic FX", "currency_id":currency.id, "company_id":self.company.id})
        order = self._quote(60)
        order.write({"pricelist_id":price.id})
        order.order_line[:1].write({"price_unit":60})
        self.env["res.currency.rate"].create({"currency_id":currency.id, "company_id":self.company.id,
            "name":fields.Date.today()+timedelta(days=1), "rate":0.5})
        with self.assertRaisesRegex(UserError, "Missing recorded currency rate"):
            order.action_confirm()
        self.env["res.currency.rate"].create({"currency_id":currency.id, "company_id":self.company.id,
            "name":fields.Date.today(), "rate":0.5})
        with self.assertRaisesRegex(UserError, "Credit limit exceeded"):
            order.action_confirm()
        self.policy.write({"limit_amount":120, "reason":"QA FX cap"})
        order.action_confirm()
        self.assertAlmostEqual(self.policy._exposure()["unbilled"],120)

    def test_aging_boundary_and_unrelated_buyer(self):
        for days, value in [(0,10),(1,20),(30,30),(31,40),(60,50),(61,60),(90,70),(91,80)]:
            self._invoice(value, fields.Date.today()-timedelta(days=days))
        d=self.policy._exposure()
        self.assertEqual(d["aging"], {"Current":10,"1–30 days":50,"31–60 days":90,"61–90 days":130,"90+ days":80})
        self.assertAlmostEqual(d["overdue"],350)
        self.assertAlmostEqual(d["receivables"],360)


    def test_same_company_unassigned_finance_cannot_read_policy(self):
        groups = [self.env.ref(g).id for g in ("base.group_user", "exim_quote_review.group_exim_finance", "account.group_account_invoice")]
        other = self.env["res.users"].sudo().with_context(no_reset_password=True).create({
           "name":"Unassigned Finance", "login":"credit-unassigned", "company_id":self.company.id,
           "company_ids":[Command.set(self.company.ids)], "group_ids":[Command.set(groups)]})
        self.assertFalse(self.env["exim.credit.policy"].with_user(other).search([("id","=",self.policy.id)]))
        with self.assertRaises(AccessError):
            self.policy.with_user(other).read(["limit_amount", "reason"])
        self.assertEqual(self.policy.with_user(self.fin).read(["limit_amount"])[0]["limit_amount"],100)

    def test_invoice_high_unit_price_does_not_mask_commitment(self):
        order = self._quote(10)
        order.order_line[:1].write({"product_uom_qty":10,"price_unit":10})
        order.order_line[:1].write({"price_unit":10})
        order.action_confirm()
        # Invoice one of ten units, charging 60 instead of the ordered 10.
        self._linked_invoice(order, 60)
        data = self.policy._exposure()
        self.assertAlmostEqual(data["receivables"],60)
        self.assertAlmostEqual(data["unbilled"],90)
        self.assertAlmostEqual(data["exposure"],150)
        with self.assertRaises(UserError):
            self._quote(1).action_confirm()

    def test_confirmed_order_decrease_remains_possible(self):
        order = self._quote(80)
        order.action_confirm()
        self.policy.write({"limit_amount":70,"reason":"QA lower cap"})
        order.order_line[:1].write({"price_unit":60})
        self.assertAlmostEqual(self.policy._exposure()["exposure"],60)

    def test_no_limit_policy_does_not_block_ordinary_sale(self):
        order = self._quote(120)
        other_buyer = self.env["res.partner"].create({"name":"Unconfigured synthetic buyer"})
        order.write({"partner_id":other_buyer.id})
        order.action_confirm()
        self.assertEqual(order.state,"sale")

    def test_native_downpayment_and_final_invoice_no_double_count(self):
        order = self._quote(100)
        # Allow order-based billing independent of physical delivery in this fixture.
        self.product.sudo().invoice_policy = "order"
        order.action_confirm()
        finance_order = order.with_user(self.fin)
        wizard = self.env["sale.advance.payment.inv"].with_user(self.fin).with_context(
            active_model="sale.order", active_ids=order.ids
        ).create({"advance_payment_method":"percentage","amount":30,
                  "sale_order_ids":[Command.set(order.ids)]})
        # Actual native wizard with QA admin fixture permissions; no broadened business role.
        deposit = wizard.sudo()._create_invoices(finance_order.sudo())
        deposit.action_post()
        d = self.policy._exposure()
        self.assertAlmostEqual(d["receivables"],30)
        self.assertAlmostEqual(d["unbilled"],70)
        self.assertAlmostEqual(d["exposure"],100)
        final = finance_order.sudo()._create_invoices(final=True)
        final.action_post()
        d = self.policy._exposure()
        self.assertAlmostEqual(d["receivables"],100)
        self.assertAlmostEqual(d["unbilled"],0)
        self.assertFalse(d["ambiguous"])


    def test_confirmed_order_new_line_cannot_bypass_cap(self):
        order = self._quote(60)
        order.action_confirm()
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self.env["sale.order.line"].with_user(self.sales).create({
                "order_id":order.id,"product_id":self.product.id,"product_uom_qty":1,
                "price_unit":50,"tax_ids":[Command.clear()]})
        self.assertAlmostEqual(order.amount_total,60)

    def test_direct_confirmed_create_cannot_bypass_cap(self):
        with self.assertRaises(UserError), self.env.cr.savepoint():
            self.env["sale.order"].with_user(self.sales).create({
                "company_id":self.company.id,"partner_id":self.buyer.id,"user_id":self.sales.id,"state":"sale",
                "order_line":[Command.create({"product_id":self.product.id,"product_uom_qty":1,
                    "price_unit":120,"tax_ids":[Command.clear()]})]})
