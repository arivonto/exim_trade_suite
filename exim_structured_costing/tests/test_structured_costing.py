from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestStructuredCosting(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        cls.other = cls.env["res.company"].create({"name": "Exim cost test outsider company"})
        internal = cls.env.ref("base.group_user")
        sales_role = cls.env.ref("sales_team.group_sale_salesman")
        finance_role = cls.env.ref("exim_quote_review.group_exim_finance")
        def user(login, company, group):
            return cls.env["res.users"].with_context(no_reset_password=True).create({
                "login": login, "name": login, "company_id": company.id,
                "company_ids": [Command.set(company.ids)],
                "group_ids": [Command.set((internal | group).ids)],
            })
        cls.sales = user("costing.test.sales", cls.company, sales_role)
        cls.finance = user("costing.test.finance", cls.company, finance_role)
        cls.outside = user("costing.test.outside", cls.other, sales_role)
        cls.company.exim_finance_user_id = cls.finance
        p = cls.env["res.partner"].create({"name": "Synthetic costing test buyer"})
        prod = cls.env["product.product"].create({"name": "Synthetic test coffee"})
        cls.order = cls.env["sale.order"].with_user(cls.sales).create({
            "partner_id": p.id, "company_id": cls.company.id, "user_id": cls.sales.id,
            "exim_trade_term": "FOB Jakarta", "exim_route": "Jakarta to Singapore",
            "order_line": [Command.create({"product_id": prod.id, "product_uom_qty": 1000, "price_unit": 25,
                                          "tax_ids": [Command.clear()]})],
        })

    def _editor(self, order=None):
        order = order or self.order
        action = order.action_exim_edit_cost_sheet()
        return self.env["exim.cost.wizard"].with_user(self.sales).browse(action["res_id"])

    def _line(self, amount, party, stage="fob", currency=None, **kw):
        return Command.create({
            "code": party, "amount_text": str(amount), "party": party, "stage": stage,
            "source_currency": currency or self.order.currency_id.name,
            "evidence_reference": "Synthetic reference", "evidence_type": "estimated", **kw,
        })

    def test_seller_margin_and_landed_include_different_charges(self):
        w = self._editor()
        w.line_ids = [self._line(13325, "seller"), self._line(1250, "buyer", stage="landed")]
        w.action_apply()
        self.assertIn("LANDED", self.order.exim_cost_stage_summary)
        self.assertEqual(self.order.get_exim_quote_review()["seller_cost"], 13325)
        self.order.exim_costs_complete = True
        self.assertAlmostEqual(self.order.exim_quoted_margin, 46.7)
        self.order.action_exim_submit_review()
        self.order.with_user(self.finance).action_exim_finance_approve()
        self.assertEqual(self.order.exim_review_status, "approved")
        self.assertEqual(self.order.exim_review_snapshot["structured_cost_sheet"]["rows"][1]["party"], "buyer")
        w = self._editor()
        w.line_ids.filtered(lambda l:l.party == "buyer").evidence_reference = "New cost evidence"
        w.action_apply()
        self.order.exim_costs_complete = True
        self.assertEqual(self.order.exim_review_status, "stale")
        with self.assertRaises(UserError):
            self.order.action_confirm()

    def test_outside_company_and_direct_cost_write_are_blocked(self):
        with self.assertRaises(AccessError):
            self.order.with_user(self.outside).action_exim_edit_cost_sheet()
        with self.assertRaises(AccessError):
            self.order.write({"exim_cost_sheet": {"rows": []}})

    def test_missing_fx_is_blocked(self):
        w = self._editor()
        foreign = "IDR" if self.order.currency_id.name != "IDR" else "USD"
        w.line_ids = [self._line(1500, "seller", currency=foreign)]
        with self.assertRaisesRegex(ValidationError, "FX"):
            w.action_apply()
        self.assertFalse(self.order.exim_cost_sheet)

    def test_old_quote_snapshot_shape_is_preserved(self):
        self.order.exim_goods_cost = 100
        self.order.exim_costs_complete = True
        self.order.action_exim_submit_review()
        self.order.with_user(self.finance).action_exim_finance_approve()
        self.assertNotIn("structured_cost_sheet", self.order.exim_review_snapshot)
        self.assertEqual(self.order.exim_review_status, "approved")
