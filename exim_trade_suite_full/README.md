# EXIM Trade Suite Pack

Target: self-hosted Odoo 20 Community. Extract each add-on folder from the ZIP into the server's custom add-ons directory; add that directory to `addons_path` and refresh the Apps list. Install **EXIM Trade Suite Pack** (`exim_trade_suite_full`) once to activate all included add-ons and native Community dependencies. Alternatively, install **EXIM TRADE SUITE** for the core, then choose optional add-ons individually.

No demo credentials, live databases, runtime tokens or data from another ecosystem are packaged. The private Buyer Portal does not create accounts or expose cases at install time. For an Indonesian entity, configure IDR as company currency on a new, correctly configured company before posting, then use the applicable local chart, taxes and journals. Never change a posted company's currency merely to see an IDR report. The app and general guide use English; Indonesian tax worksheets and the Coretax supporting handoff use Bahasa Indonesia.

Data Transfer uses separate validated CSV templates for buyer inquiries and import RFQs, and role-scoped summary downloads for trade orders and import cases. The native Odoo import/export tools remain available only according to your operator permissions. This is an unpublished marketplace candidate.

## What's inside this add-on

- `__manifest__.py`: Pack entry point, Odoo dependencies and listing gallery.
- `static/description/index.html`: English app description, workflows, technical specifications and configuration steps.
- `static/description/banner.png`: 1200 × 630 cover image. The adjoining screenshots show the export and import margin workspaces.
- `static/description/icon.png` and the three 128 px aliases: EXIM product identity across listing and repository assets.
- `doc/index.rst`, `LICENSE` and `COPYING`: module documentation and license texts.

The Pack is an installer, not a second implementation: models, access rules, views, CSV actions and tests remain in the individual dependency add-ons. The repository-root asset mirror is for documentation; Odoo reads the original assets inside this add-on. For optional developer assistance, use the contact in the EXIM workspace or the GitHub README.
