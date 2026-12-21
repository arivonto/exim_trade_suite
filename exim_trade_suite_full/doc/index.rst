EXIM Trade Suite Pack
=====================

Environment
-----------
Self-hosted Odoo 20 Community. All bundled custom add-on directories belong on the
same custom add-ons path. Refresh the Apps list, then install EXIM Trade Suite Pack.
No Enterprise subscription, activation code, or external exchange subscription is required.

Indonesian deployment
---------------------
Set company currency and accounting localization before the first posting. For a
local supplier, activate IDR and select it explicitly on the RFQ. Larger foreign
currency transactions may use the supplier currency; posted company-currency
values remain the basis for actual contribution.

Use IDR Exchange for an estimate based on the dated Odoo currency rate, or select
the separate KMK option to print an Indonesian supporting worksheet from a manually
checked effective rate. No statutory tax, customs, or Coretax submission is performed.

Read-only Buyer Portal
----------------------
Enabling the pack does not create external logins or automatically share a case.
Use a dedicated buyer-only identity and share the specific case plus reviewed PDF
revisions deliberately. Verify HTTPS and access policy on the customer instance.

Troubleshooting
---------------
If an import resale is Pending, confirm the traced receipt lot, posted vendor
bill, validated landed-cost allocation, delivered quantity and posted customer
invoice. Merged lots, unmatched allocations, returns and credit notes may be
flagged for review rather than reported as verified margin.

CSV data handoff
----------------
Use Data Transfer for validated draft buyer inquiries and import RFQs, and authorized
trade order summary exports. Accounting records, approvals, filings and buyer access
are outside the CSV import scope.
