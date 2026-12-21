# EXIM Trade Suite

[![Odoo Community 20.0](https://img.shields.io/badge/Odoo-20.0%20Community-714B67)](https://www.odoo.com/documentation/20.0/)
[![License LGPL--3](https://img.shields.io/badge/License-LGPL--3-26734d)](LICENSE)
[![Publisher AIRIV](https://img.shields.io/badge/Publisher-AIRIV-22324c)](https://airiv.id)

**An integrated export and import workspace by AIRIV for Indonesian trading companies.** EXIM runs on self-hosted Odoo 20 Community, with an English operational UI and Indonesian tax-support output.

[Try the interactive demo](https://exim.airiv.id/web/login) · [Developer contact](#developer-contact)

The demo uses fictional data and displays shared test credentials at sign-in. Use it to explore the workflow, not to store business data. The demo is separate from the downloadable release.

## Workflows

| Area | Workflow |
| --- | --- |
| Export | Buyer inquiry → qualification → quotation and costing → Finance approval → shipment → invoicing and payment. Freight, trade documents, customs readiness and margin reporting support the handoffs. |
| Import | Draft supplier RFQ → purchase order → inbound receipt → vendor bill. Landed-cost and resale-margin reporting show the cost attributable to stock sold. |
| Indonesia support | IDR supplier flows, recorded Odoo exchange rates, dated fiscal-rate references and Indonesian tax-support worksheets. No live rate feed or statutory submission. |
| Access | Sales, Finance, Operations and Purchasing work in role-specific views. Buyer Portal access and document sharing require explicit setup. |

The workspace organizes the steps and handoffs; it does not replace native Odoo orders, stock movements, invoices or payments.

## Technical specifications

| Item | Details |
| --- | --- |
| Deployment | Odoo 20.0 Community, self-hosted |
| Installable entry point | **EXIM Trade Suite Pack** (`exim_trade_suite_full`) |
| Pack version | `20.0.0.1.3`; 19 EXIM add-ons with declared dependencies |
| License | LGPL-3; see [LICENSE](LICENSE) and [COPYING](COPYING) |
| Publisher | AIRIV |

## Install and configure

1. Download the add-on ZIP and checksum from [GitHub Releases](https://github.com/arivonto/exim_trade_suite/releases/tag/v20.0.0.1.3). Verify the checksum, then extract the ZIP to a custom add-ons directory. The directory added to `addons_path` must directly contain the `exim_*` folders, each with its own `__manifest__.py`.
2. Restart Odoo, enable developer mode to update the Apps list, and install **EXIM Trade Suite Pack**. Odoo installs the declared dependencies; do not install each helper module manually.
3. In a separate database with demo data disabled, configure the company, user roles, accounting journals, stock settings, currencies and approval rules. Verify a full export and import cycle before enabling live use. Back up the database and filestore together and test any upgrade on a copy first.

## Directory structure

```text
exim_trade_suite/
├── README.md
├── LICENSE / COPYING
├── docs/assets/airiv-whatsapp-qr.png
├── exim_trade_suite_full/
│   ├── __manifest__.py
│   ├── doc/index.rst
│   └── static/description/
│       ├── index.html
│       ├── icon.png
│       ├── export_margin_screenshot.png
│       └── import_resale_screenshot.png
└── exim_*/                      # supporting add-ons, at repository root
```

| Add-on group | Technical directories |
| --- | --- |
| Pack and shared UI | `exim_trade_suite_full`, `exim_export_suite`, `exim_workspace_ui` |
| Buyer and Sales | `exim_buyer_intake`, `exim_buyer_crm`, `exim_buyer_portal`, `exim_export_order` |
| Finance and costing | `exim_quote_review`, `exim_structured_costing`, `exim_approver_coverage`, `exim_export_margin`, `exim_import_resale_margin`, `exim_idr_exchange`, `exim_coretax_readiness` |
| Trade operations | `exim_export_operations`, `exim_trade_documents`, `exim_freight_desk`, `exim_customs_readiness`, `exim_import_desk` |

Native Odoo add-on directories contain a manifest and whichever models, views, access rules, assets or tests the add-on needs. The manifest and `static/description/` are separate from this GitHub README.

## Developer contact

| Field | Details |
| --- | --- |
| Developer | AIRIV |
| Website | [airiv.id](https://airiv.id) |
| GitHub | [arivonto](https://github.com/arivonto) |
| WhatsApp | [Contact AIRIV on WhatsApp](https://wa.me/6287807081972) |

[![Scan to contact AIRIV on WhatsApp](docs/assets/airiv-whatsapp-qr.png)](https://wa.me/6287807081972)

Scan the QR code or click it to discuss optional installation, configuration, migration, training or custom development. Contact is not required to install or use the software. On self-hosted installations the in-app developer contact can be configured separately.

## Verification and publication

The [GitHub release](https://github.com/arivonto/exim_trade_suite/releases/tag/v20.0.0.1.3) is not an Odoo Apps Store listing. Data Transfer is being evaluated separately on the [QA branch](https://github.com/arivonto/exim_trade_suite/tree/qa/data-transfer-preflight) and is not included in v20.0.0.1.3. The GitHub support QR is documentation only and is not in the installable ZIP or marketplace description.
