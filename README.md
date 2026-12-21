# EXIM Trade Suite

[![Odoo Community 20.0](https://img.shields.io/badge/Odoo-20.0%20Community-714B67)](https://www.odoo.com/documentation/20.0/)
[![License LGPL--3](https://img.shields.io/badge/License-LGPL--3-26734d)](LICENSE)
[![Publisher AIRIV](https://img.shields.io/badge/Publisher-AIRIV-22324c)](https://airiv.id)

**Free software by AIRIV for Indonesian trading companies running self-hosted Odoo 20 Community.** English operational UI; Indonesian tax-support output.

## What it covers

| Workflow | Included |
| --- | --- |
| Export operations | Buyer inquiries, costing, Finance approval, quotations, shipments, trade documents, freight and customs readiness, invoice/payment and export margin reporting. |
| Import operations | Draft RFQs, purchase orders, inbound receipts, vendor bills, and traced landed costs and resale margin. |
| Data Transfer | UTF-8 CSV templates and preview for draft buyer inquiries and import RFQs. Role- and company-scoped operational CSV exports. |
| Indonesia support | IDR supplier currency, recorded FX conversion, and Indonesian tax-support worksheets. No live FX feed or statutory submission. |
| Roles | Sales, Finance, Operations, and Purchasing. Buyer Portal accounts and document sharing are off by default and require explicit access setup. |

## Install

1. Extract the verified release ZIP into a custom add-ons directory on an Odoo 20 Community server. Each add-on has its own `__manifest__.py`.
2. Include the directory in `addons_path`, update the Apps list, and install **EXIM Trade Suite Pack** (`exim_trade_suite_full`). It installs the EXIM dependencies; their storefront categories are hidden so the Pack can be the sole listing.
3. Review company, currency, chart, journals, roles and workflow configuration before entering live transactions. Test installation and upgrades in a separate database with demo data disabled.

## Data Transfer

In the EXIM workspace, open **Data Transfer**. Download the format-specific CSV template, enter the references of existing buyers, suppliers and products, then **Validate File** and explicitly select **Create Drafts**. The workbook does not verify or qualify inquiries, confirm or send RFQs, approve exports, submit taxes, or post invoices or payments. Validate at most 200 rows per file. Imports are disabled wherever the administrator configures `exim_data_transfer.import_disabled`.

The export files are operational summaries, not re-import templates. Use Odoo's [native data import and export](https://www.odoo.com/documentation/20.0/applications/essentials/export_import_data.html) for other records that your role is already authorized to handle.

## Repository layout

- `exim_*/`: individual add-ons, native models, security, views and tests.
- `exim_trade_suite_full/static/description/`: canonical English store artwork, screenshot and feature description.
- `scripts/`: repository-only packaging and validation, excluded from the add-on ZIP.

## License and support

See [LGPL-3](LICENSE) and [GPL-3](COPYING). AIRIV support contacts are configurable in the workspace. A WhatsApp QR is generated locally; opening the contact is optional and does not enable or disable software features. No license activation or paid upgrade is required.

## Quality gate and publication

Static validation and Odoo runtime tests are separate. A badge is not Odoo approval. Use the verified ZIP and checksum from the accompanying release. Odoo Apps submission is intentionally on hold; references and test evidence do not represent a marketplace listing or endorsement.
