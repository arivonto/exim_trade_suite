# EXIM Trade Suite Pack

**Know your margin before you approve the deal.**

Run Indonesian export and import operations in one role-based workspace on **self-hosted Odoo 20 Community**. By AIRIV.

![EXIM Trade Suite cover showing a real Export Margin Report with fictional demo figures](static/description/banner.png)

## Why EXIM

- **See who acts next.** Sales, Finance, Operations and Purchasing each see the work they own without rebuilding the process outside Odoo.
- **Know which margin is verified.** Compare quoted and actual export contribution, and trace the landed cost of stock sold on the import side.
- **Keep review separate from execution.** Approve quotations before handoff and validate CSV files before creating drafts. Drafts are not sent or confirmed by the import.

## Workflows at a glance

| Export | Import |
| --- | --- |
| Buyer inquiry → costing and quotation → Finance approval → shipment → invoice and payment | Supplier RFQ → purchase order → receipt → vendor bill → landed-cost and resale-margin review |

EXIM works with native Odoo sales, purchases, inventory and accounting. Buyer Portal and document sharing require explicit configuration.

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

Use the three demo logins displayed on the demo sign-in screen. Start in **Export Desk** with each role. The shared preview has fictional cases already staged at different points, so you can see each handoff without editing someone else's work.

1. **Sales:** Open **Buyer Inquiries** and read a fictional buyer request. In **Quotations**, open a draft and check the costing and next action. When Sales requests approval on a configured instance, Finance takes over.
2. **Finance:** Open **Finance Review** and look for the pending example. Compare seller cost and quoted margin before approval. After approval, Sales confirms the quotation and the shipment becomes Operations work.
3. **Operations:** Open **Shipments** and inspect the booked example. Check where dispatch and delivery are tracked. Return to Finance and open **Invoice & Payment** to see the final handoff.

Preview records may have moved since another visitor last used them. If a queue is empty, use the real screenshots below. This preview covers the core workflow; it is not a full copy of the downloadable Pack.

## What is included and what is not

- **Deployment:** Self-hosted Odoo 20 Community. Odoo Online is not supported by this package.
- **Pricing:** The add-ons are free, with no paid activation. Installation, migration and custom development are optional paid services.
- **Indonesia support:** Use IDR and recorded rates, and prepare Indonesian-language tax-support worksheets. There is no live exchange-rate feed and no automatic submission to Coretax or Indonesian Customs.

## Install in three steps

**Requires self-hosted Odoo 20 Community.** Odoo Online is not supported by this package.

1. Extract the ZIP. Add the directory containing the individual `exim_*` folders to Odoo’s `addons_path`, then restart Odoo and update the Apps list.
2. Install **EXIM Trade Suite Pack**. Odoo installs its dependencies automatically.
3. In a test database, set up company, currencies, journals, inventory and role assignments. Run one export and one import workflow before going live.

## See it work

Every screen below is an actual Odoo capture with fictional demo or QA data. The cover uses a crop of the real Export Margin Report. The interactive demo shows the core workflow; the Data Transfer screen is from the QA package.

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

## Dependencies

**Bundled EXIM add-ons.** This ZIP contains the Pack and **19 supporting EXIM add-ons**. The Pack declares **13 direct EXIM dependencies**; Odoo resolves the rest through them. Keep the included folders together and install only **EXIM Trade Suite Pack** from Apps.

**Standard Odoo 20 Community modules.** The bundle uses Accounting (`account`), Discuss (`mail`), Purchase–Inventory (`purchase_stock`), CRM–Sales (`sale_crm`), Sales (`sale_management`), Sales–Inventory (`sale_stock`), Landed Costs (`stock_landed_costs`) and the Web client (`web`). Odoo resolves their built-in dependencies as needed. Use a standard Community server with these modules available on its add-ons path. No Enterprise subscription, separate marketplace dependency or extra Python package is required to install EXIM.

## Technical specifications

| Item | Details |
| --- | --- |
| Deployment | Odoo 20 Community, self-hosted |
| Add-on | `exim_trade_suite_full` |
| Pack version | `20.0.0.1.12` |
| Publisher / licence | AIRIV / LGPL-3 |
| Price | Free |
| Languages | English workspace; Bahasa Indonesia for tax-support output |

No paid activation or external rate subscription is required. An optional developer contact can be configured in the EXIM workspace.

<!-- github-only -->

## Package and repository status

This README describes the **QA candidate `20.0.0.1.12`**. The QA ZIP includes 20 add-ons. Data Transfer is part of this QA package, not the tagged release or live demo. See the [QA verification notes](https://github.com/arivonto/exim_trade_suite/blob/qa/data-transfer-preflight/VERIFICATION.md).

The installable Pack is `exim_trade_suite_full/`. Other `exim_*` folders hold the supporting Odoo add-ons. Odoo uses the Pack’s own `static/description/index.html`; the root asset folder mirrors it for GitHub. Odoo Apps Store submission is on hold.

## Try the browser demo

[Open the EXIM Trade Suite demo](https://exim.airiv.id/web/login) and use the role guide above. The sign-in page lists the demo credentials. Do not enter real business data.

## Developer contact

**AIRIV** · [airiv.id](https://airiv.id) · [GitHub](https://github.com/arivonto) · [WhatsApp](https://wa.me/6287807081972)

[![Scan to contact AIRIV on WhatsApp](https://raw.githubusercontent.com/arivonto/exim_trade_suite/20.0/docs/assets/airiv-whatsapp-qr.png)](https://wa.me/6287807081972)

Developer assistance is optional. The GitHub contact QR is not part of the Odoo Apps Store description. The [editable logo](https://github.com/arivonto/exim_trade_suite/blob/qa/data-transfer-preflight/docs/assets/exim-trade-suite-logo.svg) is available in the QA repository.
