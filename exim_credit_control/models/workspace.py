from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.addons.exim_workspace_ui.models.workspace import block, btn

PAGE = "credit_control"
DETAIL = "credit_buyer"

class CreditWorkspace(models.AbstractModel):
    _inherit = "exim.workspace.ui"

    def _credit_allowed(self, roles):
        return roles["billing"] and self.env.company.sudo().exim_finance_user_id.id == self.env.uid

    def _credit_policies(self):
        return self.env["exim.credit.policy"].search([("company_id", "=", self.env.company.id)], limit=101)

    def _credit_pick(self, ident):
        if type(ident) is not int or ident < 1:
            raise AccessError(_("Select a buyer in the active company."))
        policy = self.env["exim.credit.policy"].search([("company_id", "=", self.env.company.id), ("id", "=", ident)], limit=1)
        if not policy:
            raise AccessError(_("Credit policy is unavailable in the active company."))
        return policy

    @api.model
    def get_screen(self, page="desk", ident=None, term="", payer=""):
        roles = self._roles()
        allowed = self._credit_allowed(roles)
        if page not in (PAGE, DETAIL):
            result = super().get_screen(page, ident, term, payer)
            if allowed:
                result["nav"].append({"key": PAGE, "label": "Credit Control"})
            if page in ("quote", "approval", "cost", "order") and type(ident) is int:
                record = self.env["sale.order"].search([("id", "=", ident), ("company_id", "=", self.env.company.id)], limit=1)
                if record:
                    policy = record._exim_credit_policy()
                    if policy:
                        try:
                            data = policy._exposure()
                            inc = policy._convert(record.amount_total, record.currency_id, fields.Date.context_today(policy)) if record.state in ("draft", "sent") else 0
                            status = policy._status(data, inc)
                        except UserError:
                            status = "Review recorded exchange rate"
                        result["side"].append(block("Buyer Credit Control", pill=status,
                            text="Credit is checked again at confirmation. Finance manages credit policy.",
                            actions=[btn("Open Credit Policy", "credit_open", True)] if allowed else []))
            return result
        if not allowed:
            raise AccessError(_("Assigned Finance reviewer with Billing access required."))
        base = super().get_screen("desk")
        base["nav"].append({"key": PAGE, "label": "Credit Control"})
        base.update(page=page, ident=ident, active=PAGE, title="Credit Control", subtitle="Buyer limits, receivables and committed orders.", actions=[], queue=[], queue_view=False, metrics=[], main=[], side=[], detail=True, ref="")
        if page == PAGE:
            domain = [("company_id", "=", self.env.company.id)]
            if term:
                domain.append(("partner_id.name", "ilike", str(term)[:80]))
            policies = self.env["exim.credit.policy"].search(domain, limit=61, order="partner_id,id")
            queue = []
            for policy in policies[:60]:
                try:
                    data = policy._exposure()
                    status = policy._status(data)
                except UserError:
                    status = "Review exchange rates"
                queue.append(dict(id=policy.id, target=DETAIL, ref=policy.partner_id.display_name,
                                  partner=policy.company_id.display_name, status=status, owner="Finance",
                                  next="View exposure", date=str(policy.write_date.date())))
            base.update(queue=queue, queue_view=True, detail=False, queue_party_label="Buyer / Company", actions=[btn("New Credit Policy", "credit_new")])
            if len(policies) > 60:
                base["subtitle"] += " Search to narrow the first 60 results."
            return base
        policy = self._credit_pick(ident)
        base["ref"] = policy.partner_id.display_name
        money = lambda n: self._amount(policy.currency_id.name, n)
        base["actions"] = [btn("Edit Credit Policy", "credit_edit"), btn("All Buyers", "screen:credit_control", True)]
        try:
            data = policy._exposure()
            status = policy._status(data)
            base["metrics"] = [["Credit Limit", money(policy.limit_amount), "Approved policy"],
                               ["Current Exposure", money(data["exposure"]), "Receivables + unbilled orders"],
                               ["Available Credit", money(data["remaining"]), status],
                               ["Overdue", money(data["overdue"]), "Past due receivables"]]
            base["main"].append(block("Exposure Breakdown", pairs=[
                ["Outstanding receivables", money(data["receivables"])], ["Confirmed, not yet invoiced", money(data["unbilled"])],
                ["Total credit exposure", money(data["exposure"])]], pill=status))
            base["main"].append(block("Receivables Aging", heads=["Days overdue", "Gross unsettled debit"],
                rows=[[bucket, money(value)] for bucket, value in data["aging"].items()],
                text="Gross aging excludes unapplied credits; current exposure uses net receivables."))
        except UserError as exc:
            base["main"].append(block("Review required", warning=str(exc)))
        base["side"] = [block("Policy", pairs=[["Buyer", policy.partner_id.display_name], ["Overdue hold", "Enabled" if policy.block_overdue else "Disabled"]], text=policy.reason),
                        block("Basis", text="Company currency, recorded rates, posted receivable residuals and uninvoiced committed order values. Missing rates or ambiguous allocation require review.")]
        return base

    @api.model
    def run_step(self, page, ident, key, data=None):
        if key not in ("credit_new", "credit_edit", "credit_open"):
            return super().run_step(page, ident, key, data)
        if not self._credit_allowed(self._roles()):
            raise AccessError(_("Assigned Finance reviewer required."))
        policy = self.env["exim.credit.policy"]
        if key == "credit_edit":
            policy = self._credit_pick(ident)
        elif key == "credit_open":
            order = self.env["sale.order"].search([("id", "=", ident), ("company_id", "=", self.env.company.id)], limit=1)
            if not order or not order._exim_credit_policy():
                raise AccessError(_("Credit policy is unavailable."))
            policy = self._credit_pick(order._exim_credit_policy().id)
        return self._overlay({"type": "ir.actions.act_window", "name": "Buyer Credit Policy", "res_model": "exim.credit.policy",
                              "views": [[self.env.ref("exim_credit_control.policy_form").id, "form"]],
                              "res_id": policy.id or False, "target": "new",
                              "context": {"default_company_id": self.env.company.id}})
