from datetime import timedelta

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestTradeFinance(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.buyer = cls.env["res.partner"].create({"name":"G12 test buyer"})
        cls.bank = cls.env["res.partner"].create({"name":"G12 test bank"})
        cls.other = cls.env["res.partner"].create({"name":"G12 other buyer"})
        def staff(login, groups):
            return cls.env["res.users"].sudo().with_context(no_reset_password=True).create({
                "name": login, "login": login, "company_id": cls.company.id, "company_ids": [Command.set(cls.company.ids)],
                "group_ids": [Command.set([cls.env.ref(key).id for key in ["base.group_user", *groups]])],
            })
        finance = ["exim_quote_review.group_exim_finance", "account.group_account_invoice"]
        cls.reviewer = staff("g12-model-finance", finance)
        cls.unassigned = staff("g12-model-unassigned", finance)
        cls.sales = staff("g12-model-sales", ["sales_team.group_sale_salesman"])
        cls.company.exim_finance_user_id = cls.reviewer
        cls.today = fields.Date.today()
        cls.expiry = cls.today + timedelta(days=30)
        cls.Instrument = cls.env["exim.trade.finance"].with_user(cls.reviewer)
        cls.Drawing = cls.env["exim.trade.finance.drawing"].with_user(cls.reviewer)
        cls.Document = cls.env["exim.trade.finance.document"].with_user(cls.reviewer)
        cls.Charge = cls.env["exim.trade.finance.charge"].with_user(cls.reviewer)

    def _create(self, **extra):
        vals = dict(name="G12-LC-QA", bank_id=self.bank.id, currency_id=self.company.currency_id.id,
                    partner_id=self.buyer.id, amount=100, expiry_date=self.expiry)
        return self.Instrument.create(dict(vals, **extra))

    def _issue(self, **extra):
        item = self._create(**extra)
        item.action_submit()
        item.action_approve()
        item.write(dict(bank_reference="listed-001", issue_date=self.today))
        item.action_issue()
        return item

    def _draw(self, item, **extra):
        return self.Drawing.create(dict(dict(finance_id=item.id, reference="DRAW-QA", amount=25, date=self.today), **extra))

    def _invoice(self, partner, *, move_type="out_invoice", do_post=True, amount=80):
        values = {
            "move_type": move_type, "partner_id": partner.id, "invoice_date": self.today,
            "invoice_line_ids": [Command.create({
                "product_id": self.product_a.id, "quantity": 1, "price_unit": amount,
                "tax_ids": [Command.clear()],
            })],
        }
        move = self.env["account.move"].create(values)
        if do_post:
            move.action_post()
        return move

    def test_manual_lifecycle_and_document_evidence(self):
        item = self._create()
        doc = self.Document.create({"finance_id": item.id, "name":"Packing list", "reference":"FP-123"})
        with self.assertRaises(AccessError):
            item.write({"state": "approved"})
        with self.assertRaises(UserError):
            item.action_issue()
        item.action_submit()
        self.assertTrue(item.submitted_at)
        with self.assertRaises(UserError):
            item.write({"amount": 110})
        item.action_approve()
        with self.assertRaises(UserError):
            item.action_issue()
        item.write({"bank_reference":" g12-bank-ref ", "issue_date":self.today})
        item.action_issue()
        self.assertEqual(item.bank_reference, "G12-BANK-REF")
        self.assertTrue(item.issued_at)
        with self.assertRaises(UserError):
            item.action_close()
        doc.action_receive()
        doc.action_review()
        item.action_close()
        self.assertEqual(item.state, "closed")
        self.assertTrue(item.closed_at)

    def test_drawing_overdraw_and_amendment(self):
        item = self._issue()
        first = self._draw(item, amount=80)
        with self.assertRaises(AccessError):
            first.write({"state":"confirmed"})
        first.action_confirm()
        self.assertEqual(item.drawn_amount, 80)
        self.assertEqual(item.remaining_amount, 20)
        second = self._draw(item, reference="DRAW-2", amount=25)
        with self.assertRaises(ValidationError):
            second.action_confirm()
        self.assertEqual(item.drawn_amount, 80)
        with self.assertRaises(ValidationError):
            item.action_amend(70, self.expiry, False, "Invalid bank amendment")
        item.action_amend(110, self.expiry, False, "Bank confirmation AM-01")
        self.assertEqual(item.amendment_count, 1)
        self.assertEqual(item.amendment_reason, "Bank confirmation AM-01")
        second.action_confirm()
        self.assertEqual(item.remaining_amount, 5)
        with self.assertRaises(UserError):
            item.action_cancel()

    def test_role_denial_and_state_on_create(self):
        item = self._create()
        vals = dict(name="another", bank_id=self.bank.id, partner_id=self.buyer.id, amount=50, expiry_date=self.expiry)
        with self.assertRaises(AccessError):
            self.Instrument.create(dict(vals, state="issued"))
        for user in (self.sales, self.unassigned):
            model = self.Instrument.with_user(user)
            with self.assertRaises(AccessError):
                model.create(vals)
            with self.assertRaises(AccessError):
                item.with_user(user).read(["amount"])
            with self.assertRaises(AccessError):
                item.with_user(user).action_submit()

    def test_terms_validation(self):
        for key, value in (("amount", 0), ("latest_shipment_date", self.expiry + timedelta(days=1))):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self._create(**{key: value})
        with self.assertRaises(AccessError):
            self.Instrument.with_context(default_state="issued").create({
                "name":"context", "bank_id":self.bank.id, "partner_id":self.buyer.id,
                "amount":20, "expiry_date":self.expiry,
            })

    def test_invoice_party_state_amount_and_reversal(self):
        item = self._issue()
        wrong = self._invoice(self.other)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._draw(item, move_id=wrong.id)
        correct = self._invoice(self.buyer, do_post=False)
        draw = self._draw(item, move_id=correct.id, amount=90)
        with self.assertRaises(ValidationError):
            draw.action_confirm()
        correct.action_post()
        with self.assertRaises(ValidationError):
            draw.action_confirm()
        draw.amount = 80
        draw.action_confirm()
        reversal = correct._reverse_moves([{"date":self.today}], cancel=True)
        if reversal.state != "posted":
            reversal.action_post()
        self.assertTrue(item.evidence_needs_review)
        with self.assertRaises(ValidationError):
            item.action_close()

    def test_internal_reference_sequence(self):
        first = self._create(name="New")
        second = self._create(name="New")
        self.assertTrue(first.name.startswith("TF/"))
        self.assertNotEqual(first.name, second.name)

    def test_vendor_bill_cost_and_fx_validation(self):
        item = self._issue(direction="import")
        bill = self._invoice(self.bank, move_type="in_invoice", amount=10)
        charge = self.Charge.create({
            "finance_id": item.id, "reference":"Bank invoice 01", "amount":10, "currency_id":self.company.currency_id.id,
            "date":self.today, "move_id":bill.id,
        })
        self.assertEqual(charge.company_amount, 10)
        currency = (self.env.ref("base.EUR") | self.env.ref("base.USD")) - self.company.currency_id
        currency = currency[:1]
        self.env["res.currency.rate"].search([("currency_id", "=", currency.id)]).unlink()
        self.env["res.currency.rate"].create({
            "currency_id":currency.id,"company_id":self.company.root_id.id,"rate":0.5,
            "name":self.today + timedelta(days=2),
        })
        vals = dict(finance_id=item.id, reference="Bank invoice FX", amount=5, currency_id=currency.id, date=self.today)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.Charge.create(vals)
        self.env["res.currency.rate"].create({
            "currency_id":currency.id,"company_id":self.company.root_id.id,"rate":0.5,"name":self.today,
        })
        self.assertEqual(self.Charge.create(vals).company_amount, 10)

    def test_cross_model_accounting_claim_is_exclusive(self):
        item = self._issue(direction="import", partner_id=self.bank.id)
        bill = self._invoice(self.bank, move_type="in_invoice", amount=15)
        drawing = self._draw(item, move_id=bill.id, amount=10)
        self.assertEqual(self.env["exim.trade.finance.move.claim"].sudo().search(
            [("move_id", "=", bill.id)]).drawing_id, drawing)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.Charge.create({
                "finance_id": item.id, "reference": "Duplicate bank evidence", "amount": 10,
                "date": self.today, "move_id": bill.id,
            })
        with self.assertRaises(AccessError):
            self.env["exim.trade.finance.move.claim"].with_user(self.reviewer).search([])
        drawing.move_id = False
        self.assertFalse(self.env["exim.trade.finance.move.claim"].sudo().search([("move_id", "=", bill.id)]))
        charge = self.Charge.create({
            "finance_id":item.id, "reference":"Once released", "amount":10,
            "date":self.today, "move_id":bill.id,
        })
        self.assertEqual(self.env["exim.trade.finance.move.claim"].sudo().search(
            [("move_id", "=", bill.id)]).charge_id, charge)

    def test_mixed_invoice_orders_are_not_allocated(self):
        def quote():
            return self.env["sale.order"].with_user(self.sales).create({
                "partner_id":self.buyer.id, "company_id":self.company.id,
                "order_line":[Command.create({"product_id":self.product_a.id, "price_unit":40,
                                              "product_uom_qty":1, "tax_ids":[Command.clear()]})],
            })
        own, other = quote(), quote()
        item = self._issue(sale_id=own.id)
        invoice = self.env["account.move"].create({
            "move_type":"out_invoice", "partner_id":self.buyer.id, "invoice_date":self.today,
            "invoice_line_ids":[Command.create({
                "product_id":self.product_a.id, "quantity":1, "price_unit":40, "tax_ids":[Command.clear()],
                "sale_line_ids":[Command.set(order.order_line.ids)],
            }) for order in (own, other)],
        })
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._draw(item, move_id=invoice.id)

    def test_bank_fee_with_non_expense_line_rejected(self):
        item = self._issue(direction="import")
        account = self.env["account.account"].create({
            "name":"G12 bank fee non-expense test asset", "code":"136678", "account_type":"asset_current",
            "company_ids":[Command.set(self.company.ids)],
        })
        bill = self._invoice(self.bank, move_type="in_invoice", do_post=False, amount=5)
        bill.write({"invoice_line_ids":[Command.create({
            "name":"Non-fee asset", "account_id":account.id, "price_unit":20, "quantity":1,
            "tax_ids":[Command.clear()],
        })]})
        bill.action_post()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.Charge.create({
                "finance_id":item.id, "reference":"Mixed bank bill", "amount":10, "date":self.today,
                "move_id":bill.id,
            })
