import base64

from odoo import Command, fields
from odoo.addons.exim_export_operations.tests.test_shipment_and_payment import TestEximShipmentAndPayment
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestTradeDocuments(TestEximShipmentAndPayment):
    def _ops(self):
        return self.env["exim.workspace.ui"].with_user(self.exim_ops)

    def _docs(self,pick):
        return self.env["exim.trade.document"].with_user(self.exim_ops).search([("picking_id","=",pick.id)])

    def _wizard(self,doc,mode,**vals):
        return self.env["exim.trade.document.wizard"].with_user(self.exim_ops).create(
            {"document_id":doc.id,"mode":mode,**vals})

    def test_split_shipment_checklist_versions_and_review(self):
        pick=self.order.picking_ids.with_user(self.exim_ops)
        work=self._ops()
        work.run_step("td_shipment",pick.id,"td_start")
        work.run_step("td_shipment",pick.id,"td_start")
        self.assertEqual(len(self._docs(pick)),3)
        doc=self._docs(pick).filtered(lambda d:d.kind=="packing")
        with self.assertRaises(UserError):
            work.run_step("td_document",doc.id,"td_review")
        self._wizard(doc,"due",due_date=fields.Date.context_today(pick)).action_apply()
        self.assertEqual(doc.due_date,fields.Date.context_today(pick))
        for n in (1,2):
            payload=base64.b64encode(f"%PDF-1.4 QA version {n}".encode()).decode()
            self._wizard(doc,"upload",filename=f"packing-v{n}.pdf",file_data=payload).action_apply()
            self.assertEqual(doc.current_version_id.number,n)
            self.assertEqual(doc.current_version_id.file_data.content,base64.b64decode(payload))
            work.run_step("td_document",doc.id,"td_review")
            self.assertEqual(doc.current_version_id.reviewed_by,self.exim_ops)
        old=doc.version_ids.filtered(lambda v:v.number==1)
        self.assertTrue(old.reviewed_at)
        self.assertEqual(work.run_step("td_document",doc.id,f"td_file:{old.id}")["res_id"],old.id)
        self.assertEqual(work.get_screen("td_shipment",pick.id)["metrics"][0][1],"2")
        pick.move_ids.quantity=4
        pick.move_ids.picked=True
        pick.with_context(skip_backorder=True).button_validate()
        later=self.order.picking_ids.filtered(lambda p:p.backorder_id==pick)
        self.assertEqual(len(later),1)
        work.run_step("td_shipment",later.id,"td_start")
        self.assertEqual(len(self._docs(later)),3)
        self.assertFalse(self._docs(later).mapped("current_version_id"))
        self.assertEqual(doc.current_version_id.number,2)

    def test_document_access_and_public_demo_upload_controls(self):
        pick=self.order.picking_ids
        work=self._ops()
        work.run_step("td_shipment",pick.id,"td_start")
        doc=self._docs(pick)[0]
        with self.assertRaises(UserError):
            self._wizard(doc,"upload",filename="bad.pdf",file_data=base64.b64encode(b"not PDF").decode()).action_apply()
        sample=base64.b64encode(b"%PDF-1.4 QA version").decode()
        self._wizard(doc,"upload",filename="safe.pdf",file_data=sample).action_apply()
        version=doc.current_version_id
        with self.assertRaises(AccessError):
            version.write({"filename":"changed.pdf"})
        company_b=self.env["res.company"].create({"name":"G02 other company"})
        outside=self.env["res.users"].create({
            "name":"G02 Outside Operations","login":"g02-outside-operations","company_id":company_b.id,
            "company_ids":[Command.set(company_b.ids)],
            "group_ids":[Command.set((self.env.ref("base.group_user") |
                self.env.ref("exim_export_operations.group_exim_operations")).ids)]})
        for user in (outside,self.exim_sales):
            with self.assertRaises(AccessError):
                self.env["exim.workspace.ui"].with_user(user).get_screen("td_document",doc.id)
            with self.assertRaises(AccessError):
                version.with_user(user).read(["file_data"])
        self.env["ir.config_parameter"].sudo().set_bool("exim_trade_documents.demo_read_only_uploads",True)
        with self.assertRaises(AccessError):
            self._wizard(doc,"upload",filename="blocked.pdf",file_data=sample)
        with self.assertRaises(AccessError):
            work.run_step("td_document",doc.id,"td_upload")
