# Exim Quote Review prototype

Odoo 20 Community only. Isolated/demo use. No production deployment. This vertical slice uses native quotations and creates an internal Finance activity plus an immutable-at-request quotation cost snapshot. This prototype does not confirm an order, block all alternative Sales confirmation routes, approve a quotation, or execute shipment/invoice/payment. Costs are entered in quotation currency excluding taxes, no automated currency conversion or freight service. Test outside existing company datasets.

## Install in a throwaway database

1. Add the directory containing `exim_quote_review` to the sandbox add-ons path. Activate the addon in a fresh Odoo 20 Community database; or use `-i exim_quote_review`. Add demo data only in a throwaway database (technical XMLID `exim_quote_review.demo_quote`).
2. In Settings, create or select a dedicated internal Finance user for the quote's company. Assign the group **Exim Finance Reviewer**. Open that company under Settings and select the user in **Exim Finance reviewer**. A valid internal user with access to that company is required; the module sets no reviewer by default and creates no users from demo data. For disposable test fixtures use a synthetic email or no email.
3. Use Sales → Quotations → open a native quotation. The optional synthetic example is **EXQ-2026-0042**. For a manually created quotation, complete **Exim Cost Inputs**, confirm seller costs, and save.
4. Click **Quote Review**. For the USD demo verify selling price 25,000, seller cost 14,575, contribution 10,425, margin 41.7%. Click **Request Approval**. The UI should show **Pending Finance review** / **Request Sent**; log in as the nominated Finance account, or verify in the sandbox with the native activity model. There should be exactly one activity of type **Exim Finance Review** on that quotation; a repeated request returns the original pending state and does not recreate the activity.
5. The Finance activity is a review handoff, not approval. The prototype stops at that handoff.

Tests: run Odoo in a disposable database with `-i exim_quote_review --test-enable --test-tags /exim_quote_review --stop-after-init` and your sandbox's database settings. Run the browser flow separately; tests of server behavior do not establish UI behavior or visual parity.
