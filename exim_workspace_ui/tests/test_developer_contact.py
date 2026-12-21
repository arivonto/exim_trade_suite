from urllib.parse import parse_qs, urlsplit

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestDeveloperContact(TransactionCase):
    def test_contacts_public_only_when_configured_and_scoped(self):
        company=self.env.company
        company.write({"exim_developer_email":False,"exim_developer_whatsapp":"+6287807081972"})
        initial=company._exim_support_links()
        self.assertFalse(initial["email"])
        self.assertEqual(parse_qs(urlsplit(initial["qr"]).query)["value"],["https://wa.me/6287807081972"])
        company.write({"exim_developer_email":"support@example.invalid","exim_developer_whatsapp":"+62000000001"})
        self.assertEqual(company._exim_support_links()["whatsapp"],"https://wa.me/62000000001")
        self.assertEqual(company._exim_support_links()["email"],"support@example.invalid")
        other=self.env["res.company"].create({"name":"Synthetic Independent Company"})
        self.assertFalse(other._exim_support_links()["email"])
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            company.exim_developer_email = "javascript:bad"
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            company.exim_developer_whatsapp = "https://wa.me/6281234"
        company.write({"exim_developer_email":False,"exim_developer_whatsapp":False})
        self.assertFalse(company._exim_support_links()["whatsapp"])
