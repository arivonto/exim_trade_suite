# Export Order workspace

Target: self-hosted Odoo 20 Community. Requires Exim Export Operations. The EXIM TRADE SUITE manifest includes the workspace for new bundle installations. It can also be installed on an existing RC01 UAT database without deploying the separately staged structured costing module.

- Sales starts from the existing Export Inquiry and follows the quotation in Sales → Orders. The Export Order card shows the stage, current status, next step, and responsible role.
- Finance uses the same Sales Order card for approval or invoice handoff. Separate Finance authorization and the approval snapshot still apply. Posting and payment remain native accounting actions; Paid reflects Odoo's invoice payment state, not a manual shortcut.
- Operations uses the corresponding card at the top of an outbound transfer. A transport reference is required for booking. Dispatch requires a validated Inventory transfer. Confirm actual costs after delivery.
- The card summarizes only related same-company shipment and invoice statuses. It does not add permission to read CRM leads, open invoices, or change another user's records.
- Rollout checklist: restore a separate database and matching filestore, install, verify Sales/Finance/Operations in the browser, check document parity, retain the old instance for rollback, and only then switch the private preview. Do not run routine test transactions on the owner preview.
