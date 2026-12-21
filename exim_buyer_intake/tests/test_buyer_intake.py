from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEximBuyerIntake(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.ref("base.main_company")
        sales = cls.env.ref("sales_team.group_sale_salesman")
        internal = cls.env.ref("base.group_user")
        cls.sales = cls.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Exim QA Intake Sales", "login": "exim_qa_intake_sales",
            "company_id": cls.company.id, "company_ids": [Command.set(cls.company.ids)],
            "group_ids": [Command.set((sales | internal).ids)],
        })
        cls.buyer = cls.env["res.partner"].create({"name": "Exim QA Intake Buyer", "is_company": True})

    def _inquiry(self, **contact):
        return self.env["crm.lead"].with_user(self.sales).with_context(
            allowed_company_ids=self.company.ids, tracking_disable=True,
        ).create({
            "name": "Exim QA Inquiry", "type": "opportunity", "company_id": self.company.id,
            "user_id": self.sales.id, "partner_id": self.buyer.id, "email_from": False,
            "exim_is_buyer_inquiry": True, "exim_contact_verified": True,
            "exim_inquiry_reference": "EXIM-QA-001", "exim_commodity_interest": "Coffee",
            **contact,
        })

    def test_one_contact_and_quote_link(self):
        lead = self._inquiry(exim_whatsapp="+62 812 0000 1122")
        with self.assertRaises(UserError):
            lead.action_new_quotation()
        mails = self.env["mail.mail"].sudo().search_count([])
        self.assertTrue(lead.action_exim_qualify_inquiry())
        self.assertEqual(lead.exim_qualified_by_id, self.sales)
        self.assertEqual(lead.action_new_quotation()["context"]["default_opportunity_id"], lead.id)
        quote = self.env["sale.order"].with_user(self.sales).with_context(tracking_disable=True).create({
            "partner_id": self.buyer.id, "company_id": self.company.id, "opportunity_id": lead.id,
        })
        self.assertEqual(quote.exim_inquiry_reference, "EXIM-QA-001")
        self.assertEqual(self.env["mail.mail"].sudo().search_count([]), mails)
        with self.assertRaises(UserError):
            lead.write({"exim_is_buyer_inquiry": False})

    def test_missing_contact_and_metadata_protection(self):
        lead = self._inquiry()
        with self.assertRaises(UserError):
            lead.action_exim_qualify_inquiry()
        with self.assertRaises(AccessError):
            lead.write({"exim_qualified_by_id": self.sales.id})

    def test_normalized_duplicate_email(self):
        first = self._inquiry(email_from="buyer@example.test")
        duplicate = self._inquiry(email_from="BUYER@EXAMPLE.TEST")
        first.action_exim_qualify_inquiry()
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            duplicate.action_exim_qualify_inquiry()
            duplicate.flush_recordset()
        self.assertFalse(duplicate.exim_qualified_at)

    def test_linked_export_requires_approval_even_with_no_costs(self):
        lead = self._inquiry(email_from="approval@example.test")
        lead.action_exim_qualify_inquiry()
        product = self.env["product.product"].create({"name": "Export control coffee", "list_price": 10})
        quote = self.env["sale.order"].with_user(self.sales).create({
            "partner_id": self.buyer.id, "company_id": self.company.id, "opportunity_id": lead.id,
            "order_line": [Command.create({"product_id": product.id, "product_uom_qty": 1})],
        })
        with self.assertRaisesRegex(UserError, "Finance approval"):
            quote.action_confirm()
        with self.assertRaisesRegex(UserError, "linked export inquiry"):
            quote.write({"opportunity_id": False})
        self.assertEqual(quote.state, "draft")
        native = quote.copy({"opportunity_id": False})
        self.assertFalse(native._exim_requires_finance())
