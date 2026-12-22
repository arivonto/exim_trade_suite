# EXIM Trade Suite Pack

**Know your profit before you commit to the deal.**

Know your margin before you approve the deal.

Run Indonesian export and import operations in one role-based workspace on **self-hosted Odoo 20 Community**. By AIRIV.

![EXIM Trade Suite cover showing the actual Export Costing and Profitability workspace with fictional QA figures](static/description/banner.png)

## Why EXIM

- **See who acts next.** Sales, Finance, Operations and Purchasing each see the work they own without rebuilding the process outside Odoo.
- **Plan profit and working capital before approval.** Model IDR-first export costs, buyer/supplier deposits, offer price and break-even before attaching the draft cost basis to a quotation.
- **Know which margin is verified.** Compare quoted and actual export contribution, and trace the landed cost of stock sold on the import side.
- **Keep review separate from execution.** Approve quotations before handoff and validate CSV files before creating drafts. Drafts are not sent or confirmed by the import.

## Workflows at a glance

| Export | Import |
| --- | --- |
| Buyer inquiry then costing and quotation then Finance approval then shipment then invoice and payment | Supplier RFQ then purchase order then receipt then vendor bill then landed-cost and resale-margin review |

EXIM works with native Odoo sales, purchases, inventory and accounting. Buyer Portal and document sharing require explicit configuration.

## Export Costing & Profitability

Sales creates an IDR-first what-if estimate before a binding offer; assigned Finance independently reviews the saved cost basis. Enter a buyer price in USD or IDR, dated recorded/manual FX, quantities, origin costs, a sourced freight quotation or freight-rate basis, insurance, reviewed tax/duty assumptions, and payments. Select one of nine supported Incoterms. The calculator separately shows projected contribution, cash exposure, target offer and break-even.

| Fictional CIF example | Calculation |
| --- | ---: |
| Quantity × buyer price | 1,000 kg × USD 4.50 |
| Assumed FX | IDR 16,000 / USD |
| Contract revenue | IDR 72,000,000 |
| Seller costs | IDR 49,760,000 |
| Modeled profit / margin | IDR 22,240,000 / 30.89% |
| Target offer / kg at 20% target margin | USD 3.8837 |
| Supplier and buyer advances | IDR 21,250,000 / IDR 21,600,000 |
| Required advance incl. buffer / net cash exposure | IDR 23,375,000 / IDR 1,775,000 |

For a separate DDP scenario, the reviewed destination import-duty assessment base and VAT/GST assessment base are mandatory when the corresponding rate is nonzero. Only nonrecoverable tax costs should be included in the profit model. The target price holds entered duty bases and non-revenue-linked charges constant; break-even assumes entered non-fixed costs scale linearly. Recalculate stepwise container costs and changed assessment bases. This is a planning estimate, not a statutory clearance/tax return or realized financial statement.

![Actual R3 DDP example showing margin and cash exposure](static/description/export_profitability_screenshot.png)

![Actual R3 mobile CIF summary with fictional values](static/description/profitability_mobile_screenshot.png)

Print or save an estimate to PDF. Sales may apply the estimate to an accessible single-line draft quotation after native quantity, unit, currency, trade term, untaxed total and evidence match. Finance may calculate and review but cannot apply or bypass the existing independent approval. Buyer, Purchasing and Operations cannot alter the estimate. No invoices, shipments or payments are posted by the calculator.

## Worked example: who pays the duty?

On a fictional USD 25,000 export quote, changing who pays USD 1,250 in duty does not change the shipment's landed cost. It does change how much the seller keeps before other costs.

| On a USD 25,000 quote | Buyer pays duty | Seller pays duty |
| --- | ---: | ---: |
| Total landed cost | USD 13,950 | USD 13,950 |
| Costs borne by the seller | USD 13,325 | USD 14,575 |
| Quoted contribution | USD 11,675 | USD 10,425 |
| Quoted contribution margin | 46.7% | 41.7% |

The change cuts quoted contribution by USD 1,250 and sends an already approved quote back for Finance review. The figures come from a fictional QA case. The Finance screenshot below is a separate live product capture showing how EXIM compares quoted and actual contribution.

## Five-minute demo walkthrough

Use the role logins displayed on the demo sign-in screen. Five roles are available: Sales, Finance, Operations, Purchasing and Buyer (read-only). Start in **Export Desk** with each internal role; Buyer opens the dedicated read-only portal. The shared preview has fictional cases already staged at different points, so you can see each handoff without editing someone else's work.

1. **Sales:** Open **Buyer Inquiries** and read a fictional buyer request. In **Quotations**, open a draft and check the costing and next action. When Sales requests approval on a configured instance, Finance takes over.
2. **Finance:** Open **Finance Review** and look for the pending example. Compare seller cost and quoted margin before approval. After approval, Sales confirms the quotation and the shipment becomes Operations work.
3. **Operations:** Open **Shipments** and inspect the booked example. Check where dispatch and delivery are tracked. Return to Finance and open **Invoice & Payment** to see the final handoff.

Preview records may have moved since another visitor last used them. If a queue is empty, use the real screenshots below. The public preview is an earlier build and is not the exact downloadable Pack; the corrected costing examples and rules are shown in the R3 QA captures.

## What is included and what is not

- **Deployment:** Self-hosted Odoo 20 Community. Odoo Online is not supported by this package.
- **Pricing:** The add-ons are free, with no paid activation.
- **Indonesia support:** Use IDR and recorded rates, and prepare Indonesian-language tax-support worksheets. There is no live exchange-rate feed and no automatic submission to Coretax or Indonesian Customs.

## Install in three steps

**Requires self-hosted Odoo 20 Community.** Odoo Online is not supported by this package.

1. Extract the ZIP. Add the directory containing the individual `exim_*` folders to Odoo’s `addons_path`, then restart Odoo and update the Apps list.
2. Install **EXIM Trade Suite Pack**. Odoo installs its dependencies automatically.
3. In a test database, set up company, currencies, journals, inventory and role assignments. Run one export and one import workflow before going live.

## Existing installations: upgrade all EXIM add-ons together

**Back up the database and filestore first.** Replace the complete set of EXIM add-on directories while Odoo is stopped; do not update only the Pack from the previous release. Upgrade the previously installed EXIM modules together with the Pack using the Odoo CLI on a cloned database. The module dependencies install the new add-ons. Confirm all 26 EXIM modules are installed and test one export and import workflow before moving to production. Upgrading only the Pack from 20.0.0.1.13 failed in QA because an older dependency needed a database schema update; upgrading its entire installed EXIM set succeeded. The repository appendix includes the verified upgrade command.

## See it work

Every screen below is an actual Odoo capture with fictional demo or QA data. The cover uses a crop of the corrected Export Costing & Profitability summary. Some screenshots are cropped to focus on the relevant workspace; the displayed data is unchanged.

### Sales: see the next action

The Export Desk brings inquiry, quotation and approval work into one queue, with an owner and next step for each case.

![Sales Export Desk work queue showing current stage, owner and next action](static/description/export_desk_screenshot.png)

### Finance: verify actual contribution

Export Margin separates orders with verified costs from orders still pending. Totals compare like currencies and the same verified orders.

![Export Margin Report showing quoted contribution, actual contribution and variance](static/description/export_margin_screenshot.png)

### Operations: follow the shipment

Use the shipment workspace for the outbound handoff and shipment milestones without losing the connection to the export order.

![EXIM shipment workspace in Odoo](static/description/shipments_screenshot.png)

### Purchasing: work a real draft RFQ

Import Desk tracks incoming work from supplier RFQ through receipt and vendor-bill handoff. The example below is a QA draft that was not sent.

![Import Desk showing a fictional supplier RFQ in the work queue](static/description/import_desk_screenshot.png)

### Finance: trace profit on stock already sold

Import Resale Margin compares posted sales with the landed costs allocated to sold units, without treating remaining stock as sold.

![Import Resale Margin report showing traced quantity and contribution](static/description/import_resale_screenshot.png)

### Data Transfer: validate a file before creating drafts

CSV import supports draft buyer inquiries and supplier RFQs. Operational exports follow role and active company. No import approves, posts or sends a transaction.

![Purchasing Data Transfer workspace with CSV templates and draft import controls](static/description/data_transfer_screenshot.png)

### Finance: review credit exposure before confirming orders

Credit Control shows the assigned Finance reviewer a company-currency buyer limit, posted receivables, overdue aging and uninvoiced confirmed orders. Optional overdue holds and configured credit limits are checked again at order confirmation and credit-increasing order amendments. Invoice allocation and quantity discrepancies are checked conservatively; recorded currency rates only. No automatic lending, debt collection, credit bureau or regulatory integration.

![Credit Control, actual fictional demo screenshot](static/description/credit_control_screenshot.png)

### Finance: manage letters of credit and domestic SKBDN

Trade Finance keeps import and export documentary credits linked to native purchase or sales orders. The assigned Finance reviewer records internal approval, bank-issued reference and dates, document evidence and review, partial drawings, amendments and dated bank charges. The workspace shows face value, utilized and available amount and approaching expiry; individual instruments retain their own currencies. The native invoice or bill links help Finance reconcile without posting duplicate journal entries or making an additional automatic margin deduction.

![Trade Finance export LC file with partial utilization (fictional QA data)](static/description/trade_finance_screenshot.png)

![Trade documentary checklist, partial drawing and bank fee in IDR](static/description/trade_finance_fees_screenshot.png)

![Import LC file linked to native purchase order](static/description/import_lc_screenshot.png)

A worked fictional example: an LC for USD 10,000 with a confirmed USD 4,000 drawing has USD 6,000 unutilized. A separate USD 125 bank fee at an Odoo-recorded rate of IDR 16,000 per USD represents IDR 2,000,000. This charge does not reduce the LC face value and must not be counted twice in margin reporting. Where a posted bank bill is linked, the eligible expense-only bill cap includes tax.

This is an internal register, not a bank interface, SWIFT service, automatic payment or certified UCP 600 / SKBDN compliance engine. Bank-issued terms, document acceptance, settlement and accounting treatment must be confirmed against the actual bank documents and native accounting records.

### Finance and Purchasing: estimate Indonesian customs and tariff exposure

The Customs & Tariff workspace uses approved, effective-dated BTKI classification and NDPBM reference records with source provenance, a documented origin for preferential treatment, and an immutable reviewed estimate. Customs CIF and import duties are calculated in IDR from the reviewed transaction inputs; separate PPN, PPnBM and PPh 22 parameters keep cash requirements distinct from potentially recoverable taxes and management landed-cost estimates. A like-for-like comparison of approved supplier cases shows estimated cost per unit. Where native validated landed valuation can be attributed unambiguously, Finance sees the variance; otherwise the actual stays pending.

![Actual G13 customs estimate with fictional reviewed tariff and FX assumptions](static/description/customs_tariff_screenshot.png)

Fictional standard ad valorem scenario: CIF USD 10,000 × IDR 16,000 = IDR 160,000,000; illustrative duty at 5% = IDR 8,000,000. A reviewer-selected exact 11/12 VAT basis yields IDR 154,000,000 × fictional 12% = IDR 18,480,000; fictional PPh 22 at 2% of import value = IDR 3,360,000. Gross cash IDR 189,840,000; subtracting the explicitly recoverable IDR 21,840,000 gives IDR 168,000,000 management net estimate. This is not a statutory-rate recommendation.

The Indonesian-language worksheet is a supporting simulation, not a PIB, tax payment form, approved tariff ruling or automatic filing. No official rate database, automatic tariff feed or statutory tax entitlement is implied. The user must supply and review current legal parameters, evidence and effective fiscal rate. Unsupported special regimes, specific duties and unclear accounting allocation require human review.

### Operations and Finance: plan and review advanced freight

Advanced Freight extends the existing Freight Desk to sea FCL/LCL/bulk, air and road. Record sourced locations, route legs and timestamps, vessel/voyage references and cargo measurements. Container check digits are validated for format, not ownership; configured container CBM/payload and nominal TEU help capacity planning. Air uses the greater of actual gross weight and the documented volumetric basis. Calendar free-time estimates use recorded events and configured rates. Choose either the linked Freight Desk cost source or separately recorded freight charges to avoid counting both. Assigned Finance reviews documented estimate-versus-actual cost and the completed native transfer.

![Actual G14 FCL freight review with fictional carrier and container data](static/description/advanced_freight_screenshot.png)

![Actual air freight chargeable-weight comparison](static/description/advanced_air_screenshot.png)

In a fictional example, 6 CBM / 3,000 kg sea cargo, USD 1,300 estimate versus USD 1,700 recorded actual cost produces USD 400 variance. A separate USD 400 configured free-time estimate is not added a second time. For 2 CBM air cargo with gross 200 kg, a documented divisor of 6,000 cm³/kg produces 333.33 chargeable kg and a USD 2,000 quote at USD 6/kg.

This add-on is an internal trader workflow, not a licensed forwarder/broker service, automatic carrier booking, live marine tracking or billing integration. Reviewed shipment dates can be shown to an explicitly authorized buyer through the existing Buyer Portal; no public container or B/L search or internal cost disclosure. The source-attributed location registry is user-maintained, not a bundled official UN/LOCODE database.

### Operations and assigned Finance: use the Trade Control Tower

A role-scoped situation board connects native stock quantities, transfer schedules, shipment documents and operator-recorded freight milestones. Operations sees inbound and outbound receipts/deliveries, overdue transfer and evidence alerts, freight stages, available stock by warehouse, and the native shipment queue. Assigned Finance sees its quotation and freight reviews and relevant order bottlenecks, without broader stock or Operations evidence access. The source links drill into existing authorized records.

![Actual Control Tower workspace with fictional QA stock and shipment records](static/description/control_tower_screenshot.png)

![Actual assigned-Finance Control Tower with review queues](static/description/control_tower_finance_screenshot.png)

Choose a warehouse, inbound or outbound direction and scheduled date range; search stock by product or SKU. Refresh explicitly or enable the optional 45-second refresh while the tab is visible. Motion can be switched off; status colors and text convey the same information. The recorded Odoo database snapshot is not live marine or GPS tracking. Quantities are never aggregated across different products or units. Bounded detail scans and unavailable data are labeled. No external tracking subscriptions, auto-notifications or new permissions.

### Buyer: private shared order tracking

The read-only Buyer Portal shows only explicitly shared orders, recorded shipment status and reviewed PDFs. Customers have an independent scope and cannot see internal costs. Sharing and public support contacts must be configured explicitly; revocation blocks the released access.

![Actual Buyer Portal overview with one fictional shared order](static/description/buyer_portal_screenshot.png)

## Dependencies

**Bundled EXIM add-ons.** This ZIP contains the Pack and **25 supporting EXIM add-ons**. The Pack declares **19 direct EXIM dependencies**; Odoo resolves the rest through them. Keep the included folders together and install only **EXIM Trade Suite Pack** from Apps.

**Standard Odoo 20 Community modules.** The bundle uses Accounting (`account`), Discuss (`mail`), Portal (`portal`), Inventory (`stock`), Purchase–Inventory (`purchase_stock`), CRM–Sales (`sale_crm`), Sales (`sale_management`), Sales–Inventory (`sale_stock`), Landed Costs (`stock_landed_costs`) and the Web client (`web`). Odoo resolves their built-in dependencies as needed. Use a standard Community server with these modules available on its add-ons path. No Enterprise subscription, separate marketplace dependency or extra Python package is required to install EXIM.

## Technical specifications

| Item | Details |
| --- | --- |
| Deployment | Odoo 20 Community, self-hosted |
| Add-on | `exim_trade_suite_full` |
| Pack version | `20.0.0.1.20` |
| Publisher / licence | AIRIV / LGPL-3 |
| Price | Free |
| Languages | English workspace; Bahasa Indonesia for tax-support output |

No paid activation or external rate subscription is required. An optional developer contact can be configured in the EXIM workspace.

<!-- github-only -->

## Package and repository status

This README describes **release `20.0.0.1.20`** on the GitHub 20.0 branch for Odoo 20 Community. The ZIP includes 26 add-ons, including Credit Control, Trade Finance, Customs & Tariff, Advanced Freight, Trade Control Tower and Export Costing & Profitability. The interactive demo is a separate, earlier .19 build; it does not yet contain the reviewed .20 formula corrections.

The public Odoo Apps listing may still serve the earlier verified 20.0.0.1.13 build: [Odoo Apps download](https://apps.odoo.com/apps/modules/20.0/exim_trade_suite_full). GitHub release does not imply an Odoo Apps scan or storefront update.

The installable Pack is `exim_trade_suite_full/`. Other `exim_*` folders hold the supporting Odoo add-ons. Odoo uses the Pack’s own `static/description/index.html`; the root asset folder mirrors it for GitHub.

## Upgrade command for existing 20.0.0.1.13 installations

After backup and replacing the complete set of EXIM folders, stop the running Odoo process and execute the following on a test clone. Substitute your own executable path, config file and database name. This comma-separated list is the 20 EXIM modules from release .13; the Pack installs the six new add-ons. For subsequent versions, use the full set of EXIM modules installed in that database, including Pack. Restart the server after the CLI succeeds, review logs, confirm versions and complete business acceptance tests.

```sh
EXIM_MODULES="exim_approver_coverage,exim_buyer_crm,exim_buyer_intake,exim_buyer_portal,exim_coretax_readiness,exim_customs_readiness,exim_data_transfer,exim_export_margin,exim_export_operations,exim_export_order,exim_export_suite,exim_freight_desk,exim_idr_exchange,exim_import_desk,exim_import_resale_margin,exim_quote_review,exim_structured_costing,exim_trade_documents,exim_trade_suite_full,exim_workspace_ui"
odoo-bin -c /path/to/odoo.conf -d your_test_database \
  -u "$EXIM_MODULES" --stop-after-init
```

Do not remove or uninstall modules as an upgrade method. If an undefined-column error occurs, stop, restore from the pre-upgrade backup if necessary, and retry the complete documented upgrade on a clone rather than editing database columns manually.

## Verification

See [VERIFICATION.md](https://github.com/arivonto/exim_trade_suite/blob/20.0/VERIFICATION.md) for the tested release checkpoint and scope. The full corrected R1 clean-install suite passed 106 tests; R3 added five restored workspace regressions (7 focused tests passed) and three G16 scenarios passed on the upgraded database. Independent costing checks covered 720 deterministic randomized examples. Actual product screenshots and local-only artwork were updated after the functional audit; final package validation does not imply Odoo marketplace approval.

## Try the browser demo

[Open the EXIM Trade Suite demo](https://exim.airiv.id/web/login) and use the role guide above. The sign-in page lists the demo credentials. Do not enter real business data.

## Developer contact

**AIRIV** · [airiv.id](https://airiv.id) · [GitHub](https://github.com/arivonto) · [WhatsApp](https://wa.me/6287807081972)

[![Scan to contact AIRIV on WhatsApp](https://raw.githubusercontent.com/arivonto/exim_trade_suite/20.0/docs/assets/airiv-whatsapp-qr.png)](https://wa.me/6287807081972)

Optional paid services include installation, migration and custom development. The GitHub contact QR is not part of the Odoo Apps Store description. The [editable logo](https://github.com/arivonto/exim_trade_suite/blob/20.0/docs/assets/exim-trade-suite-logo.svg) is available in this repository.
