# EXIM Trade Suite Pack

**An integrated export and import workspace by AIRIV for Indonesian trading companies on self-hosted Odoo 20 Community.**

![EXIM Trade Suite by AIRIV: export, import and finance](static/description/banner.png)

## Core capabilities

- **Export:** Follow buyer inquiry, qualification, quotation and costing through Finance approval, shipment, invoicing and payment.
- **Import:** Prepare supplier RFQs and track purchase orders, inbound receipts, vendor bills and traceable landed costs.
- **Indonesia support:** Use IDR supplier flows and recorded Odoo rates. A manually supplied KMK rate supports Indonesian fiscal working papers. There is no live rate feed or automatic statutory filing.
- **Controlled access:** Sales, Finance, Operations and Purchasing have distinct views. Buyer Portal and document sharing require explicit setup.

## Workflow and architecture

EXIM provides role-specific workspaces, approval controls and reports around native Odoo sales, purchases, stock movements and accounting. One Pack installs the supporting add-ons and their standard Community dependencies. The Pack itself is the installer; the individual dependencies define the workflow.

## Screenshots

The screens below are real Odoo workspace captures using fictional demo or QA data.

### Export Desk

![Sales Export Desk with workflow queue and the next action for each case](static/description/export_desk_screenshot.png)

### Shipment workspace

![Operations shipment workspace showing the shipment queue and workflow stages](static/description/shipments_screenshot.png)

### Export Margin

![Finance Export Margin Report separating verified and pending margins](static/description/export_margin_screenshot.png)

### Import Desk

![Purchasing Import Desk for supplier requests and inbound cases](static/description/import_desk_screenshot.png)

### Import Resale Margin

![Finance Import Resale Margin with stock-traced revenue, cost and contribution](static/description/import_resale_screenshot.png)

### Data Transfer

![QA Data Transfer workspace with CSV templates, draft imports and summary exports](static/description/data_transfer_screenshot.png)

Download UTF-8 templates, validate the file, then explicitly create draft buyer inquiries or supplier RFQs. Operational CSV downloads follow role and company access. Imports do not send, approve, invoice, pay or file transactions.

## Technical specifications

| Item | Details |
| --- | --- |
| Deployment | Odoo 20 Community, self-hosted |
| Technical name | `exim_trade_suite_full` |
| Publisher / licence | AIRIV / LGPL-3 |
| Languages | English workspace; Bahasa Indonesia for tax-support output |

## Installation and configuration

1. Extract all add-on directories into a configured custom `addons_path`. Restart Odoo and update the Apps list.
2. Install **EXIM Trade Suite Pack**. Odoo resolves the dependencies.
3. On a separate test database, configure company, currencies, stock, journals and permissions. Verify a full export and import flow before going live.

Operational margin reports and tax-support worksheets are for review. They do not submit to Coretax or file customs declarations. No paid activation or external rate subscription is required. An optional developer contact can be configured in the workspace.
