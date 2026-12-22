from odoo import api, models, _
from odoo.exceptions import AccessError, UserError
from .tariff import _finance


class CustomsTariffEstimateReport(models.AbstractModel):
    _name = "report.exim_customs_tariff.estimate_report"
    _description = "Indonesian customs estimate supporting worksheet"

    @api.model
    def _get_report_values(self, docids, data=None):
        if not docids or len(docids) > 30 or any(type(i) is not int or i < 1 for i in docids):
            raise AccessError(_("Choose approved estimates from the active company."))
        docs = self.env["exim.customs.tariff.estimate"].browse(docids).exists()
        if len(docs) != len(set(docids)):
            raise AccessError(_("An estimate is not available."))
        docs.check_access("read")
        for doc in docs:
            if doc.company_id != self.env.company or not _finance(self.env, doc.company_id):
                raise AccessError(_("Only assigned Finance may print the customs worksheet."))
            if doc.state != "approved" or not doc.snapshot:
                raise UserError(_("Approve the estimate before printing its supporting worksheet."))
        return {"doc_ids": docs.ids, "doc_model": docs._name, "docs": docs}


class CustomsEstimatePrint(models.Model):
    _inherit = "exim.customs.tariff.estimate"

    def action_print_worksheet(self):
        self.ensure_one()
        self.env["report.exim_customs_tariff.estimate_report"]._get_report_values(self.ids)
        return self.env.ref("exim_customs_tariff.action_estimate_worksheet").report_action(self)
