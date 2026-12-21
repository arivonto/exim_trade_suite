# EXIM Trade Suite Pack

![EXIM Trade Suite banner with the new X mark and real Finance workspace](static/description/banner.png)

**An integrated export and import workspace by AIRIV for Indonesian trading companies on self-hosted Odoo 20 Community.**

## Core capabilities

- **Export:** Follow buyer inquiry, qualification, quotation and costing through Finance approval, shipment, invoicing and payment.
- **Import:** Prepare supplier RFQs and track purchase orders, inbound receipts, vendor bills and traceable landed costs.
- **Indonesia support:** Use IDR supplier flows and recorded Odoo rates. A manually supplied KMK rate supports Indonesian fiscal working papers. There is no live rate feed or automatic statutory filing.
- **Controlled access:** Sales, Finance, Operations and Purchasing have distinct views. Buyer Portal and document sharing require explicit setup.

## Workflow and architecture

EXIM provides role-specific workspaces, approval controls and reports around native Odoo sales, purchases, stock movements and accounting. One Pack installs the supporting add-ons and their standard Community dependencies. The Pack itself is the installer; the individual dependencies define the workflow.

## Screenshots
The screenshots below are from the public demo and use fictional data. The demo shows the refreshed visual identity; the original tagged ZIP has not been rebuilt.

### Export Desk

![Sales Export Desk showing who acts next](static/description/export_desk_screenshot.png)

### Shipments

![Operations workspace showing outbound shipment milestones](static/description/shipments_screenshot.png)




### Export Margin

![Finance Export Margin Report separating verified and pending margins](static/description/export_margin_screenshot.png)

### Import Resale Margin

![Finance Import Resale Margin with stock-traced revenue, cost and contribution](static/description/import_resale_screenshot.png)

## Dependencies

**Bundled EXIM add-ons.** This ZIP contains the Pack and **18 supporting EXIM add-ons**. The Pack declares **12 direct EXIM dependencies**; Odoo resolves the rest through them. Keep the included folders together and install only **EXIM Trade Suite Pack** from Apps.

**Standard Odoo 20 Community modules.** The bundle uses Accounting (`account`), Discuss (`mail`), Purchase–Inventory (`purchase_stock`), CRM–Sales (`sale_crm`), Sales (`sale_management`), Sales–Inventory (`sale_stock`), Landed Costs (`stock_landed_costs`) and the Web client (`web`). Odoo resolves their built-in dependencies as needed. Use a standard Community server with these modules available on its add-ons path. No Enterprise subscription, separate marketplace dependency or extra Python package is required to install EXIM.

## Technical specifications

| Item | Details |
| --- | --- |
| Deployment | Odoo 20 Community, self-hosted |
| Technical name | `exim_trade_suite_full` |
| Pack version | `20.0.0.1.3` |
| Publisher / licence | AIRIV / LGPL-3 |
| Languages | English workspace; Bahasa Indonesia for tax-support output |

## Installation and configuration

1. Extract the ZIP. Add the directory that directly contains the individual `exim_*` folders to Odoo’s `addons_path`, then restart Odoo and update the Apps list.
2. Install **EXIM Trade Suite Pack**. Odoo resolves the dependencies.
3. On a separate test database, configure company, currencies, stock, journals and permissions. Verify a full export and import flow before going live.

Operational margin reports and tax-support worksheets are for review. They do not submit to Coretax or file customs declarations. No paid activation or external rate subscription is required. An optional developer contact can be configured in the workspace.

<!-- github-only -->

## Package and repository status

This README describes the **GitHub release `20.0.0.1.3`**. The [tagged ZIP and checksum](https://github.com/arivonto/exim_trade_suite/releases/tag/v20.0.0.1.3) include 19 add-ons. Data Transfer is only on the [QA branch](https://github.com/arivonto/exim_trade_suite/tree/qa/data-transfer-preflight).

The installable Pack is `exim_trade_suite_full/`. Other `exim_*` folders hold the supporting Odoo add-ons. Odoo uses the Pack’s own `static/description/index.html`; the root asset folder mirrors it for GitHub. Odoo Apps Store submission is on hold.

## Developer contact

**AIRIV** · [airiv.id](https://airiv.id) · [GitHub](https://github.com/arivonto) · [WhatsApp](https://wa.me/6287807081972)

[![Scan to contact AIRIV on WhatsApp](https://raw.githubusercontent.com/arivonto/exim_trade_suite/20.0/docs/assets/airiv-whatsapp-qr.png)](https://wa.me/6287807081972)

Developer assistance is optional. The GitHub contact QR is not part of the Odoo Apps Store description. The [editable logo](https://github.com/arivonto/exim_trade_suite/blob/20.0/docs/assets/exim-trade-suite-logo.svg) is available in this repository.
