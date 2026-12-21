from odoo import Command, fields
from odoo.addons.exim_buyer_intake.tests.test_buyer_intake import TestEximBuyerIntake
from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestBuyerCRMAcceptance(TestEximBuyerIntake):
    def _apply(self, lead, mode, **vals):
        wizard = self.env["exim.buyer.crm.wizard"].with_user(self.sales).create(
            {"lead_id": lead.id, "kind": mode, **vals})
        return wizard.action_apply()

    def test_qualified_buyer_pipeline_followup_and_native_quote(self):
        lead = self._inquiry(email_from="pipeline@example.invalid")
        crm = self.env["exim.workspace.ui"].with_user(self.sales)
        self.assertFalse(crm.get_screen("crm_pipeline")["queue"])
        lead.action_exim_qualify_inquiry()
        row = crm.get_screen("crm_pipeline")["queue"]
        self.assertEqual([(r["id"], r["owner"]) for r in row], [(lead.id,self.sales.name)])
        mails = self.env["mail.mail"].sudo().search_count([])
        today = fields.Date.context_today(lead)
        self._apply(lead, "plan", due=today, summary="Confirm next purchase window")
        self.assertIn("Confirm next purchase window", crm.get_screen("crm_pipeline")["queue"][0]["next"])
        self._apply(lead, "complete", note="Buyer requested updated quotation")
        self.assertFalse(lead.sudo().exim_crm_due)
        stage = self.env["crm.stage"].create({"name":"G01 QA Discussion"})
        self._apply(lead, "stage", stage_id=stage.id)
        self.assertEqual(lead.stage_id,stage)
        action = crm.run_step("crm_case",lead.id,"crm_new_quote")
        self.assertEqual(action["context"]["default_opportunity_id"],lead.id)
        quote = self.env["sale.order"].with_user(self.sales).with_context(tracking_disable=True).create({
            "partner_id": self.buyer.id,"company_id":self.company.id,"opportunity_id":lead.id})
        case = crm.get_screen("crm_case",lead.id)
        self.assertEqual(case["main"][2]["rows"][0][0],quote.name)
        self.assertEqual(len(lead.sudo().exim_crm_history),3)
        self.assertEqual(self.env["mail.mail"].sudo().search_count([]),mails)

    def test_lost_reason_and_unauthorized_actions(self):
        lead = self._inquiry(email_from="lost@example.invalid")
        lead.action_exim_qualify_inquiry()
        finance = self.env["res.users"].create({"name":"G01 Finance","login":"g01-finance",
            "company_id": self.company.id,"company_ids":[Command.set(self.company.ids)],
            "group_ids":[Command.set((self.env.ref("base.group_user") | self.env.ref("exim_quote_review.group_exim_finance")).ids)]})
        company_b = self.env["res.company"].create({"name":"G01 Other Company"})
        outsider = self.env["res.users"].create({"name":"G01 Outside Sales", "login":"g01-outside-sales",
            "company_id":company_b.id,"company_ids":[Command.set(company_b.ids)],
            "group_ids":[Command.set((self.env.ref("base.group_user") | self.env.ref("sales_team.group_sale_salesman")).ids)]})
        for user in (finance,outsider):
            with self.assertRaises(AccessError):
                self.env["exim.workspace.ui"].with_user(user).get_screen("crm_case",lead.id)
            with self.assertRaises(AccessError):
                self.env["exim.buyer.crm.wizard"].with_user(user).create(
                    {"lead_id":lead.id,"kind":"complete"}).action_apply()
        with self.assertRaises(AccessError):
            lead.write({"exim_crm_summary":"Bypass the follow-up"})
        with self.assertRaises(UserError):
            self._apply(lead, "complete", note="Not scheduled")
        reason=self.env["crm.lost.reason"].create({"name":"Order window closed"})
        self._apply(lead,"lost",lost_reason_id=reason.id)
        self.assertFalse(lead.active)
        self.assertEqual(lead.lost_reason_id,reason)
        crm = self.env["exim.workspace.ui"].with_user(self.sales)
        self.assertFalse(crm.get_screen("crm_pipeline")["queue"])
        self.assertEqual(crm.get_screen("crm_lost")["queue"][0]["next"],reason.name)
        with self.assertRaises(UserError):
            crm.run_step("crm_case",lead.id,"crm_new_quote")
