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

Buyer credit control
--------------------
Assign a Finance reviewer with Billing rights. In the EXIM Credit Control page,
create a commercial-buyer policy, limit in company currency, optional overdue hold
and a documented reason. Buyer detail shows posted residuals, aging, unbilled
confirmed orders and available credit. When the limit is exceeded or a configured
overdue hold applies, order confirmation is blocked. Finance must resolve the
policy or source transaction; regular quote approval is still required.
Missing recorded FX and ambiguous linked invoice allocations need review.

Credit-increasing amendments are rechecked; direct order state writes are also
covered. The commitment is the larger of net monetary remainder or the
remaining ordered quantity value less eligible posted advances. Missing or
future-only FX and ambiguous reversal allocation require Finance review.

Trade Control Tower
-------------------
Open the Control Tower from the Operations or assigned Finance workspace. The
active company and the user's native access rules always scope the view. Select
a warehouse and direction or scheduled date range; select Refresh Data. Stock
quantities are current, not historical, and are shown per product and UoM. When
there are multiple warehouses, select one before examining stock. The optional
auto-refresh runs only with the dashboard active and tab visible, every 45
seconds. Motion is independent of data refresh; turn it off for a static view.

A red exception indicates an overdue recorded schedule or required document.
Missing dates and unavailable data are not assumed to be overdue. Use the
record reference to open its source; correct the source in the applicable
workflow rather than modifying a dashboard number. Detailed scans are bounded
and marked if truncated. Finance does not receive Operations stock or private
shipment documents. Recorded freight milestones are not satellite tracking.
No carrier connection, new external service, or automated data writes.


Pre-quotation export profitability
----------------------------------
Sales opens Export Costing & Profitability, selects the quantity, buyer price,
USD or IDR quote currency, dated FX reference, relevant Incoterm and cost
evidence. Complete the five sections and calculate. The seller allocation,
modeled contribution, price target, working-capital exposure and break-even
are estimates; they are not posted journal items. Use separate reviewed
assessment bases for modeled export duty and DDP destination duty/VAT,
and include only nonrecoverable taxes in profit. Container/freight costs may
be stepwise; rerun the scenario when quantities or assessed values change.

If the estimate is attached to a single-line draft quotation, match the actual
native unit, quantity, currency, price and term, provide evidence and confirm
replacement of existing structured costs. Finance reviews independently through
the normal review process; the calculator posts nothing. Print / Save PDF
creates a workpaper, not an invoice or tax filing.

Upgrade from 20.0.0.1.13
----------------------
Back up the database and filestore, then stop Odoo and replace all bundled EXIM
directories in a clone. Upgrade the entire set of installed EXIM add-ons with the
Pack using the CLI command in the repository README. Installing the Pack on a
fresh Odoo instance automatically resolves its dependencies, but clicking
Upgrade on only the existing Pack is not a supported migration path. An
undefined-column error in the Pack-only scenario requires the documented
complete upgrade, not manual SQL column edits. Verify the 26 installed versions
and test both trade flows before production. No changes to native Odoo code are
required.

Trade finance, customs and advanced freight
-------------------------------------------
Trade Finance records LC/SKBDN evidence, dates, drawings and bank fees; it
does not communicate with a bank or independently post payments. Customs &
Tariff requires reviewed effective-dated references and user-confirmed tax
parameters, not live government feeds or filings. Advanced Freight supports
recorded sea, air and road movements, capacity and gross/volumetric weight,
estimate-versus-actual review and manually recorded milestones, not live
carrier booking or tracking.
