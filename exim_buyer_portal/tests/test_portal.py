import base64

from odoo import Command, fields
from odoo.addons.exim_export_operations.tests.test_shipment_and_payment import TestEximShipmentAndPayment
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestBuyerIsolation(TestEximShipmentAndPayment):
    def _buyer(self, suffix, groups=None, company=None):
        company = company or self.order.company_id
        partner = self.env["res.partner"].create({
            "name": "G08 Buyer " + suffix, "parent_id": self.order.partner_id.commercial_partner_id.id})
        return self.env["res.users"].create({
            "name": partner.name, "login": "g08-fixture-" + suffix, "partner_id": partner.id,
            "company_id": company.id, "company_ids": [Command.set(company.ids)],
            "group_ids": [Command.set((groups or self.env.ref("exim_buyer_portal.group_buyer_portal")).ids)],
        })

    def _version(self, number=1, reviewed=True, document=None):
        p = self.order.picking_ids[0]
        document = document or self.env["exim.trade.document"].sudo().create({
            "picking_id": p.id, "kind": "packing", "owner_id": self.env.uid})
        version = self.env["exim.trade.document.version"].sudo().create({
            "document_id": document.id, "number": number, "filename": "packing-list.pdf",
            "file_data": base64.b64encode(b"%PDF-1.4 synthetic").decode(),
            "added_by": self.env.uid, "reviewed_at": fields.Datetime.now() if reviewed else False,
            "reviewed_by": self.env.uid if reviewed else False})
        document.current_version_id = version
        return version

    def _share(self, buyer):
        return self.env["exim.buyer.case.share"].create({"order_id": self.order.id, "buyer_id": buyer.id})

    def _release(self, share, version):
        return self.env["exim.buyer.document.release"].create({"share_id": share.id, "version_id": version.id})

    def test_exact_buyer_missing_grant_and_no_native_sales_access(self):
        buyer_a, buyer_b = self._buyer("a"), self._buyer("b")
        model = self.env["exim.buyer.case.share"]
        self.assertFalse(model.with_user(buyer_a)._visible_to(buyer_a))
        a, b = self._share(buyer_a), self._share(buyer_b)
        v = self._version()
        file_a = self._release(a, v)
        self.assertFalse(model.with_user(buyer_a)._visible_to(buyer_a, b.id))
        self.assertFalse(model.with_user(buyer_b)._visible_to(buyer_b, a.id))
        self.assertEqual(model.with_user(buyer_a)._visible_to(buyer_a, a.id).id, a.id)
        self.assertEqual([file_a.id], [f["id"] for f in model.with_user(buyer_a)._visible_to(buyer_a, a.id)._buyer_projection()["files"]])
        self.assertFalse(model.with_user(buyer_b)._visible_to(buyer_b, b.id)._buyer_projection()["files"])
        self.assertEqual(set(model.with_user(buyer_a)._visible_to(buyer_a, a.id)._buyer_projection()), {"id", "reference", "status", "files"})
        for record, fields_to_read in [(v, ["file_data"]), (self.order, ["name"]), (a, ["order_id"])]:
            with self.assertRaises(AccessError):
                record.with_user(buyer_a).read(fields_to_read)

    def test_review_current_revision_and_targeted_revocation(self):
        buyer = self._buyer("revision")
        share = self._share(buyer)
        v = self._version(reviewed=False)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._release(share, v)
        v.write({"reviewed_at": fields.Datetime.now(), "reviewed_by": self.env.uid})
        release = self._release(share, v)
        self.assertTrue(release._downloadable())
        release.action_revoke()
        self.assertFalse(release._downloadable())
        self.assertTrue(v.file_data.content.startswith(b"%PDF"))
        new_release = self._release(share, v)
        new_version = self._version(2, document=v.document_id)
        self.assertFalse(new_release._downloadable())
        new_release = self._release(share, new_version)
        self.assertTrue(new_release._downloadable())
        share.action_revoke()
        self.assertFalse(new_release._downloadable())
        self.assertFalse(share.with_user(buyer)._visible_to(buyer, share.id))

    def test_company_boundary_and_native_portal_account_rejected(self):
        company_b = self.env["res.company"].create({"name": "G08 Other Company"})
        buyer_b = self._buyer("other", company=company_b)
        native = self._buyer("native", groups=self.env.ref("base.group_portal"))
        for buyer in (buyer_b, native):
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self._share(buyer)
