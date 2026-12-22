# EXIM Trade Control Tower

A role-scoped, read-only monitoring workspace inside EXIM Trade Suite. It uses the active Odoo company on every request.

- **Operations:** view native outgoing and incoming transfers, EXIM outbound document readiness, Advanced Freight milestones, supplier receipt bottlenecks and inventory per product and warehouse. A single available warehouse is selected for stock automatically; choose an explicit warehouse when there are several.
- **Assigned Finance:** view buyer quotes awaiting their review, freight files awaiting Finance review, and Finance's Import Desk bottlenecks. No stock, unrelated freight files or Operations checklists.
- **Controls:** select direction, warehouse and scheduled date range (inclusive on the account's local calendar), then select **Refresh Data**. Dates apply to transfer schedules unless explicitly described. Stock always reflects current Odoo quantities; labels distinguish unavailable data from zero. Use the source links to open the underlying EXIM record or native read-only inventory details.
- **Polling:** optional every 45 seconds while the view and browser tab are visible. No write-backs, mails, tracking APIs or new privileges.
- **Scope:** operator-recorded shipping milestones are not real-time location data. The most actionable 18 rows are shown; detailed document/freight risk and import review scans are capped at 500 records and labeled if truncated. Shipment states are native Odoo states, separate from freight milestones. Quantities are not added across different products or units; no monetary aggregates are displayed.

LGPL-3 · By AIRIV
