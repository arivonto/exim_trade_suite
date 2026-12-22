from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class TradeFinanceAmendment(models.TransientModel):
    _name = "exim.trade.finance.amendment"
    _description = "Trade finance amendment request"

    finance_id = fields.Many2one("exim.trade.finance", required=True, readonly=True)
    currency_id = fields.Many2one(related="finance_id.currency_id")
    amount = fields.Monetary(required=True)
    expiry_date = fields.Date(required=True)
    latest_shipment_date = fields.Date()
    reason = fields.Text(required=True)

    def action_apply(self):
        self.ensure_one()
        row = self.finance_id
        if not row or row.company_id != self.env.company:
            raise AccessError(_("Select an instrument in your active company."))
        row.action_amend(self.amount, self.expiry_date, self.latest_shipment_date, self.reason)
        return {"type":"ir.actions.act_window_close"}


class TradeFinanceAmendmentOpen(models.Model):
    _inherit = "exim.trade.finance"

    def action_amend_dialog(self):
        self.ensure_one()
        self.check_access("read")
        if (self.company_id != self.env.company or
                self.env.company.sudo().exim_finance_user_id.id != self.env.uid or
                not self.env.user.has_group("account.group_account_invoice") or
                not self.env.user.has_group("exim_quote_review.group_exim_finance") or
                self.state != "issued"):
            raise AccessError(_("Only the assigned Finance reviewer can amend an issued file."))
        return {"type":"ir.actions.act_window","name":"Record Bank Amendment",
                "res_model":"exim.trade.finance.amendment",
                "views":[[self.env.ref("exim_trade_finance.amendment_form").id,"form"]],
                "target":"new","context":{"default_finance_id":self.id,"default_amount":self.amount,
                "default_expiry_date":self.expiry_date,"default_latest_shipment_date":self.latest_shipment_date}}
