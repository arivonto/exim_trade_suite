# QA preflight candidate

Odoo Apps Store is on hold. This branch is not the released 20.0 branch and must not be registered for scanning without separate approval.

- Odoo 20 Community clean install from the candidate: 52 tests, no reported failures or errors.
- Upgrade smoke: 7 tests, no reported failures or errors.
- Browser exercise: Sales and Purchasing downloaded the correct templates, validated then created drafts, and downloaded permitted summaries. Operations had no transfer action and was denied by the download endpoint.
- Previous release v20.0.0.1.3: 48 tests on a new isolated database; existing fictional demo navigation checked for Sales, Finance and Operations.
- This does not constitute Odoo's approval. Dedicated Buyer Portal identity and effective permissions on the deployment target warrant scrutiny before submitting.

## Listing RC3 (20.0.0.1.5)

The new listing follows the AIRIV Tax Indonesia directory pattern: a canonical add-on description, a 1200 × 630 banner, 128 px icon variants, and a byte-identical repository-root mirror. The front cover and the two existing workspace screenshots are module-local. Chrome loaded the listing and all three images at 1200 px and 390 px.

The expanded ZIP passed static validation for all 20 add-ons. Its delta from Data Transfer RC2 is confined to Pack documentation, listing images and description, and two manifest fields (version and gallery). This does not change the workflow, permissions, or dependency set. The repository-root mirror is not packaged.
