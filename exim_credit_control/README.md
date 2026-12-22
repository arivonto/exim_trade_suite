# EXIM Credit Control (staging)
Independently authored LGPL-3 add-on for EXIM Trade Suite Pack on Odoo 20 Community.

## Finance workflow
1. Assign the company Finance reviewer and Billing role.
2. Open EXIM → Credit Control → New Credit Policy.
3. Select commercial buyer, enter company-currency limit and documented reason. Enable overdue hold if desired.
4. Open the buyer row to see booked receivable residual, overdue amount, uninvoiced confirmed order value, total exposure and available credit.
5. Sales sees a status on the quote sidebar. Order confirmation recalculates the exposure; existing EXIM quote approval is still mandatory. Finance can review policy, not silently bypass it.
6. Edit a limit with a reason. No external message, payment posting or credit bureau integration is initiated.

The policy is opt-in; a buyer without a configured policy follows existing workflow. Company-currency values comprise net posted receivable residuals (including legitimate credit balance; aggregate receivables are floored at zero, so unapplied net advances do not release capacity against uninvoiced orders), the greater of a monetary remainder or the value of genuinely unbilled quantities net of eligible posted advances, and effective recorded Odoo exchange rates for uninvoiced orders. Missing FX (including future-only rates), ambiguous invoice allocations or missing sales links on reversals block covered confirmation. Linked refunds increase monetary commitment until the underlying order is corrected or rebilled. Confirmed orders include existing non-EXIM sales for the same commercial buyer/company. Draft invoices are not counted separately. Overdue hold considers positive overdue residuals. Validate your company's credit policy and accounting edge cases; this is internal credit control, not a bank credit underwriting or statutory report.

Credit-increasing changes on confirmed orders (including direct state changes and new order lines) are checked again. Reductions and cancellation remain possible. Native policy reads and writes are restricted to the assigned Finance reviewer with Billing access in the active company. Existing policy rows serialize controlled confirmations. Policy changes take effect for subsequent transactions; validate unusual credits and manual accounting allocations before production.
