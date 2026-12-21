from base64 import b64encode
from odoo import Command
from odoo.addons.exim_export_operations.tests.test_shipment_and_payment import TestEximShipmentAndPayment
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install","-at_install")
class TestCustomsReadiness(TestEximShipmentAndPayment):
    def _workspace(self,user):
        return self.env["exim.workspace.ui"].with_user(user)

    def _request(self,mode,user,**values):
        pick=self.order.picking_ids
        wizard=self.env["exim.customs.wizard"].with_user(user).create(
            {"picking_id":pick.id,"mode":mode,**values})
        return wizard.action_apply()

    def _reviewer(self,label,company=None):
        company=company or self.order.company_id
        groups=self.env.ref("base.group_user")|self.env.ref("exim_customs_readiness.group_customs_reviewer")
        return self.env["res.users"].sudo().with_context(no_reset_password=True).create({
            "name":label,"login":label.lower().replace(" ","-"),"company_id":company.id,
            "company_ids":[Command.set(company.ids)],"group_ids":[Command.set(groups.ids)]})

    def _version(self,doc,name):
        wizard=self.env["exim.trade.document.wizard"].with_user(self.exim_ops).create({
            "document_id":doc.id,"mode":"upload","filename":name,
            "file_data":b64encode(b"%PDF-1.4 synthetic customs fixture").decode()})
        wizard.action_apply()
        self._workspace(self.exim_ops).run_step("td_document",doc.id,"td_review")

    def test_readiness_requires_reviewed_evidence_and_independent_reviewer(self):
        pick=self.order.picking_ids
        ops=self._workspace(self.exim_ops)
        reviewer=self._reviewer("G04 Separate Reviewer")
        broker=self.env["res.partner"].sudo().create({"name":"G04 Fictional Broker","company_id":pick.company_id.id})
        self._request("prepare",self.exim_ops,hs_reference="0901.11",broker_id=broker.id)
        self.assertEqual(ops.get_screen("customs_case",pick.id)["side"][0]["pill"],"Not Ready")
        with self.assertRaises(AccessError):
            self._request("confirm",self.exim_ops,external_reference="G04-UNVERIFIED")
        with self.assertRaises(UserError):
            self._request("confirm",reviewer,external_reference="G04-MISSING")
        ops.run_step("customs_case",pick.id,"cu_evidence")
        item_actions=ops.get_screen("td_shipment",pick.id)["side"][0]["actions"]
        self.assertIn("td_start",[item["key"] for item in item_actions])
        ops.run_step("td_shipment",pick.id,"td_start")
        docs=self.env["exim.trade.document"].with_user(self.exim_ops).search([("picking_id","=",pick.id)])
        for doc in docs.filtered(lambda d:d.kind!="customs_evidence"):
            self._version(doc,doc.kind+".pdf")
        self.assertEqual(ops.get_screen("customs_case",pick.id)["side"][0]["pill"],"Ready for Internal Handoff")
        packet=ops.run_step("customs_case",pick.id,"cu_export")
        wizard=self.env["exim.customs.wizard"].with_user(self.exim_ops).browse(packet["res_id"])
        self.assertIn(b"NOT A CUSTOMS FILING",wizard.packet.content)
        with self.assertRaises(UserError):
            self._request("confirm",reviewer,external_reference="G04-NO-EVIDENCE")
        self._version(docs.filtered(lambda d:d.kind=="customs_evidence"),"evidence.pdf")
        self._request("confirm",reviewer,external_reference="G04-SYNTHETIC")
        self.assertEqual(ops.get_screen("customs_case",pick.id)["side"][0]["pill"],"External Confirmation Recorded")
        self._version(docs.filtered(lambda d:d.kind=="packing"),"packing-revised.pdf")
        self.assertEqual(ops.get_screen("customs_case",pick.id)["side"][0]["pill"],"Review Required · Documents Changed")

    def test_no_customs_cross_company_or_self_review(self):
        pick=self.order.picking_ids
        broker=self.env["res.partner"].sudo().create({"name":"G04 Broker"})
        reviewer=self._reviewer("G04 Dual Role")
        self._request("prepare",reviewer,hs_reference="0901.11",broker_id=broker.id)
        with self.assertRaises(AccessError):
            self._request("confirm",reviewer,external_reference="G04-SELF")
        outside_company=self.env["res.company"].sudo().create({"name":"G04 Other Company"})
        outsider=self._reviewer("G04 Outside Reviewer",outside_company)
        for user in (self.exim_sales,outsider):
            with self.assertRaises(AccessError):
                self._workspace(user).get_screen("customs_case",pick.id)
