# Export Costing & Profitability (G16)

Native Odoo 20 Community workspace for Indonesia-focused export planning. Calculate an IDR quote basis with USD or IDR buyer prices, nine supported Incoterms, origin costs, chargeable freight or a manually referenced verified quote, insurance, destination assumptions, manually entered tax/fee estimates and advance cash exposure.

**Role boundaries:** Exim Sales can prepare a standalone what-if and attach a reconciled, estimated structured cost sheet to an accessible single-line draft quotation. Assigned Finance can calculate and review, but cannot attach or approve its own estimate via this calculator. The existing independent quote review workflow is unchanged. Operations remains responsible for actual shipment costs; Purchasing and Buyer are not granted access to this estimator.

FX uses a manual dated rate or recorded Odoo rates (no live market feed). Tax fields are planning assumptions, not official tariff determination, statutory return or payment. Cash advances are calculated separately from profitability. The customer-facing app contains no real supplier or PTBNI data; fictional example is explicitly labeled. Print / Save PDF prints the current estimate; it is not a posted accounting report.

Applying a sheet requires a native quotation quantity and untaxed amount match, matching Incoterm, evidence reference and dated FX, explicit replacement of existing sheet, and unchanged revision. It resets cost completion for normal Sales and Finance review; it never creates invoices or payments.

## Calculation limitations and assumptions

Seller packaging and export clearance use the default Incoterms 2020 allocation (export clearance is buyer-borne under EXW). Charges at the named carrier terminal require explicit contract review. The DDP destination duty/VAT and export-duty percentages require separately reviewed assessment bases; they are never inferred from cost of goods. Only non-recoverable taxes belong in modeled profit. Break-even treats overhead and fixed provider fees as fixed, with other costs scaling linearly; stepped freight capacity requires a separate scenario. The quotation unit must match the native line unit.

Target price rounds up to the displayed currency precision and holds the entered assessment bases fixed; recalculate whenever they change.
